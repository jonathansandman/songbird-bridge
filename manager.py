from ableton.v2.control_surface import ControlSurface
from _Framework.EncoderElement import EncoderElement
import Live

from . import abletonosc

import importlib
import traceback
import logging
import os

logger = logging.getLogger("abletonosc")

#--------------------------------------------------------------------------------
# Doorbell: a client that has just sent OSC rings this SysEx on the MIDI port chosen as
# this control surface's Input, and the OSC socket is drained at once instead of on the
# next ~100 ms tick. The payload stays OSC; the doorbell carries no command. SysEx, with
# the non-commercial manufacturer id 0x7D, because Live never routes SysEx to tracks or
# MIDI mapping, so a misconfigured port cannot play or control anything.
#   F0 7D 53 42 01 F7   ("SB", 01 = doorbell)
#--------------------------------------------------------------------------------
DOORBELL = (0xF0, 0x7D, 0x53, 0x42, 0x01, 0xF7)
# Bound one doorbell drain so a flood cannot hold Live's main thread; whatever is left
# waits for the next doorbell or tick, in order.
DOORBELL_MAX_MESSAGES = 200
DOORBELL_MAX_SECONDS = 0.005

class Manager(ControlSurface):
    def __init__(self, c_instance):
        ControlSurface.__init__(self, c_instance)

        self.log_level = "info"

        self.handlers = []
        self.midi_mappings = {}
        self._draining = False
        self._doorbells = 0
        self.watchdog = abletonosc.Watchdog()

        try:
            self.osc_server = abletonosc.OSCServer()
            self.osc_server.on_receive = self.watchdog.feed
            # /live/by_id/...: resolve a track's session id on Live's main thread, in the same
            # step as the handler that uses it (abletonosc/by_id.py).
            self.osc_server.track_resolver = lambda sid: abletonosc.by_id.index_of(self.song().tracks, sid)
            self.schedule_message(0, self.tick)

            self.start_logging()
            self.init_api()

            self.show_message("AbletonOSC: Listening for OSC on port %d" % abletonosc.OSC_LISTEN_PORT)
            logger.info("Started AbletonOSC on address %s" % str(self.osc_server._local_addr))
        except OSError as msg:
            self.show_message("AbletonOSC: Couldn't bind to port %d (%s)" % (abletonosc.OSC_LISTEN_PORT, msg))
            logger.info("Couldn't bind to port %d (%s)" % (abletonosc.OSC_LISTEN_PORT, msg))


    def start_logging(self):
        """
        Start logging to a local logfile (logs/abletonosc.log),
        and relay error messages via OSC.
        """
        module_path = os.path.dirname(os.path.realpath(__file__))
        log_dir = os.path.join(module_path, "logs")
        if not os.path.exists(log_dir):
            os.mkdir(log_dir, 0o755)
        log_path = os.path.join(log_dir, "abletonosc.log")
        self.log_file_handler = logging.FileHandler(log_path)
        self.log_file_handler.setLevel(self.log_level.upper())
        formatter = logging.Formatter('(%(asctime)s) [%(levelname)s] %(message)s')
        self.log_file_handler.setFormatter(formatter)
        logger.addHandler(self.log_file_handler)

        class LiveOSCErrorLogHandler(logging.StreamHandler):
            def emit(handler, record):
                message = record.getMessage()
                message = message[message.index(":") + 2:]
                try:
                    self.osc_server.send("/live/error", (message,))
                except OSError:
                    # If the connection is dead, silently ignore errors as there's not much more we can do
                    pass
        self.live_osc_error_handler = LiveOSCErrorLogHandler()
        self.live_osc_error_handler.setLevel(logging.ERROR)
        logger.addHandler(self.live_osc_error_handler)

    def stop_logging(self):
        logger.removeHandler(self.log_file_handler)
        logger.removeHandler(self.live_osc_error_handler)

    def init_api(self):
        def test_callback(params):
            self.show_message("Received OSC OK")
            self.osc_server.send("/live/test", ("ok",))
        def reload_callback(params):
            self.reload_imports()
        def get_log_level_callback(params):
            return (self.log_level,)
        def set_log_level_callback(params):
            log_level = params[0]
            assert log_level in ("debug", "info", "warning", "error", "critical")
            self.log_level = log_level
            self.log_file_handler.setLevel(self.log_level.upper())
        def show_message_callback(params):
            self.show_message(params[0])

        self.osc_server.add_handler("/live/test", test_callback)
        self.osc_server.add_handler("/live/api/reload", reload_callback)
        self.osc_server.add_handler("/live/api/get/log_level", get_log_level_callback)
        self.osc_server.add_handler("/live/api/set/log_level", set_log_level_callback)
        self.osc_server.add_handler("/live/api/show_message", show_message_callback)
        # How many doorbells this script has received: a client rings, asks, and knows
        # whether its doorbell port is wired to this control surface.
        self.osc_server.add_handler("/live/api/get/doorbells", lambda _: (self._doorbells,))

        # Dead-man's switch (abletonosc/watchdog.py). arm: [timeout_ms, json] -> [1, count];
        # disarm -> [0]; feed -> no reply (receiving it is the feed); get/state -> [armed, fired since last asked, ms since last feed].
        def watchdog_arm_callback(params):
            return (1, self.watchdog.arm(params[0], params[1], self.osc_server.sender))
        def watchdog_disarm_callback(_):
            self.watchdog.disarm()
            return (0,)
        self.osc_server.add_handler("/live/watchdog/arm", watchdog_arm_callback)
        self.osc_server.add_handler("/live/watchdog/disarm", watchdog_disarm_callback)
        self.osc_server.add_handler("/live/watchdog/feed", lambda _: None)
        self.osc_server.add_handler("/live/watchdog/get/state", lambda _: self.watchdog.state())

        with self.component_guard():
            self.handlers = [
                abletonosc.SongHandler(self),
                abletonosc.ApplicationHandler(self),
                abletonosc.ClipHandler(self),
                abletonosc.ClipSlotHandler(self),
                abletonosc.TrackHandler(self),
                abletonosc.DeviceHandler(self),
                abletonosc.ViewHandler(self),
                abletonosc.SceneHandler(self),
                abletonosc.MidiMapHandler(self),
            ]

    def clear_api(self):
        self.osc_server.clear_handlers()
        for handler in self.handlers:
            handler.clear_api()

    def tick(self):
        """
        Called once per 100ms "tick".
        Live's embedded Python implementation does not appear to support threading,
        and beachballs when a thread is started. Instead, this approach allows long-running
        processes such as the OSC server to perform operations.
        """
        logger.debug("Tick...")
        self._drain()
        # Checked only after a full drain: if Live's main thread stalled, the client's
        # queued messages feed the watchdog before it is judged.
        self._check_watchdog()
        self.schedule_message(1, self.tick)

    def _drain(self, max_messages=None, max_seconds=None):
        """
        One drain of the OSC socket. Tick and doorbell both run on Live's main thread, so
        they never run concurrently; the flag only guards against a drain being started
        from inside another (a handler that somehow makes Live deliver MIDI synchronously).
        """
        if self._draining:
            return
        self._draining = True
        try:
            self.osc_server.process(max_messages=max_messages, max_seconds=max_seconds)
        finally:
            self._draining = False

    def _check_watchdog(self):
        if self.watchdog.check(self.osc_server.dispatch):
            logger.warning("Watchdog fired: client went quiet, ran its fallback messages")
            self.show_message("Songbird lost - keyboard routed direct")

    def _ring(self):
        self._doorbells += 1
        self.watchdog.feed()
        self._drain(DOORBELL_MAX_MESSAGES, DOORBELL_MAX_SECONDS)

    def receive_midi(self, midi_bytes):
        if tuple(midi_bytes) == DOORBELL:
            self._ring()
            return
        super().receive_midi(midi_bytes)

    def receive_midi_chunk(self, midi_chunk):
        # Live may deliver several messages at once. Doorbells are taken out (one drain is
        # enough however many arrived) and anything else goes on to the framework as before.
        rest = tuple(m for m in midi_chunk if tuple(m) != DOORBELL)
        if len(rest) != len(midi_chunk):
            self._ring()
        if rest:
            super().receive_midi_chunk(rest)

    def reload_imports(self):
        try:
            importlib.reload(abletonosc.application)
            importlib.reload(abletonosc.by_id)
            importlib.reload(abletonosc.clip)
            importlib.reload(abletonosc.clip_slot)
            importlib.reload(abletonosc.device)
            importlib.reload(abletonosc.handler)
            importlib.reload(abletonosc.osc_server)
            importlib.reload(abletonosc.scene)
            importlib.reload(abletonosc.song)
            importlib.reload(abletonosc.track)
            importlib.reload(abletonosc.view)
            importlib.reload(abletonosc.watchdog)
            importlib.reload(abletonosc)
        except Exception as e:
            exc = traceback.format_exc()
            logging.warning(exc)

        self.clear_api()
        self.init_api()
        logger.info("Reloaded code")

    def disconnect(self):
        self.show_message("Disconnecting...")
        logger.info("Disconnecting...")
        self.stop_logging()
        self.osc_server.shutdown()
        super().disconnect()

    def build_midi_map(self, midi_map_handle):
        """
        Called by Live to build the MIDI map.
        """
        logger.debug("Building MIDI map...")

        for channel, cc in self.midi_mappings.keys():
            parameter = self.midi_mappings[(channel, cc)]
            Live.MidiMap.map_midi_cc(midi_map_handle, parameter, channel, cc, Live.MidiMap.MapMode.absolute, 1)
            logger.debug("Mapped CC %d on channel %d to parameter %s" % (cc, channel, parameter.name))