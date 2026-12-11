"""
Address a track by session id instead of by position: `/live/by_id/<rest> <sid> <args...>`.

Runs the existing `/live/<rest>` handler on the track whose session id (`str(track._live_ptr)`,
the `session_id` that `track_snapshot` reports) is `<sid>` *at the moment the message is
handled*. Resolving the id and running the handler happen in one step on Live's main thread, so
a hand edit that shifts the track indices cannot land the write on a neighbour. That atomicity
is why this lives in the bridge: a client that resolved the id itself would always leave a
window between its lookup and its write.

Generic on purpose: no song, loop or Songbird knowledge. No Live imports, so the logic can be
tested offline (tests/offline_by_id.py).
"""

PREFIX = "/live/by_id/"

# Only addresses whose first argument is a track index. Everything else (song, scene, view,
# api) has no track to resolve.
ALLOWED = ("track/", "clip_slot/", "clip/", "device/")


def index_of(tracks, sid):
    """Index of the track whose session id is `sid`, or None."""
    sid = str(sid)
    for index, track in enumerate(tracks):
        if str(track._live_ptr) == sid:
            return index
    return None


def handle(address, params, callbacks, resolve, send, log_error):
    """
    Handle one `/live/by_id/...` message.

    `callbacks` maps `/live/...` addresses to handlers taking a params tuple and returning a
    tuple or None; `resolve(sid)` returns a track index or None; `send(address, params)` replies
    to the client; `log_error(text)` reports a problem.

    - `/live/by_id/ok` replies `[1]`: the capability probe.
    - An address outside ALLOWED, or one with no handler, runs nothing.
    - An unknown sid runs nothing and replies `/live/by_id/unknown [sid, rest]`.
    - Otherwise the handler runs with the index in place of the sid. A reply that leads with
      that index is re-addressed with the sid; any other reply is passed on unchanged; no
      reply means none is sent.
    """
    rest = address[len(PREFIX):]
    if rest == "ok":
        send(address, (1,))
        return
    if not rest.startswith(ALLOWED):
        log_error("AbletonOSC: by_id address not allowed: %s" % address)
        return
    callback = callbacks.get("/live/" + rest)
    if callback is None:
        log_error("AbletonOSC: Unknown OSC address: %s" % address)
        return
    if not params:
        log_error("AbletonOSC: by_id needs a session id: %s" % address)
        return
    sid = str(params[0])
    index = resolve(sid)
    if index is None:
        log_error("AbletonOSC: by_id: no track with session id %s (%s)" % (sid, rest))
        send(PREFIX + "unknown", (sid, rest))
        return
    # A list, as the server hands one to a handler: some handlers do `[track_index] + params[1:]`.
    rv = callback([index] + list(params[1:]))
    if rv is None:
        return
    assert isinstance(rv, tuple)
    if rv and rv[0] == index:
        rv = (sid,) + rv[1:]
    send(address, rv)
