import os

import pytest

from airdrop_re import cpio, dvzip


def entry(name, mode, data=b""):
    nb = name.encode() + b"\0"
    h = (b"070707" + b"%06o" % 0 + b"%06o" % 1 + b"%06o" % mode + b"%06o" % 501 + b"%06o" % 20 +
         b"%06o" % 1 + b"%06o" % 0 + b"%011o" % 0 + b"%06o" % len(nb) + b"%011o" % len(data))
    return h + nb + data


TRAILER = entry("TRAILER!!!", 0)


def extract(tmp_path, archive, step=1000):
    x = cpio.Extractor(str(tmp_path))
    for i in range(0, len(archive), step):
        x.feed(archive[i:i + step])
    x.close()
    return x


def test_roundtrip_with_our_encoder_and_appledouble_skipped(tmp_path):
    src = tmp_path / "src"
    src.mkdir()
    (src / "a.bin").write_bytes(os.urandom(200_001))
    (src / "._a.bin").write_bytes(b"metadata")
    archive = b"".join(dvzip.cpio_odc([("./a.bin", str(src / "a.bin")), ("./._a.bin", str(src / "._a.bin"))]))
    out = tmp_path / "out"
    out.mkdir()
    x = extract(out, archive, 77)
    assert x.files == ["a.bin"]
    assert (out / "a.bin").read_bytes() == (src / "a.bin").read_bytes()
    assert not (out / "._a.bin").exists()


def test_directories_and_empty_files(tmp_path):
    archive = (entry(".", 0o040755) + entry("./Folder", 0o040755) + entry("./Folder/x.txt", 0o100644, b"hi") +
               entry("./empty", 0o100644) + TRAILER)
    x = extract(tmp_path, archive, 5)
    assert x.dirs == ["Folder"] and x.files == ["Folder/x.txt", "empty"]
    assert (tmp_path / "Folder" / "x.txt").read_bytes() == b"hi"
    assert (tmp_path / "empty").read_bytes() == b""


@pytest.mark.parametrize("name", ["../evil", "./a/../../evil", "/etc/evil"])
def test_refuses_escaping_paths(tmp_path, name):
    out = tmp_path / "out"
    out.mkdir()
    archive = entry(name, 0o100644, b"x") + TRAILER
    if name.startswith("/"):
        # absolute names are made relative, never written outside
        extract(out, archive)
        assert (out / "etc" / "evil").exists()
    else:
        with pytest.raises(cpio.CpioError):
            extract(out, archive)
    assert not (tmp_path / "evil").exists()


def test_refuses_symlinks_and_truncation(tmp_path):
    with pytest.raises(cpio.CpioError):
        extract(tmp_path, entry("./link", 0o120777, b"/etc/passwd") + TRAILER)
    with pytest.raises(cpio.CpioError):
        extract(tmp_path, entry("./f", 0o100644, b"abc"))


def test_folder_roundtrip_skips_symlinks(tmp_path):
    src = tmp_path / "Trip"
    (src / "day1").mkdir(parents=True)
    (src / "day1" / "a.jpg").write_bytes(b"A" * 1000)
    (src / "notes.txt").write_bytes(b"hello")
    (src / "empty").mkdir()
    (src / "link").symlink_to("/etc/hosts")
    archive = b"".join(dvzip.cpio_odc([("./Trip", str(src))]))
    out = tmp_path / "out"
    out.mkdir()
    x = extract(out, archive)
    assert sorted(x.files) == ["Trip/day1/a.jpg", "Trip/notes.txt"]
    assert (out / "Trip" / "day1" / "a.jpg").read_bytes() == b"A" * 1000
    assert (out / "Trip" / "empty").is_dir()
    assert not (out / "Trip" / "link").exists()
