"""
Offline check of the by-id dispatcher; needs no running Live.

    python3 tests/offline_by_id.py

Not named test_*: the pytest suite in this folder talks to a running Live.
"""
import importlib.util
import os

path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "abletonosc", "by_id.py")
spec = importlib.util.spec_from_file_location("by_id", path)
by_id = importlib.util.module_from_spec(spec)
spec.loader.exec_module(by_id)


class Track:
    def __init__(self, ptr):
        self._live_ptr = ptr
        self.arm = False
        self.fired = []


tracks = [Track(1001), Track(1002), Track(1003)]
sent, errors = [], []


def set_arm(params):
    track = tracks[params[0]]
    track.arm = bool(params[1])
    return (params[0], track.arm)


def fire(params):
    tracks[params[0]].fired.append(params[1])


def get_name(params):
    return ("x", params[0])  # does not lead with the index: passed on unchanged


deleted = []


def delete_track(params):
    # create_track_callback(include_track_id=True): `[track_index] + params[1:]` needs a list.
    args = [params[0]] + params[1:]
    deleted.append(args)


def slot_value(params):
    # clip_slot-style: (track, slot, value) in, (track, slot, value) out.
    return (params[0], params[1], "v")


callbacks = {
    "/live/track/delete": delete_track,
    "/live/clip_slot/get/thing": slot_value,
    "/live/track/set/arm": set_arm,
    "/live/clip_slot/fire": fire,
    "/live/track/get/odd": get_name,
    "/live/song/set/tempo": lambda p: (p[0],),
}
resolve = lambda sid: by_id.index_of(tracks, sid)


def run(address, params):
    by_id.handle(address, params, callbacks, resolve, lambda a, p: sent.append((a, p)), errors.append)


# Probe.
run("/live/by_id/ok", ())
assert sent.pop() == ("/live/by_id/ok", (1,))

# Write by id; the reply carries the sid.
run("/live/by_id/track/set/arm", ("1002", 1))
assert tracks[1].arm and not tracks[0].arm
assert sent.pop() == ("/live/by_id/track/set/arm", ("1002", True))

# A hand insert shifts every index: the same sid still hits the same track.
tracks.insert(0, Track(2000))
run("/live/by_id/track/set/arm", ("1003", 1))
assert tracks[3]._live_ptr == 1003 and tracks[3].arm and not tracks[0].arm and not tracks[1].arm
assert sent.pop() == ("/live/by_id/track/set/arm", ("1003", True))

# An action with no reply sends nothing, and runs on the right track.
run("/live/by_id/clip_slot/fire", ("1001", 4))
assert tracks[1].fired == [4] and not sent

# A sid given as a number still resolves.
run("/live/by_id/clip_slot/fire", (1001, 5))
assert tracks[1].fired == [4, 5]

# A reply that does not lead with the index passes unchanged.
run("/live/by_id/track/get/odd", ("1001",))
assert sent.pop() == ("/live/by_id/track/get/odd", ("x", 1))

# A deleted track: nothing runs, the client is told.
before = [t.arm for t in tracks]
del tracks[3]
run("/live/by_id/track/set/arm", ("1003", 0))
assert [t.arm for t in tracks] == before[:3] and errors
assert sent.pop() == ("/live/by_id/unknown", ("1003", "track/set/arm"))
assert not sent

# Outside the allowed prefixes, unregistered, or without a sid: nothing runs.
errors.clear()
run("/live/by_id/song/set/tempo", ("1001", 120))
run("/live/by_id/track/set/nonsense", ("1001", 1))
run("/live/by_id/track/set/arm", ())
assert not sent and len(errors) == 3

# Handlers that concatenate a list (delete, start_listen style) work through the dispatcher.
run("/live/by_id/track/delete", ("1002",))
assert deleted[-1][0] == [t._live_ptr for t in tracks].index(1002) and not sent

# A (track, slot, value) reply is re-addressed with the sid.
run("/live/by_id/clip_slot/get/thing", ("1001", 3))
assert sent.pop() == ("/live/by_id/clip_slot/get/thing", ("1001", 3, "v"))

# The watchdog dispatches registered messages (JSON lists) through the same handler.
wd_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "abletonosc", "watchdog.py")
wspec = importlib.util.spec_from_file_location("watchdog", wd_path)
watchdog = importlib.util.module_from_spec(wspec)
wspec.loader.exec_module(watchdog)
import json

now = [0.0]
dog = watchdog.Watchdog(clock=lambda: now[0])
dog.arm(1000, json.dumps([["/live/by_id/track/set/arm", "1001", 1], ["/live/by_id/track/delete", "1002"]]))
now[0] = 5.0
n_deleted = len(deleted)
assert dog.check(lambda address, args: run(address, tuple(args)))
assert [t for t in tracks if t._live_ptr == 1001][0].arm and len(deleted) == n_deleted + 1

print("ok")
