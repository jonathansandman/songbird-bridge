from . import client, wait_one_tick

#--------------------------------------------------------------------------------
# Test generic application features
#--------------------------------------------------------------------------------

def test_application_test(client):
    assert client.query("/live/test")

def test_application_get_version(client):
    rv = client.query("/live/application/get/version")
    assert len(rv) == 2 and rv[0] in (11, 12)

def test_application_get_control_surfaces(client):
    rv = client.query("/live/application/get/control_surfaces")
    # This script is itself loaded into a slot, so the reply is never empty.
    assert all(isinstance(name, str) for name in rv) and "AbletonOSC" in rv

def test_application_error(client):
    client.send_message("/live/clip/get/color", (0, 10))
    response = client.await_message("/live/error")
    assert response[0] == "Error handling OSC message: Index out of range"
