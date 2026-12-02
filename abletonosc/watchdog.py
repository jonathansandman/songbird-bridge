"""
Dead-man's switch: a client registers plain OSC messages to run if it goes quiet.

Generic on purpose: the bridge does not know what the messages mean. The client arms it
with a timeout and a list of messages; anything received from the arming client (any OSC datagram
from its address, or a doorbell) feeds it. If nothing arrives for longer than the timeout, the messages are
run once through the normal OSC dispatcher, as if the client had sent them.

No Live imports, so the logic can be tested offline with a fake clock
(tests/offline_watchdog.py).
"""
import json
import logging
import time

logger = logging.getLogger("abletonosc")


class Watchdog:
    def __init__(self, clock=time.monotonic):
        self._clock = clock
        self._timeout = None
        self._messages = []
        self._owner = None
        self._last_feed = clock()
        # Set when it fires; reported once by state(). Re-arming does not clear it, so a
        # client that re-arms before asking still learns that it fired.
        self._fired = False

    @property
    def armed(self):
        return self._timeout is not None

    def arm(self, timeout_ms, payload, owner=None):
        """
        Replace any previous arming. `payload` is a JSON list of [address, ...args].
        Raises ValueError on a bad timeout or payload, leaving the previous arming in place.
        `owner` is the arming client's address: only it feeds the timer afterwards.
        Returns the number of messages registered.
        """
        timeout = float(timeout_ms) / 1000.0
        if not timeout > 0:
            raise ValueError("watchdog timeout must be positive: %s" % timeout_ms)
        messages = json.loads(payload)
        if not isinstance(messages, list):
            raise ValueError("watchdog payload must be a list")
        for message in messages:
            if not (isinstance(message, list) and message and isinstance(message[0], str)
                    and message[0].startswith("/")):
                raise ValueError("watchdog message must be [address, ...args]: %r" % (message,))
            if message[0].startswith("/live/watchdog/"):
                raise ValueError("watchdog messages cannot address the watchdog")
        self._timeout = timeout
        self._messages = messages
        self._owner = owner
        self.feed()
        return len(messages)

    def disarm(self):
        self._timeout = None
        self._messages = []

    def feed(self, source=None):
        """
        `source` is the sender's address; None (a doorbell, which has no address) always
        counts. Another OSC client must not keep a dead owner's switch from firing.
        """
        if source is not None and self._owner is not None and source != self._owner:
            return
        self._last_feed = self._clock()

    def check(self, dispatch):
        """
        If armed and quiet for longer than the timeout, disarm and run every message through
        `dispatch(address, args)`. One failing message does not stop the rest. Returns True
        when it fired.
        """
        if self._timeout is None or self._clock() - self._last_feed <= self._timeout:
            return False
        messages = self._messages
        self.disarm()
        self._fired = True
        for message in messages:
            try:
                dispatch(message[0], message[1:])
            except Exception as e:
                logger.warning("Watchdog message %s failed: %s" % (message[0], e))
        return True

    def state(self):
        """(armed, fired since the last state(), ms since the last feed)."""
        fired = self._fired
        self._fired = False
        return (int(self.armed), int(fired), int((self._clock() - self._last_feed) * 1000))
