import io
import os
import tempfile

from airdrop_re import cpio, dvzip


def roundtrip(data: bytes):
    with tempfile.TemporaryDirectory() as d:
        src = os.path.join(d, "f.bin")
        open(src, "wb").write(data)
        body = io.BytesIO()
        dvzip.encode_stream(dvzip.cpio_odc([("./f.bin", src)]), body)
        enc = os.path.join(d, "body.dvzip")
        open(enc, "wb").write(body.getvalue())
        dvzip.decode_file(enc, os.path.join(d, "out.cpio"))
        os.mkdir(os.path.join(d, "x"))
        x = cpio.Extractor(os.path.join(d, "x"))
        x.feed(open(os.path.join(d, "out.cpio"), "rb").read())
        x.close()
        return open(os.path.join(d, "x", "f.bin"), "rb").read()


def test_compressible():
    data = b"hello airdrop " * 50_000
    assert roundtrip(data) == data


def test_incompressible_uses_raw_blocks():
    data = os.urandom(400_000)
    assert roundtrip(data) == data


def test_raw_flag_parsing():
    # one raw block (bit 31 set) of 3 bytes
    with tempfile.TemporaryDirectory() as d:
        p = os.path.join(d, "b")
        open(p, "wb").write(b"\x80\x00\x00\x03abc")
        out = os.path.join(d, "o")
        assert dvzip.decode_file(p, out) == (1, 1, 3)
        assert open(out, "rb").read() == b"abc"


def test_stream_decoder_matches_file_decoder_with_odd_chunks():
    data = os.urandom(300_000) + b"abc" * 100_000
    body = b"".join(dvzip.encode_iter([data]))
    dec = dvzip.StreamDecoder()
    out = b"".join(dec.feed(body[i:i + 777]) for i in range(0, len(body), 777))
    dec.close()
    assert out == data
    assert dec.blocks == len(range(0, len(data), dvzip.BLOCK))
