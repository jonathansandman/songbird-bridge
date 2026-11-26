from typing import Tuple, Any
from .handler import AbletonOSCHandler


class _ParamListeners:
    """
    Value listeners on device parameters, keyed by whatever ids the caller addresses
    them with.

    Each entry remembers the parameter object it attached to, so removal always detaches
    from THAT object rather than from whatever the ids resolve to now (indices shift).
    Removal tolerates Live having already dropped the observer -- after a Looper clear,
    a device delete, or a client that died without stopping -- and always forgets the
    key, so a stale entry can never block the next registration.
    """

    def __init__(self, logger):
        self.logger = logger
        self._entries = {}

    def add(self, key, parameter, callback) -> None:
        self.remove(key)
        parameter.add_value_listener(callback)
        self._entries[key] = (parameter, callback)

    def remove(self, key) -> None:
        entry = self._entries.pop(key, None)
        if entry is None:
            return
        parameter, callback = entry
        try:
            parameter.remove_value_listener(callback)
        except Exception as e:
            self.logger.info("Listener for %s already gone (benign): %s" % (str(key), e))

    def clear_all(self) -> None:
        for key in list(self._entries.keys()):
            self.remove(key)


class DeviceHandler(AbletonOSCHandler):
    def __init__(self, manager):
        super().__init__(manager)
        self.class_identifier = "device"

    def clear_api(self):
        super().clear_api()
        self._param_listeners.clear_all()

    def init_api(self):
        self._param_listeners = _ParamListeners(self.logger)

        def create_device_callback(func, *args, include_ids: bool = False):
            def device_callback(params: Tuple[Any]):
                track_index, device_index = int(params[0]), int(params[1])
                device = self.song.tracks[track_index].devices[device_index]
                if (include_ids):
                    rv = func(device, *args, params[0:])
                else:
                    rv = func(device, *args, params[2:])

                if rv is not None:
                    return (track_index, device_index, *rv)

            return device_callback

        methods = [
        ]
        properties_r = [
            "class_name",
            "name",
            "type"
        ]
        properties_rw = [
        ]

        for method in methods:
            self.osc_server.add_handler("/live/device/%s" % method,
                                        create_device_callback(self._call_method, method))

        for prop in properties_r + properties_rw:
            self.osc_server.add_handler("/live/device/get/%s" % prop,
                                        create_device_callback(self._get_property, prop))
            self.osc_server.add_handler("/live/device/start_listen/%s" % prop,
                                        create_device_callback(self._start_listen, prop))
            self.osc_server.add_handler("/live/device/stop_listen/%s" % prop,
                                        create_device_callback(self._stop_listen, prop))
        for prop in properties_rw:
            self.osc_server.add_handler("/live/device/set/%s" % prop,
                                        create_device_callback(self._set_property, prop))

        #--------------------------------------------------------------------------------
        # Device: Get/set parameter lists
        #--------------------------------------------------------------------------------
        def device_get_num_parameters(device, params: Tuple[Any] = ()):
            return len(device.parameters),

        def device_get_parameters_name(device, params: Tuple[Any] = ()):
            return tuple(parameter.name for parameter in device.parameters)

        def device_get_parameters_value(device, params: Tuple[Any] = ()):
            return tuple(parameter.value for parameter in device.parameters)

        def device_get_parameters_min(device, params: Tuple[Any] = ()):
            return tuple(parameter.min for parameter in device.parameters)

        def device_get_parameters_max(device, params: Tuple[Any] = ()):
            return tuple(parameter.max for parameter in device.parameters)

        def device_get_parameters_is_quantized(device, params: Tuple[Any] = ()):
            return tuple(parameter.is_quantized for parameter in device.parameters)

        def device_set_parameters_value(device, params: Tuple[Any] = ()):
            for index, value in enumerate(params):
                device.parameters[index].value = value

        self.osc_server.add_handler("/live/device/get/num_parameters", create_device_callback(device_get_num_parameters))
        self.osc_server.add_handler("/live/device/get/parameters/name", create_device_callback(device_get_parameters_name))
        self.osc_server.add_handler("/live/device/get/parameters/value", create_device_callback(device_get_parameters_value))
        self.osc_server.add_handler("/live/device/get/parameters/min", create_device_callback(device_get_parameters_min))
        self.osc_server.add_handler("/live/device/get/parameters/max", create_device_callback(device_get_parameters_max))
        self.osc_server.add_handler("/live/device/get/parameters/is_quantized", create_device_callback(device_get_parameters_is_quantized))
        self.osc_server.add_handler("/live/device/set/parameters/value", create_device_callback(device_set_parameters_value))

        #--------------------------------------------------------------------------------
        # Device: Drum rack pads
        #
        # A Drum Rack exposes 128 drum_pads, one per MIDI note, most of them empty.
        # Only pads that actually hold a chain make a sound, so only those are returned —
        # a caller wanting to map pads onto a controller wants the used notes, in note
        # order, and has no way to filter the empty ones itself.
        #--------------------------------------------------------------------------------
        def filled_drum_pads(device):
            if not getattr(device, "can_have_drum_pads", False):
                return []
            return sorted(
                (pad for pad in device.drum_pads if len(pad.chains) > 0),
                key=lambda pad: pad.note
            )

        def device_get_drum_pads_note(device, params: Tuple[Any] = ()):
            return tuple(pad.note for pad in filled_drum_pads(device))

        def device_get_drum_pads_name(device, params: Tuple[Any] = ()):
            return tuple(pad.name for pad in filled_drum_pads(device))

        self.osc_server.add_handler("/live/device/get/drum_pads/note", create_device_callback(device_get_drum_pads_note))
        self.osc_server.add_handler("/live/device/get/drum_pads/name", create_device_callback(device_get_drum_pads_name))

        #--------------------------------------------------------------------------------
        # Device: Address a device nested inside racks
        #
        # `device_index` only reaches a track's top-level devices, so anything inside a
        # rack is unaddressable. These take a dotted PATH instead, alternating device and
        # chain indices from the track down:
        #
        #     "2"       -> track.devices[2]
        #     "0.1.2"   -> track.devices[0].chains[1].devices[2]
        #
        # The path is echoed back verbatim, so a reply can be matched to its query the
        # same way the index-based handlers allow.
        #--------------------------------------------------------------------------------
        def resolve_device_path(track, path):
            parts = str(path).split(".")
            device = track.devices[int(parts[0])]
            index = 1
            while index < len(parts):
                device = device.chains[int(parts[index])].devices[int(parts[index + 1])]
                index += 2
            return device

        def create_device_path_callback(func):
            def device_path_callback(params: Tuple[Any]):
                track_index, path = int(params[0]), params[1]
                device = resolve_device_path(self.song.tracks[track_index], path)
                rv = func(device, params[2:])
                if rv is not None:
                    return (track_index, path, *rv)

            return device_path_callback

        self.osc_server.add_handler("/live/device/get/at_path/drum_pads/note", create_device_path_callback(device_get_drum_pads_note))
        self.osc_server.add_handler("/live/device/get/at_path/drum_pads/name", create_device_path_callback(device_get_drum_pads_name))

        #--------------------------------------------------------------------------------
        # Device: parameters of a device addressed by PATH (see resolve_device_path), so a
        # device nested in racks -- a Looper inside an Audio Effect Rack -- can be read,
        # written and observed exactly like a top-level one. Every reply and push echoes
        # (track, path, param) ahead of the value.
        #--------------------------------------------------------------------------------
        def path_parameter(params):
            track_index, path, param_index = int(params[0]), params[1], int(params[2])
            device = resolve_device_path(self.song.tracks[track_index], path)
            return track_index, path, param_index, device.parameters[param_index]

        def path_get_parameter_value(params):
            track_index, path, param_index, parameter = path_parameter(params)
            return track_index, path, param_index, parameter.value

        def path_set_parameter_value(params):
            track_index, path, param_index, parameter = path_parameter(params)
            parameter.value = params[3]
            return track_index, path, param_index, parameter.value

        def path_get_parameter_name(params):
            track_index, path, param_index, parameter = path_parameter(params)
            return track_index, path, param_index, parameter.name

        def path_start_listen_parameter_value(params):
            track_index, path, param_index, parameter = path_parameter(params)

            def push():
                self.osc_server.send("/live/device/get/at_path/parameter/value",
                                     (track_index, path, param_index, parameter.value))

            self._param_listeners.add(("path", track_index, str(path), param_index), parameter, push)
            push()

        def path_stop_listen_parameter_value(params):
            self._param_listeners.remove(("path", int(params[0]), str(params[1]), int(params[2])))

        self.osc_server.add_handler("/live/device/get/at_path/parameter/value", path_get_parameter_value)
        self.osc_server.add_handler("/live/device/set/at_path/parameter/value", path_set_parameter_value)
        self.osc_server.add_handler("/live/device/get/at_path/parameter/name", path_get_parameter_name)
        self.osc_server.add_handler("/live/device/start_listen/at_path/parameter/value", path_start_listen_parameter_value)
        self.osc_server.add_handler("/live/device/stop_listen/at_path/parameter/value", path_stop_listen_parameter_value)

        #--------------------------------------------------------------------------------
        # Device: Get/set individual parameters
        #--------------------------------------------------------------------------------
        def device_get_parameter_value(device, params: Tuple[Any] = ()):
            # Cast to ints so that we can tolerate floats from interfaces such as TouchOSC
            # that send floats by default.
            # https://github.com/ideoforms/AbletonOSC/issues/33
            param_index = int(params[0])
            return param_index, device.parameters[param_index].value
        
        # Uses str_for_value method to return the UI-friendly version of a parameter value (ex: "2500 Hz")
        def device_get_parameter_value_string(device, params: Tuple[Any] = ()):
            param_index = int(params[0])
            return param_index, device.parameters[param_index].str_for_value(device.parameters[param_index].value)
        
        def device_get_parameter_value_listener(device, params: Tuple[Any] = ()):

            def property_changed_callback():
                value = device.parameters[params[2]].value
                self.logger.info("Property %s changed of %s %s: %s" % ('value', 'device parameter', str(params), value))
                self.osc_server.send("/live/device/get/parameter/value", (*params, value,))

                value_string = device.parameters[params[2]].str_for_value(device.parameters[params[2]].value)
                self.logger.info("Property %s changed of %s %s: %s" % ('value_string', 'device parameter', str(params), value_string))
                self.osc_server.send("/live/device/get/parameter/value_string", (*params, value_string,))

            listener_key = ('device_parameter_value', tuple(params))
            if listener_key in self.listener_functions:
               device_get_parameter_remove_value_listener(device, params)

            self.logger.info("Adding listener for %s %s, property: %s" % ('device parameter', str(params), 'value'))
            device.parameters[params[2]].add_value_listener(property_changed_callback)
            self.listener_functions[listener_key] = property_changed_callback

            property_changed_callback()

        def device_get_parameter_remove_value_listener(device, params: Tuple[Any] = ()):
            listener_key = ('device_parameter_value', tuple(params))
            if listener_key in self.listener_functions:
                self.logger.info("Removing listener for %s %s, property %s" % (self.class_identifier, str(params), 'value'))
                listener_function = self.listener_functions[listener_key]
                device.parameters[params[2]].remove_value_listener(listener_function)
                del self.listener_functions[listener_key]
            else:
                self.logger.warning("No listener function found for property: %s (%s)" % (prop, str(params)))

        def device_set_parameter_value(device, params: Tuple[Any] = ()):
            param_index, param_value = params[:2]
            param_index = int(param_index)
            device.parameters[param_index].value = param_value
            # Confirm with the value Live kept, in the same shape as get/parameter/value.
            return param_index, device.parameters[param_index].value

        def device_get_parameter_name(device, params: Tuple[Any] = ()):
            param_index = int(params[0])
            return param_index, device.parameters[param_index].name

        self.osc_server.add_handler("/live/device/get/parameter/value", create_device_callback(device_get_parameter_value))
        self.osc_server.add_handler("/live/device/get/parameter/value_string", create_device_callback(device_get_parameter_value_string))
        self.osc_server.add_handler("/live/device/set/parameter/value", create_device_callback(device_set_parameter_value))
        self.osc_server.add_handler("/live/device/get/parameter/name", create_device_callback(device_get_parameter_name))
        self.osc_server.add_handler("/live/device/start_listen/parameter/value", create_device_callback(device_get_parameter_value_listener, include_ids = True))
        self.osc_server.add_handler("/live/device/stop_listen/parameter/value", create_device_callback(device_get_parameter_remove_value_listener, include_ids = True))
