"""Bridge, end to end on localhost: a fake iPhone sends to our receiver, the web page accepts."""
import argparse
import http.client
import json
import os
import plistlib
import ssl
import threading
import time

import pytest

from airdrop_re import bridge, dvzip, receiver


@pytest.fixture
def rig(tmp_path):
    args = argparse.Namespace(name="Test Bridge", browse_seconds=1, no_wake=True, verbose=False,
                              out=str(tmp_path / "out"))
    b = bridge.Bridge(args)

    cert, key = receiver.ensure_cert(str(tmp_path / "certs"), "rsa")
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.load_cert_chain(cert, key)
    bridge.BridgeAirDropServer.bridge = b
    rx = bridge.BridgeAirDropServer(("::1", 0), receiver.AirDropHandler)
    rx.ctx, rx.name, rx.model = ctx, "Test Bridge", "Mac"
    rx.session_dir, rx.counter, rx.verbose = str(tmp_path), 0, False
    rx.out_dir = str(tmp_path / "out")
    os.makedirs(rx.out_dir)
    threading.Thread(target=rx.serve_forever, daemon=True).start()

    web = bridge.WebServer(("127.0.0.1", 0), bridge.WebHandler)
    web.bridge, web.key = b, "sekrit"
    threading.Thread(target=web.serve_forever, daemon=True).start()
    yield b, rx.server_address[1], web.server_address[1]
    rx.shutdown()
    web.shutdown()


def phone(port):
    c = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    c.check_hostname, c.verify_mode = False, ssl.CERT_NONE
    return http.client.HTTPSConnection("::1", port, context=c, timeout=10)


def web(port, method, path, body=None, key="sekrit"):
    c = http.client.HTTPConnection("127.0.0.1", port, timeout=30)
    c.request(method, path, json.dumps(body) if body is not None else None,
              {"X-Key": key, "Content-Type": "application/json"} if key else {})
    r = c.getresponse()
    return r.status, r.read()


def wait_pending(web_port):
    for _ in range(50):
        _, data = web(web_port, "GET", "/api/state")
        pending = [r for r in json.loads(data)["incoming"] if r["status"] == "pending"]
        if pending:
            return pending[0]
        time.sleep(0.1)
    raise AssertionError("no pending request appeared")


def ask_body(files=(), links=()):
    return plistlib.dumps({"SenderComputerName": "Fake iPhone", "BundleID": "x", "SenderModelName": "iPhone",
                           "SenderID": "aabbccddeeff", "ConvertMediaFormats": False, "Items": list(links),
                           "Files": [{"FileName": f} for f in files]}, fmt=plistlib.FMT_BINARY)


def test_key_required(rig):
    _, _, wp = rig
    assert web(wp, "GET", "/api/state", key=None)[0] == 403
    assert web(wp, "GET", "/api/state", key="wrong")[0] == 403
    status, page = web(wp, "GET", "/", key=None)
    assert status == 200 and b"AirDrop Bridge" in page


def test_accept_on_page_then_download(rig, tmp_path):
    b, rp, wp = rig
    data = os.urandom(300_000)
    src = tmp_path / "photo.jpg"
    src.write_bytes(data)

    result = {}
    conn = phone(rp)

    def iphone():
        conn.request("POST", "/Ask", ask_body(["photo.jpg"]))
        r = conn.getresponse()
        r.read()
        result["ask"] = r.status
        if r.status == 200:
            body = b"".join(dvzip.encode_iter(dvzip.cpio_odc([("./photo.jpg", str(src))])))
            conn.request("POST", "/Upload", body, {"Content-Type": "application/x-dvzip"})
            r = conn.getresponse()
            r.read()
            result["upload"] = r.status
    t = threading.Thread(target=iphone)
    t.start()

    req = wait_pending(wp)
    assert req["sender"] == "Fake iPhone" and req["files"] == ["photo.jpg"]
    assert web(wp, "POST", "/api/answer", {"id": req["id"], "accept": True})[0] == 200
    t.join(10)
    assert result == {"ask": 200, "upload": 200}

    state = json.loads(web(wp, "GET", "/api/state")[1])
    got = [r for r in state["received"] if r["kind"] == "file"]
    assert got[0]["name"] == "photo.jpg" and got[0]["from"] == "Fake iPhone"
    status, body = web(wp, "GET", f"/files/{got[0]['id']}?k=sekrit", key=None)
    assert status == 200 and body == data
    assert web(wp, "GET", f"/files/{got[0]['id']}", key=None)[0] == 403


def test_decline_on_page_returns_401(rig):
    b, rp, wp = rig
    result = {}

    def iphone():
        conn = phone(rp)
        conn.request("POST", "/Ask", ask_body(links=["https://example.com/"]))
        result["ask"] = conn.getresponse().status
    t = threading.Thread(target=iphone)
    t.start()
    req = wait_pending(wp)
    assert req["links"] == ["https://example.com/"]
    web(wp, "POST", "/api/answer", {"id": req["id"], "accept": False})
    t.join(10)
    assert result["ask"] == 401
    # answering twice is refused
    assert web(wp, "POST", "/api/answer", {"id": req["id"], "accept": True})[0] == 409


def test_accepted_link_shows_up(rig):
    b, rp, wp = rig
    def iphone():
        c = phone(rp)
        c.request("POST", "/Ask", ask_body(links=["https://example.org/x"]))
        c.getresponse().read()
    t = threading.Thread(target=iphone)
    t.start()
    web(wp, "POST", "/api/answer", {"id": wait_pending(wp)["id"], "accept": True})
    t.join(10)
    state = json.loads(web(wp, "GET", "/api/state")[1])
    last = state["received"][-1]
    assert (last["kind"], last["url"], last["from"]) == ("link", "https://example.org/x", "Fake iPhone")


def stage(wp, name, data, batch=""):
    c = http.client.HTTPConnection("127.0.0.1", wp, timeout=10)
    c.request("POST", "/api/stage" + (f"?batch={batch}" if batch else ""), data,
              {"X-Key": "sekrit", "X-Filename": name})
    r = c.getresponse()
    return r.status, json.loads(r.read())


def test_stage_keeps_folders_and_refuses_escapes(rig):
    b, _, wp = rig
    status, body = stage(wp, "Trip%2Fday1%2Fa.jpg", b"A")
    assert status == 200
    batch = body["batch"]
    assert stage(wp, "Trip%2Fnotes.txt", b"N", batch)[0] == 200
    assert stage(wp, "solo.txt", b"S", batch)[0] == 200
    root = b.batches[batch]
    assert open(os.path.join(root, "Trip", "day1", "a.jpg"), "rb").read() == b"A"
    assert sorted(os.listdir(root)) == ["Trip", "solo.txt"]
    status, body = stage(wp, "..%2F..%2Fevil.txt", b"x", batch)
    assert status == 400 and "unsafe" in body["error"]
    assert stage(wp, "x.txt", b"x", "nope")[0] == 400


def test_download_all_zip(rig, tmp_path):
    import io
    import zipfile
    b, _, _ = rig
    b.args.out = str(tmp_path)
    for name, data in (("a.txt", b"one"), ("Folder/b.txt", b"two")):
        p = tmp_path / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data)
        b.on_file(str(p), {"sender": "Fake iPhone"})
    buf = io.BytesIO()

    class NoSeek:
        def write(self, x):
            return buf.write(x)

        def flush(self):
            pass
    b.zip_all(NoSeek())
    z = zipfile.ZipFile(io.BytesIO(buf.getvalue()))
    assert sorted(z.namelist()) == ["Folder/b.txt", "a.txt"]
    assert z.read("Folder/b.txt") == b"two"
