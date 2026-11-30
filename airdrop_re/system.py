"""Everything OS-specific lives here, so the protocol code runs on macOS and Linux.

macOS: the system provides AWDL (`awdl0`), mDNSResponder and the Bluetooth
wake beacon. Linux: an open AWDL implementation (OWL or owly) provides the
interface, python-zeroconf does mDNS and BlueZ sends the beacon.

Set AIRDROP_IFACE to use an interface other than `awdl0`.
"""
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time

IS_MAC = sys.platform == "darwin"
IS_LINUX = sys.platform.startswith("linux")
IFACE = os.environ.get("AIRDROP_IFACE", "awdl0")

SO_RECV_ANYIF = 0x1104  # macOS only

# BLE manufacturer data that makes nearby iPhones start AirDrop discovery:
# Apple company ID, then Continuity TLV 0x05 (AirDrop), length 18:
# 8 zero bytes, version 1, four 2-byte truncated contact hashes, a zero.
# Zeroed hashes are enough for "Everyone" mode. (?)
AIRDROP_BEACON = bytes.fromhex("4c00" + "0512" + "00" * 8 + "01" + "0000" * 4 + "00")


def mdns():
    """The DNS-SD backend: Apple's dns_sd on macOS, python-zeroconf elsewhere."""
    if IS_MAC and not os.environ.get("AIRDROP_ZEROCONF"):
        from . import bonjour
        return bonjour
    try:
        from . import mdns_zeroconf
    except ImportError:
        sys.exit("mDNS on this OS needs python-zeroconf:  pip install 'airdrop-re[linux]'")
    return mdns_zeroconf


def prepare_socket(s):
    """Options every AirDrop socket needs on this OS."""
    if IS_MAC:
        # awdl0 is a "restricted" interface: without this the kernel RSTs every SYN.
        s.setsockopt(socket.SOL_SOCKET, SO_RECV_ANYIF, 1)
    # A bigger window helps on AWDL's channel-hopping, high-latency link.
    for opt in (socket.SO_RCVBUF, socket.SO_SNDBUF):
        try:
            s.setsockopt(socket.SOL_SOCKET, opt, 4 << 20)
        except OSError:
            pass


def iface_address(iface=IFACE):
    """Current IPv6 link-local address of the interface, or None."""
    if IS_LINUX:
        try:
            with open("/proc/net/if_inet6") as f:
                for line in f:
                    hexaddr, _, _, scope, _, name = line.split()
                    if name == iface and hexaddr.startswith("fe80"):
                        return socket.inet_ntop(socket.AF_INET6, bytes.fromhex(hexaddr))
        except OSError:
            return None
        return None
    out = subprocess.run(["ifconfig", iface], capture_output=True, text=True).stdout
    for line in out.splitlines():
        line = line.strip()
        if line.startswith("inet6 fe80:"):
            return line.split()[1].split("%")[0]
    return None


def has_iface(iface=IFACE):
    try:
        socket.if_nametoindex(iface)
        return True
    except OSError:
        return False


# ---- waking nearby iPhones ---------------------------------------------------
def wake(say=print, seconds=10):
    """Make nearby iPhones start AirDrop discovery (they only answer after a BLE beacon)."""
    if IS_MAC:
        say("waking AirDrop (opening Finder's AirDrop window so macOS sends the BLE beacon)…")
        subprocess.run(["open", "/System/Library/CoreServices/Finder.app/Contents/Applications/AirDrop.app"])
        time.sleep(2)
        return True
    if shutil.which("btmgmt"):
        ad = bytes([len(AIRDROP_BEACON) + 1, 0xFF]) + AIRDROP_BEACON
        r = subprocess.run(["btmgmt", "add-adv", "-d", ad.hex(), "-t", str(seconds), "1"],
                           capture_output=True, text=True)
        if r.returncode == 0:
            say(f"waking AirDrop (BLE beacon for {seconds}s via BlueZ)…")
            time.sleep(1)
            return True
        say(f"couldn't send the BLE wake beacon: {(r.stderr or r.stdout).strip()} "
            "(btmgmt needs root, or CAP_NET_ADMIN)")
        return False
    say("no BLE wake beacon: install BlueZ (btmgmt). iPhones may not answer until something else wakes them.")
    return False


# ---- images ------------------------------------------------------------------
def to_jpeg(src, max_px):
    """JPEG bytes for an image file or bytes (incl. iOS's JPEG 2000 thumbnails), or None."""
    tmpdir = tempfile.mkdtemp()
    try:
        if isinstance(src, (bytes, bytearray)):
            path = os.path.join(tmpdir, "in")
            with open(path, "wb") as f:
                f.write(src)
        else:
            path = src
        if IS_MAC:
            out = os.path.join(tmpdir, "out.jpg")
            r = subprocess.run(["sips", "-Z", str(max_px), "-s", "format", "jpeg", path, "--out", out],
                               capture_output=True)
            if r.returncode == 0 and os.path.exists(out) and os.path.getsize(out):
                with open(out, "rb") as f:
                    return f.read()
            return None
        try:
            from PIL import Image
        except ImportError:
            return None
        import io
        try:
            with Image.open(path) as im:
                im.thumbnail((max_px, max_px))
                buf = io.BytesIO()
                im.convert("RGB").save(buf, "JPEG", quality=85)
                return buf.getvalue()
        except Exception:
            return None
    finally:
        shutil.rmtree(tmpdir, ignore_errors=True)


# ---- signed sender records ---------------------------------------------------
def unwrap_cms(blob):
    """Content of a CMS/PKCS#7 signed blob (SenderRecordData), signature not checked."""
    with tempfile.NamedTemporaryFile(suffix=".p7", delete=False) as f:
        f.write(blob)
        src = f.name
    try:
        if IS_MAC:
            r = subprocess.run(["security", "cms", "-D", "-i", src], capture_output=True)
        else:
            r = subprocess.run(["openssl", "cms", "-verify", "-noverify", "-inform", "DER", "-in", src],
                               capture_output=True)
        return r.stdout if r.returncode == 0 and r.stdout else None
    finally:
        os.unlink(src)
