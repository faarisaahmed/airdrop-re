"""Streaming extractor for the odc ("070707") cpio archives inside AirDrop uploads.

Works on any OS (GNU tar can't read cpio) and extracts while the upload is
still arriving, so files are written to disk exactly once.

Entry names come from the sender and are untrusted: absolute paths, `..`
components and anything but regular files and directories are refused.
"""
import os
import stat

MAGIC = b"070707"
HEADER = 76  # magic 6, dev 6, ino 6, mode 6, uid 6, gid 6, nlink 6, rdev 6, mtime 11, namesize 6, filesize 11


class CpioError(ValueError):
    pass


def safe_relpath(name):
    """'./a/b.jpg' -> 'a/b.jpg'. None for the archive root. Raises on escapes."""
    parts = []
    for p in name.replace("\\", "/").split("/"):
        if p in ("", "."):
            continue
        if p == ".." or "\0" in p:
            raise CpioError(f"unsafe path in archive: {name!r}")
        parts.append(p)
    return os.path.join(*parts) if parts else None


class Extractor:
    """feed() decoded bytes; files appear under `root`. `files` lists what was written."""

    def __init__(self, root, keep_appledouble=False):
        self.root = os.path.realpath(root)
        self.keep_appledouble = keep_appledouble
        self.buf = bytearray()
        self.cur = None        # open file object for the current entry's data
        self.left = 0          # data bytes still expected for the current entry
        self.done = False
        self.files = []        # top-level-relative paths of regular files written
        self.dirs = []

    def _target(self, rel):
        path = os.path.realpath(os.path.join(self.root, rel))
        if not path.startswith(self.root + os.sep):
            raise CpioError(f"path escapes the output folder: {rel!r}")
        return path

    def _header(self):
        h = bytes(self.buf[:HEADER])
        if h[:6] != MAGIC:
            raise CpioError(f"bad cpio magic {h[:6]!r}")
        try:
            mode = int(h[18:24], 8)
            namesize = int(h[59:65], 8)
            filesize = int(h[65:76], 8)
        except ValueError:
            raise CpioError("corrupt cpio header")
        if len(self.buf) < HEADER + namesize:
            return False
        name = bytes(self.buf[HEADER:HEADER + namesize]).rstrip(b"\0").decode("utf-8", "replace")
        del self.buf[:HEADER + namesize]
        if name == "TRAILER!!!":
            self.done = True
            return True
        rel = safe_relpath(name)
        self.left = filesize
        self.cur = None
        base = os.path.basename(rel or "")
        if rel is None:
            pass
        elif stat.S_ISDIR(mode):
            os.makedirs(self._target(rel), exist_ok=True)
            self.dirs.append(rel)
        elif stat.S_ISREG(mode):
            if base.startswith("._") and not self.keep_appledouble:
                self.cur = None  # macOS metadata; skip its data
            else:
                path = self._target(rel)
                os.makedirs(os.path.dirname(path), exist_ok=True)
                self.cur = open(path, "wb")
                self.files.append(rel)
        else:
            raise CpioError(f"unsupported entry type {oct(mode)} for {name!r}")
        if self.left == 0:
            self._finish()
        return True

    def _finish(self):
        if self.cur:
            self.cur.close()
            self.cur = None

    def feed(self, data):
        self.buf += data
        while self.buf and not self.done:
            if self.left:
                n = min(self.left, len(self.buf))
                if self.cur:
                    self.cur.write(self.buf[:n])
                del self.buf[:n]
                self.left -= n
                if not self.left:
                    self._finish()
                continue
            if len(self.buf) < HEADER or not self._header():
                break

    def close(self):
        self._finish()
        if not self.done:
            raise CpioError("archive ended early (no trailer)")
