"""`airdrop doctor`: check that this machine can do AirDrop, and say how to fix what's missing."""
import importlib.util
import os
import shutil
import socket
import subprocess
import sys

from . import __version__, system

OK, WARN, BAD = "\033[32m✓\033[0m", "\033[33m!\033[0m", "\033[31m✗\033[0m"


def line(mark, what, detail=""):
    print(f"  {mark} {what}" + (f"\033[90m  {detail}\033[0m" if detail else ""), flush=True)


def has_module(name):
    return importlib.util.find_spec(name) is not None


def port_free(port):
    s = socket.socket(socket.AF_INET6, socket.SOCK_STREAM)
    try:
        s.bind(("::", port))
        return True
    except OSError:
        return False
    finally:
        s.close()


def run(args):
    problems = 0
    os_name = "macOS" if system.IS_MAC else "Linux" if system.IS_LINUX else sys.platform
    print(f"airdrop-re {__version__} on {os_name}, Python {sys.version.split()[0]}\n")

    print("Link layer (AWDL)")
    if system.has_iface():
        addr = system.iface_address()
        line(OK if addr else WARN, f"{system.IFACE} is up", addr or "no IPv6 link-local address yet")
    else:
        problems += 1
        if system.IS_MAC:
            line(BAD, "no awdl0 interface", "turn Wi-Fi on")
        else:
            line(BAD, f"no {system.IFACE} interface",
                 "start an AWDL implementation (OWL or owly) with a supported Wi-Fi adapter; see docs/LINUX.md")
            for daemon in ("owl", "owlyd", "owly"):
                if shutil.which(daemon):
                    line(WARN, f"found `{daemon}` installed but the interface isn't up")
    if system.IFACE != "awdl0":
        line(WARN, f"using AIRDROP_IFACE={system.IFACE}")

    print("\nDiscovery (mDNS)")
    if system.IS_MAC and not os.environ.get("AIRDROP_ZEROCONF"):
        line(OK, "Apple dns_sd (mDNSResponder)")
    elif has_module("zeroconf"):
        line(OK, "python-zeroconf installed")
    else:
        problems += 1
        line(BAD, "python-zeroconf missing", "pip install 'airdrop-re[linux]'")
    if system.has_iface() and (system.IS_MAC or has_module("zeroconf")):
        try:
            mdns = system.mdns()
            found = mdns.browse(seconds=3, interface=system.IFACE)
            line(OK if found else WARN, f"{len(found)} AirDrop receiver(s) visible right now",
                 "" if found else "normal if no iPhone nearby is unlocked with AirDrop on Everyone")
        except Exception as e:
            problems += 1
            line(BAD, "browsing failed", repr(e))
    for port in (8771,):
        line(OK if port_free(port) else WARN, f"port {port} " + ("free" if port_free(port) else "in use"),
             "" if port_free(port) else "another `airdrop receive` or `airdrop bridge` is probably running")

    print("\nBluetooth")
    if system.IS_MAC:
        line(OK, "wake beacon: macOS sends it when Finder's AirDrop window is open")
    elif shutil.which("btmgmt"):
        root = os.geteuid() == 0
        line(OK if root else WARN, "BlueZ btmgmt found" + ("" if root else ", but not root"),
             "" if root else "the wake beacon needs root or CAP_NET_ADMIN")
    else:
        problems += 1
        line(BAD, "no btmgmt", "install BlueZ (apt install bluez); iPhones only answer after a BLE wake beacon")
    line(OK if has_module("bleak") else WARN, "bleak " + ("installed" if has_module("bleak") else "missing"),
         "" if has_module("bleak") else "only needed for `airdrop sniff` / `capture`: pip install 'airdrop-re[sniff]'")

    print("\nTools")
    if shutil.which("openssl"):
        v = subprocess.run(["openssl", "version"], capture_output=True, text=True).stdout.strip()
        line(OK, "openssl", v)
    else:
        problems += 1
        line(BAD, "openssl missing", "needed once, to make the TLS certificate")
    if not system.IS_MAC:
        line(OK if has_module("PIL") else WARN, "Pillow " + ("installed" if has_module("PIL") else "missing"),
             "" if has_module("PIL") else "optional: thumbnails in prompts and the bridge page")

    print()
    if problems:
        print(f"{problems} problem(s) to fix before AirDrop will work here.")
        sys.exit(1)
    print("Ready.")
