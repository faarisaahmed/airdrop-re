import argparse
import json

from airdrop_re import continuity
from airdrop_re.receiver import links_in
from airdrop_re.sender import build_ask, is_link, parse_extra


def args(**kw):
    base = dict(name="test", bundle_id=None, transfer_type=None, ask_extra=None)
    base.update(kw)
    return argparse.Namespace(**base)


def test_links_in_keeps_strings_and_strips_control_chars():
    ask = {"Items": ["https://example.com/", "https://evil.example/\x1b[2J", 42]}
    assert links_in(ask) == ["https://example.com/", "https://evil.example/[2J"]
    assert links_in({}) == []
    assert links_in({"Items": None}) == []


def test_is_link():
    assert is_link("https://example.com")
    assert is_link("HTTP://example.com")
    assert not is_link("notes.txt")
    assert not is_link("file:///etc/passwd")


def test_parse_extra_hex_and_nesting():
    extra = parse_extra(json.dumps({"A": True, "B": "hex:00ff", "C": {"D": ["hex:01", "x"]}}))
    assert extra == {"A": True, "B": b"\x00\xff", "C": {"D": [b"\x01", "x"]}}
    assert parse_extra(None) == {}


def test_build_ask_minimal_fields_and_transfer_type():
    ask = build_ask(args(transfer_type="files"), [{"FileName": "a.txt"}])
    for key in ("SenderComputerName", "BundleID", "SenderModelName", "SenderID",
                "ConvertMediaFormats", "Files"):
        assert key in ask
    assert ask["TransferType"] == {"files": {}}
    assert len(ask["SenderID"]) == 12
    assert "TransferType" not in build_ask(args(), [])


def test_build_ask_extra_overrides():
    ask = build_ask(args(ask_extra='{"BundleID": "com.example"}'), [])
    assert ask["BundleID"] == "com.example"


def test_continuity_names_0x16():
    msgs = continuity.decode(bytes.fromhex("160800" + "11" * 7), set())
    assert msgs[0][0] == "DeviceID?"
