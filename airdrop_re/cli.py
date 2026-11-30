"""`airdrop` command line: receive, send, list, bridge, probe, services, capture, sniff."""
import argparse
import platform
import socket
import sys

from . import __version__


def preflight():
    if platform.system() != "Darwin":
        sys.exit("airdrop-re currently needs macOS (it uses the Mac's awdl0 interface). Linux support is planned.")
    try:
        socket.if_nametoindex("awdl0")
    except OSError:
        sys.exit("No awdl0 interface found. Is Wi-Fi turned on?")


def services(args):
    from . import bonjour
    seen = set()
    while True:
        for t in bonjour.browse_types(args.seconds):
            if t not in seen:
                seen.add(t)
                print(t, flush=True)
        if not args.watch:
            break
    if not seen:
        print("(nothing advertised on awdl0 right now)")


def main(argv=None):
    ap = argparse.ArgumentParser(prog="airdrop", description="Open-source AirDrop for your Mac's terminal.")
    ap.add_argument("--version", action="version", version=f"airdrop-re {__version__}")
    sub = ap.add_subparsers(dest="cmd", required=True)

    from . import bridge, capture, probe, receiver, sender, sniff
    p = sub.add_parser("receive", help="show up in nearby share sheets and save incoming files")
    receiver.add_args(p)
    p.set_defaults(func=receiver.run, needs_awdl=True)

    p = sub.add_parser("send", help="send files to a nearby iPhone, iPad or Mac")
    sender.add_args(p)
    p.set_defaults(func=sender.run, needs_awdl=True)

    p = sub.add_parser("list", help="list nearby devices that can receive")
    sender.add_args(p, listing=True)
    p.set_defaults(func=sender.run, needs_awdl=True)

    p = sub.add_parser("bridge", help="web page that lets any device on your network AirDrop through this Mac")
    bridge.add_args(p)
    p.set_defaults(func=bridge.run, needs_awdl=True)

    p = sub.add_parser("probe", help="research: find which /Ask TransferType cases your own device accepts")
    probe.add_args(p)
    p.set_defaults(func=probe.run, needs_awdl=True)

    p = sub.add_parser("services", help="research: list every Bonjour service type advertised over AWDL")
    p.add_argument("--seconds", type=float, default=8)
    p.add_argument("--watch", action="store_true", help="keep polling and print new types as they appear")
    p.set_defaults(func=services, needs_awdl=True)

    p = sub.add_parser("capture", help="research: guided BLE + AWDL recording (default: a NameDrop experiment)")
    capture.add_args(p)
    p.set_defaults(func=capture.run, needs_awdl=True)

    p = sub.add_parser("sniff", help="decode nearby Apple Bluetooth (Continuity) advertisements")
    sniff.add_args(p)
    p.set_defaults(func=sniff.run, needs_awdl=False)

    args = ap.parse_args(argv)
    if args.needs_awdl:
        preflight()
    try:
        args.func(args)
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
