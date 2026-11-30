import io
import socket

import pytest

from airdrop_re import continuity, system


def test_airdrop_beacon_decodes_as_airdrop():
    msgs = continuity.decode(system.AIRDROP_BEACON[2:], set())
    assert msgs[0][0] == "AirDrop"
    assert system.AIRDROP_BEACON[:2] == b"\x4c\x00" and len(system.AIRDROP_BEACON) == 2 + 2 + 18


def test_prepare_socket_does_not_fail():
    s = socket.socket(socket.AF_INET6, socket.SOCK_STREAM)
    system.prepare_socket(s)
    s.close()


def test_to_jpeg_from_png_bytes():
    PIL = pytest.importorskip("PIL.Image")
    buf = io.BytesIO()
    PIL.new("RGB", (800, 400), (200, 30, 30)).save(buf, "PNG")
    out = system.to_jpeg(buf.getvalue(), 100)
    assert out and out[:3] == b"\xff\xd8\xff"
    with PIL.open(io.BytesIO(out)) as im:
        assert max(im.size) <= 100


def test_mdns_backend_has_the_same_api():
    pytest.importorskip("zeroconf")
    from airdrop_re import mdns_zeroconf
    names = ("Registration", "HostRecord", "browse", "browse_types", "resolve", "addr_v6")
    assert all(hasattr(mdns_zeroconf, n) for n in names)
    if system.IS_MAC:
        from airdrop_re import bonjour
        assert all(hasattr(bonjour, n) for n in names)
