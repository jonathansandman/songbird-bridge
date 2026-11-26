import Live
from typing import Tuple
from .handler import AbletonOSCHandler

class ApplicationHandler(AbletonOSCHandler):
    def init_api(self):
        #--------------------------------------------------------------------------------
        # Generic callbacks
        #--------------------------------------------------------------------------------
        def get_version(_) -> Tuple:
            application = Live.Application.get_application()
            return application.get_major_version(), application.get_minor_version()
        self.osc_server.add_handler("/live/application/get/version", get_version)
        self.osc_server.send("/live/startup")

        def get_average_process_usage(_) -> Tuple:
            application = Live.Application.get_application()
            return application.average_process_usage,
        self.osc_server.add_handler("/live/application/get/average_process_usage", get_average_process_usage)
        self.osc_server.send("/live/application/get/average_process_usage")

        def get_control_surfaces(_) -> Tuple:
            #--------------------------------------------------------------------------------
            # One identifier per Control Surface slot, in preferences order, with "" for an
            # empty slot. The identifier is the top-level package of the script's class,
            # which is the script's folder name in MIDI Remote Scripts (e.g. "KeyLab_mk3",
            # "AbletonOSC") — stable across locales, unlike the name shown in preferences.
            #--------------------------------------------------------------------------------
            application = Live.Application.get_application()
            return tuple("" if surface is None else type(surface).__module__.split(".")[0]
                         for surface in application.control_surfaces)
        self.osc_server.add_handler("/live/application/get/control_surfaces", get_control_surfaces)
