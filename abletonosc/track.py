from typing import Tuple, Any, Callable, Optional
from .handler import AbletonOSCHandler
from . import by_id


class TrackHandler(AbletonOSCHandler):
    def __init__(self, manager):
        super().__init__(manager)
        self.class_identifier = "track"

    def init_api(self):
        def create_track_callback(func: Callable,
                                  *args,
                                  include_track_id: bool = False):
            def track_callback(params: Tuple[Any]):
                if params[0] == "*":
                    track_indices = list(range(len(self.song.tracks)))
                else:
                    track_indices = [int(params[0])]

                for track_index in track_indices:
                    track = self.song.tracks[track_index]
                    if include_track_id:
                        rv = func(track, *args, tuple([track_index] + params[1:]))
                    else:
                        rv = func(track, *args, tuple(params[1:]))

                    if rv is not None:
                        return (track_index, *rv)

            return track_callback

        methods = [
            "delete_device",
            "stop_all_clips"
        ]
        properties_r = [
            "can_be_armed",
            "fired_slot_index",
            "has_audio_input",
            "has_audio_output",
            "has_midi_input",
            "has_midi_output",
            "is_foldable",
            "is_grouped",
            "is_visible",
            "output_meter_level",
            "output_meter_left",
            "output_meter_right",
            "playing_slot_index",
        ]
        properties_rw = [
            "arm",
            "color",
            "color_index",
            "current_monitoring_state",
            "fold_state",
            "mute",
            "solo",
            "name"
        ]

        for method in methods:
            self.osc_server.add_handler("/live/track/%s" % method,
                                        create_track_callback(self._call_method, method))

        # Delete a track, so that it can be addressed by session id (/live/by_id/track/delete):
        # /live/song/delete_track takes a position, which a hand edit can move.
        def track_delete(track, params):
            self.song.delete_track(params[0])

        self.osc_server.add_handler("/live/track/delete",
                                    create_track_callback(track_delete, include_track_id=True))

        for prop in properties_r + properties_rw:
            self.osc_server.add_handler("/live/track/get/%s" % prop,
                                        create_track_callback(self._get_property, prop))
            self.osc_server.add_handler("/live/track/start_listen/%s" % prop,
                                        create_track_callback(self._start_listen, prop, include_track_id=True))
            self.osc_server.add_handler("/live/track/stop_listen/%s" % prop,
                                        create_track_callback(self._stop_listen, prop, include_track_id=True))
        for prop in properties_rw:
            self.osc_server.add_handler("/live/track/set/%s" % prop,
                                        create_track_callback(self._set_property, prop))

        #--------------------------------------------------------------------------------
        # Volume, panning and send are properties of the track's mixer_device so
        # can't be formulated as normal callbacks that reference properties of track.
        #--------------------------------------------------------------------------------
        mixer_properties_rw = ["volume", "panning"]
        for prop in mixer_properties_rw:
            self.osc_server.add_handler("/live/track/get/%s" % prop,
                                        create_track_callback(self._get_mixer_property, prop))
            self.osc_server.add_handler("/live/track/set/%s" % prop,
                                        create_track_callback(self._set_mixer_property, prop))
            self.osc_server.add_handler("/live/track/start_listen/%s" % prop,
                                        create_track_callback(self._start_mixer_listen, prop, include_track_id=True))
            self.osc_server.add_handler("/live/track/stop_listen/%s" % prop,
                                        create_track_callback(self._stop_mixer_listen, prop, include_track_id=True))

        # Still need to fix these
        # Might want to find a better approach that unifies volume and sends
        def track_get_send(track, params: Tuple[Any] = ()):
            send_id, = params
            return send_id, track.mixer_device.sends[send_id].value

        def track_set_send(track, params: Tuple[Any] = ()):
            send_id, value = params
            track.mixer_device.sends[send_id].value = value

        self.osc_server.add_handler("/live/track/get/send", create_track_callback(track_get_send))
        self.osc_server.add_handler("/live/track/set/send", create_track_callback(track_set_send))

        def track_delete_clip(track, params: Tuple[Any]):
            clip_index, = params
            track.clip_slots[clip_index].delete_clip()

        self.osc_server.add_handler("/live/track/delete_clip", create_track_callback(track_delete_clip))

        def track_get_clip_names(track, _):
            return tuple(clip_slot.clip.name if clip_slot.clip else None for clip_slot in track.clip_slots)

        def track_get_clip_lengths(track, _):
            return tuple(clip_slot.clip.length if clip_slot.clip else None for clip_slot in track.clip_slots)

        def track_get_clip_colors(track, _):
            return tuple(clip_slot.clip.color if clip_slot.clip else None for clip_slot in track.clip_slots)

        def track_get_arrangement_clip_names(track, _):
            return tuple(clip.name for clip in track.arrangement_clips)

        def track_get_arrangement_clip_lengths(track, _):
            return tuple(clip.length for clip in track.arrangement_clips)

        def track_get_arrangement_clip_start_times(track, _):
            return tuple(clip.start_time for clip in track.arrangement_clips)

        """
        Returns a list of clip properties, or Nil if clip is empty
        """
        self.osc_server.add_handler("/live/track/get/clips/name", create_track_callback(track_get_clip_names))
        self.osc_server.add_handler("/live/track/get/clips/length", create_track_callback(track_get_clip_lengths))
        self.osc_server.add_handler("/live/track/get/clips/color", create_track_callback(track_get_clip_colors))
        self.osc_server.add_handler("/live/track/get/arrangement_clips/name", create_track_callback(track_get_arrangement_clip_names))
        self.osc_server.add_handler("/live/track/get/arrangement_clips/length", create_track_callback(track_get_arrangement_clip_lengths))
        self.osc_server.add_handler("/live/track/get/arrangement_clips/start_time", create_track_callback(track_get_arrangement_clip_start_times))

        def track_get_num_devices(track, _):
            return len(track.devices),

        def track_get_device_names(track, _):
            return tuple(device.name for device in track.devices)

        def track_get_device_types(track, _):
            return tuple(device.type for device in track.devices)

        def track_get_device_class_names(track, _):
            return tuple(device.class_name for device in track.devices)

        def track_get_device_can_have_chains(track, _):
            return tuple(device.can_have_chains for device in track.devices)

        """
         - name: the device's human-readable name
         - type: 0 = audio_effect, 1 = instrument, 2 = midi_effect
         - class_name: e.g. Operator, Reverb, AuPluginDevice, PluginDevice, InstrumentGroupDevice
        """
        self.osc_server.add_handler("/live/track/get/num_devices", create_track_callback(track_get_num_devices))
        self.osc_server.add_handler("/live/track/get/devices/name", create_track_callback(track_get_device_names))
        self.osc_server.add_handler("/live/track/get/devices/type", create_track_callback(track_get_device_types))
        self.osc_server.add_handler("/live/track/get/devices/class_name", create_track_callback(track_get_device_class_names))
        self.osc_server.add_handler("/live/track/get/devices/can_have_chains", create_track_callback(track_get_device_can_have_chains))

        #--------------------------------------------------------------------------------
        # Track: the whole device tree, racks included.
        #
        # The handlers above only see a track's TOP-LEVEL devices, so anything inside a
        # rack is invisible — and racks are where instruments usually end up. This walks
        # every chain and returns a flat list of triples:
        #
        #     <path> <class_name> <name>
        #
        # where path alternates device and chain indices from the track down, e.g. "0" or
        # "0.1.2" for devices[0].chains[1].devices[2]. Feed a path back to the
        # /live/device/get/at_path/* handlers to address that device.
        #--------------------------------------------------------------------------------
        def walk_devices(devices, prefix=""):
            rv = []
            for index, device in enumerate(devices):
                path = "%s%d" % (prefix, index)
                rv.extend([path, device.class_name, device.name])
                if getattr(device, "can_have_chains", False):
                    for chain_index, chain in enumerate(device.chains):
                        rv.extend(walk_devices(chain.devices, "%s.%d." % (path, chain_index)))
            return rv

        def track_get_device_tree(track, _):
            return tuple(walk_devices(track.devices))

        self.osc_server.add_handler("/live/track/get/device_tree", create_track_callback(track_get_device_tree))

        #--------------------------------------------------------------------------------
        # Track: Output routing.
        # An output route has a type (e.g. "Ext. Out") and a channel (e.g. "1/2").
        # Since Live 10, both of these need to be set by reference to the appropriate
        # item in the available_output_routing_types vector.
        #--------------------------------------------------------------------------------
        def track_get_available_output_routing_types(track, _):
            return tuple([routing_type.display_name for routing_type in track.available_output_routing_types])
        def track_get_available_output_routing_channels(track, _):
            return tuple([routing_channel.display_name for routing_channel in track.available_output_routing_channels])
        def track_get_output_routing_type(track, _):
            return track.output_routing_type.display_name,
        def track_set_output_routing_type(track, params):
            type_name = str(params[0])
            for routing_type in track.available_output_routing_types:
                if routing_type.display_name == type_name:
                    track.output_routing_type = routing_type
                    return track.output_routing_type.display_name,
            self.logger.warning("Couldn't find output routing type: %s" % type_name)
            return track.output_routing_type.display_name,
        def track_get_output_routing_channel(track, _):
            return track.output_routing_channel.display_name,
        def track_set_output_routing_channel(track, params):
            channel_name = str(params[0])
            for channel in track.available_output_routing_channels:
                if channel.display_name == channel_name:
                    track.output_routing_channel = channel
                    return track.output_routing_channel.display_name,
            self.logger.warning("Couldn't find output routing channel: %s" % channel_name)
            return track.output_routing_channel.display_name,

        self.osc_server.add_handler("/live/track/get/available_output_routing_types", create_track_callback(track_get_available_output_routing_types))
        self.osc_server.add_handler("/live/track/get/available_output_routing_channels", create_track_callback(track_get_available_output_routing_channels))
        self.osc_server.add_handler("/live/track/get/output_routing_type", create_track_callback(track_get_output_routing_type))
        self.osc_server.add_handler("/live/track/set/output_routing_type", create_track_callback(track_set_output_routing_type))
        self.osc_server.add_handler("/live/track/get/output_routing_channel", create_track_callback(track_get_output_routing_channel))
        self.osc_server.add_handler("/live/track/set/output_routing_channel", create_track_callback(track_set_output_routing_channel))

        #--------------------------------------------------------------------------------
        # Track: Input routing.
        #--------------------------------------------------------------------------------
        def track_get_available_input_routing_types(track, _):
            return tuple([routing_type.display_name for routing_type in track.available_input_routing_types])
        def track_get_available_input_routing_channels(track, _):
            return tuple([routing_channel.display_name for routing_channel in track.available_input_routing_channels])
        def track_get_input_routing_type(track, _):
            return track.input_routing_type.display_name,
        #--------------------------------------------------------------------------------
        # These setters return the resulting display_name, so a caller can tell a write
        # that landed from one that matched nothing. Without a reply, a stale or unknown
        # name is indistinguishable from success: the loop finds nothing, logs, and the
        # routing silently stays as it was.
        #--------------------------------------------------------------------------------
        def track_set_input_routing_type(track, params):
            type_name = str(params[0])
            for routing_type in track.available_input_routing_types:
                if routing_type.display_name == type_name:
                    track.input_routing_type = routing_type
                    return track.input_routing_type.display_name,
            self.logger.warning("Couldn't find input routing type: %s" % type_name)
            return track.input_routing_type.display_name,
        def track_get_input_routing_channel(track, _):
            return track.input_routing_channel.display_name,
        def track_set_input_routing_channel(track, params):
            channel_name = str(params[0])
            for channel in track.available_input_routing_channels:
                if channel.display_name == channel_name:
                    track.input_routing_channel = channel
                    return track.input_routing_channel.display_name,
            self.logger.warning("Couldn't find input routing channel: %s" % channel_name)
            return track.input_routing_channel.display_name,

        self.osc_server.add_handler("/live/track/get/available_input_routing_types", create_track_callback(track_get_available_input_routing_types))
        self.osc_server.add_handler("/live/track/get/available_input_routing_channels", create_track_callback(track_get_available_input_routing_channels))
        self.osc_server.add_handler("/live/track/get/input_routing_type", create_track_callback(track_get_input_routing_type))
        self.osc_server.add_handler("/live/track/set/input_routing_type", create_track_callback(track_set_input_routing_type))
        self.osc_server.add_handler("/live/track/get/input_routing_channel", create_track_callback(track_get_input_routing_channel))
        self.osc_server.add_handler("/live/track/set/input_routing_channel", create_track_callback(track_set_input_routing_channel))

        #--------------------------------------------------------------------------------
        # Track: routing addressed by TRACK INDEX rather than display name.
        #
        # The setters above match on display_name, which is brittle in two ways that both
        # fail quietly:
        #
        #   1. Live re-numbers default-named tracks whenever indices shift, so inserting
        #      one track turns '9-Poli' into '10-Poli'. A name the client cached is then
        #      stale, the loop finds no match, and the write does nothing but log.
        #   2. Two tracks may share a name, in which case the first match wins silently.
        #
        # A routing type that points at another track exposes it as `attached_object`, so
        # it can be matched by identity and never needs a name. These handlers take a
        # target track index, and RETURN the resulting target index so the caller can
        # verify the write landed — -1 means "no track" (Ext. In, Main, No Input, ...) and
        # is also what comes back when no matching routing exists.
        #--------------------------------------------------------------------------------
        def routing_target_index(routing):
            attached = getattr(routing, "attached_object", None)
            if attached is None:
                return -1
            try:
                return list(self.song.tracks).index(attached)
            except ValueError:
                #--------------------------------------------------------------------------------
                # Attached to something that is not a normal track (a return track, the
                # main track). Those have no index in song.tracks.
                #--------------------------------------------------------------------------------
                return -1

        def routing_target_sid(routing):
            # The session id of the track a routing points at, "" for anything else.
            attached = getattr(routing, "attached_object", None)
            if attached is None or not hasattr(attached, "_live_ptr"):
                return ""
            if not any(attached == t for t in self.song.tracks):
                return ""
            return str(attached._live_ptr)

        def set_routing_by_track(track, attr, available_attr, params):
            #--------------------------------------------------------------------------------
            # The target is a track index (an int) or a track session id (a string). An id
            # is resolved here, on Live's main thread, in the same step as the write, so a
            # hand edit cannot move the target between the lookup and the routing (see
            # by_id.py). Replies with the resulting target in the same form it was given.
            #--------------------------------------------------------------------------------
            by_sid = isinstance(params[0], str)
            if by_sid:
                index = by_id.index_of(self.song.tracks, params[0])
                target = self.song.tracks[index] if index is not None else None
            else:
                target_index = int(params[0])
                try:
                    target = self.song.tracks[target_index]
                except IndexError:
                    target = None
            if target is None:
                self.logger.warning("No track %s for %s" % (params[0], attr))
                return ("" if by_sid else -1,)
            for routing in getattr(track, available_attr):
                if getattr(routing, "attached_object", None) == target:
                    setattr(track, attr, routing)
                    resulting = getattr(track, attr)
                    return (routing_target_sid(resulting) if by_sid else routing_target_index(resulting),)
            self.logger.warning("No %s attached to track %s" % (attr, params[0]))
            resulting = getattr(track, attr)
            return (routing_target_sid(resulting) if by_sid else routing_target_index(resulting),)

        def track_get_input_routing_type_track(track, _):
            return routing_target_index(track.input_routing_type),

        # The same, as the session id of the routed-from track ("" when it is not a track).
        def track_get_input_routing_type_sid(track, _):
            return routing_target_sid(track.input_routing_type),

        def track_get_output_routing_type_track(track, _):
            return routing_target_index(track.output_routing_type),

        def track_set_input_routing_type_by_track(track, params):
            return set_routing_by_track(track, "input_routing_type",
                                        "available_input_routing_types", params)

        def track_set_output_routing_type_by_track(track, params):
            return set_routing_by_track(track, "output_routing_type",
                                        "available_output_routing_types", params)

        def track_get_available_input_routing_type_tracks(track, _):
            return tuple(routing_target_index(routing)
                         for routing in track.available_input_routing_types)

        def track_get_available_output_routing_type_tracks(track, _):
            return tuple(routing_target_index(routing)
                         for routing in track.available_output_routing_types)

        self.osc_server.add_handler("/live/track/get/input_routing_type_track", create_track_callback(track_get_input_routing_type_track))
        self.osc_server.add_handler("/live/track/get/input_routing_type_sid", create_track_callback(track_get_input_routing_type_sid))
        self.osc_server.add_handler("/live/track/set/input_routing_type_by_track", create_track_callback(track_set_input_routing_type_by_track))
        self.osc_server.add_handler("/live/track/get/output_routing_type_track", create_track_callback(track_get_output_routing_type_track))
        self.osc_server.add_handler("/live/track/set/output_routing_type_by_track", create_track_callback(track_set_output_routing_type_by_track))
        self.osc_server.add_handler("/live/track/get/available_input_routing_type_tracks", create_track_callback(track_get_available_input_routing_type_tracks))
        self.osc_server.add_handler("/live/track/get/available_output_routing_type_tracks", create_track_callback(track_get_available_output_routing_type_tracks))

    def _set_mixer_property(self, target, prop, params: Tuple) -> None:
        parameter_object = getattr(target.mixer_device, prop)
        self.logger.info("Setting property for %s: %s (new value %s)" % (self.class_identifier, prop, params[0]))
        parameter_object.value = params[0]

    def _get_mixer_property(self, target, prop, params: Optional[Tuple] = ()) -> Tuple[Any]:
        parameter_object = getattr(target.mixer_device, prop)
        self.logger.info("Getting property for %s: %s = %s" % (self.class_identifier, prop, parameter_object.value))
        return parameter_object.value,

    def _start_mixer_listen(self, target, prop, params: Optional[Tuple] = ()) -> None:
        parameter_object = getattr(target.mixer_device, prop)
        def property_changed_callback():
            value = parameter_object.value
            self.logger.info("Property %s changed of %s %s: %s" % (prop, self.class_identifier, str(params), value))
            osc_address = "/live/%s/get/%s" % (self.class_identifier, prop)
            self.osc_server.send(osc_address, (*params, value,))

        listener_key = (prop, tuple(params))
        if listener_key in self.listener_functions:
            self._stop_mixer_listen(target, prop, params)

        self.logger.info("Adding listener for %s %s, property: %s" % (self.class_identifier, str(params), prop))

        parameter_object.add_value_listener(property_changed_callback)
        self.listener_functions[listener_key] = property_changed_callback
        #--------------------------------------------------------------------------------
        # Immediately send the current value
        #--------------------------------------------------------------------------------
        property_changed_callback()

    def _stop_mixer_listen(self, target, prop, params: Optional[Tuple[Any]] = ()) -> None:
        parameter_object = getattr(target.mixer_device, prop)
        listener_key = (prop, tuple(params))
        if listener_key in self.listener_functions:
            self.logger.info("Removing listener for %s %s, property %s" % (self.class_identifier, str(params), prop))
            listener_function = self.listener_functions[listener_key]
            parameter_object.remove_value_listener(listener_function)
            del self.listener_functions[listener_key]
        else:
            self.logger.warning("No listener function found for property: %s (%s)" % (prop, str(params)))
