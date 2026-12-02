"""
Offline check of the watchdog logic with a fake clock; needs no running Live.

    python3 tests/offline_watchdog.py

Not named test_*: the pytest suite in this folder talks to a running Live.
"""
import importlib.util
import json
import os

path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "abletonosc", "watchdog.py")
spec = importlib.util.spec_from_file_location("watchdog", path)
watchdog = importlib.util.module_from_spec(spec)
spec.loader.exec_module(watchdog)

now = [0.0]
sent = []
dog = watchdog.Watchdog(clock=lambda: now[0])
dispatch = lambda address, args: sent.append((address, args))
plan = json.dumps([["/a", 1, "x"], ["/b", 2]])

# Unarmed never fires.
now[0] = 100.0
assert not dog.check(dispatch)

# Fed within the timeout never fires.
assert dog.arm(3000, plan) == 2
for _ in range(200):
    now[0] += 2.0
    assert not dog.check(dispatch)
    dog.feed()
now[0] += 3.0
assert not dog.check(dispatch)
assert dog.state() == (1, 0, 3000)

# Quiet past the timeout: fires once, in order, then stays quiet.
now[0] += 0.1
assert dog.check(dispatch)
assert sent == [("/a", [1, "x"]), ("/b", [2])]
now[0] += 100.0
assert not dog.check(dispatch)
assert len(sent) == 2

# Re-arming keeps the fired report; it is given exactly once.
dog.arm(3000, plan)
assert dog.state()[:2] == (1, 1)
assert dog.state()[:2] == (1, 0)

# Disarm.
dog.disarm()
now[0] += 100.0
assert not dog.check(dispatch)

# A bad payload raises and keeps the previous arming.
dog.arm(3000, plan)
for bad in ("not json", "{}", "[[1]]", '[["/live/watchdog/disarm"]]'):
    try:
        dog.arm(3000, bad)
    except ValueError:
        pass
    else:
        raise AssertionError("accepted %s" % bad)
assert dog.armed

# One failing message does not stop the rest.
del sent[:]
def flaky(address, args):
    if address == "/a":
        raise RuntimeError("boom")
    sent.append(address)
now[0] += 4.0
assert dog.check(flaky)
assert sent == ["/b"]

# Only the arming client's address (or a doorbell) feeds it.
me, stray = ("127.0.0.1", 11001), ("127.0.0.1", 5000)
dog.arm(3000, plan, me)
now[0] += 2.0
dog.feed(me)
now[0] += 2.0
dog.feed()
now[0] += 2.0
dog.feed(stray)
assert not dog.check(dispatch)
now[0] += 2.0
dog.feed(stray)
assert dog.check(dispatch)

print("watchdog: ok")
