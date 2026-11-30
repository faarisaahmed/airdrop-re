"""`airdrop probe`: black-box enumeration of /Ask variants against your own device.

iOS sends `TransferType` as a Swift-Codable enum, e.g. `{"files": {}}`. Sending
a case name the receiver doesn't know should fail fast, while a known case
should reach the Accept/Decline prompt and block. Timing alone separates the
two, so we can discover which transfer kinds a device supports (contact
exchange / NameDrop, links, ...) without any Apple binaries.

Nothing is uploaded: every probe stops after /Ask. Decline any prompt that
appears on the device.

Caveat from testing against iOS 18.4: iOS does NOT reject unknown cases, and
after one declined prompt it silently stalls every further /Ask for a while.
So against an iPhone only the first probe of a run means anything; run one
case at a time with --cases.
"""
import datetime
import json
import os
import plistlib
import socket
import ssl
import time

from .receiver import STATE
from .sender import AWDLConnection, build_ask, collect, pick, post, say, wake

DEFAULT_CASES = [
    # controls
    "files", "zzzNotARealCase",
    # contact / NameDrop guesses
    "contact", "contacts", "contactCard", "contactExchange", "contactsExchange",
    "exchange", "nameDrop", "namedrop", "nameDropExchange", "card", "vcard",
    "person", "me", "myCard", "profile", "identity", "share", "shareBack",
    "receiveOnly", "contactInfo", "contactShare", "shareContact",
    # other kinds an AirDrop-like enum might carry
    "link", "links", "url", "urls", "text", "photos", "photo", "media",
    "pass", "passes", "wallet", "appClip", "sharePlay", "continuation",
    "document", "documents", "unknown",
]

VCARD = b"BEGIN:VCARD\r\nVERSION:3.0\r\nN:Test;AirDrop-RE;;;\r\nFN:AirDrop-RE Test\r\nEND:VCARD\r\n"


def add_args(ap):
    ap.add_argument("--to", required=True, help="part of the receiver's name (must be YOUR device)")
    ap.add_argument("--cases", help="comma-separated TransferType cases (default: built-in guess list)")
    ap.add_argument("--wait", type=float, default=5.0,
                    help="seconds to wait for an /Ask answer; still waiting means a prompt is probably up")
    ap.add_argument("--gap", type=float, default=2.0, help="pause between probes")
    ap.add_argument("--file-type", default="public.vcard", help="UTI of the dummy file in /Ask")
    ap.add_argument("--file-name", default="AirDrop-RE Test.vcf")
    ap.add_argument("--no-type", action="store_true", help="also probe once with TransferType omitted")
    ap.add_argument("--bundle-id", default="com.apple.MobileAddressBook")
    ap.add_argument("--ask-extra", help="JSON object (or file) of extra /Ask keys")
    ap.add_argument("--name", default=socket.gethostname().split(".")[0] + " (AirDrop-RE)")
    ap.add_argument("--browse-seconds", type=float, default=6)
    ap.add_argument("--client-cert", choices=["auto", "none", "ec", "rsa"], default="none")
    ap.add_argument("--no-wake", action="store_true")
    ap.add_argument("--include-self", action="store_true")
    ap.add_argument("-v", "--verbose", action="store_true")


def one(rx, ask, wait):
    t0 = time.time()
    conn = AWDLConnection(rx["addr"], rx["port"], rx["ctx"], timeout=wait)
    try:
        status, data = post(conn, "/Ask", plistlib.dumps(ask, fmt=plistlib.FMT_BINARY), timeout=wait)
        body = None
        if data:
            try:
                body = plistlib.loads(data)
            except Exception:
                body = data[:200].decode(errors="replace")
        return {"result": f"HTTP {status}", "status": status, "body": body, "secs": round(time.time() - t0, 2)}
    except (socket.timeout, TimeoutError):
        return {"result": "BLOCKED (prompt?)", "secs": round(time.time() - t0, 2)}
    except (ConnectionError, ssl.SSLError, OSError) as e:
        return {"result": f"error {type(e).__name__}", "detail": str(e), "secs": round(time.time() - t0, 2)}
    finally:
        conn.close()


def run(args):
    if not args.no_wake:
        wake()
    rx = pick(collect(args), args.to)
    say(f"probing {rx['name']!r}. Decline any prompt that pops up on it.", "y")

    cases = args.cases.split(",") if args.cases else DEFAULT_CASES
    meta = [{"FileName": args.file_name, "FileType": args.file_type, "FileSize": len(VCARD),
             "FileBomPath": "./" + args.file_name, "FileIsDirectory": False,
             "ConvertMediaFormats": False}]
    runs = ([None] if args.no_type else []) + cases
    results = []
    for case in runs:
        args.transfer_type = case
        ask = build_ask(args, meta)
        r = one(rx, ask, args.wait)
        if r["result"].startswith("error"):
            # AWDL addresses rotate; re-discover once and retry.
            say("  connection failed, re-discovering…", "dim")
            try:
                rx = pick(collect(args), args.to)
                r = one(rx, ask, args.wait)
            except SystemExit:
                pass
        r["case"] = case
        results.append(r)
        color = "g" if r["result"].startswith("BLOCKED") else ("r" if "error" in r["result"] else "c")
        say(f"  {str(case):22} {r['result']:20} {r['secs']:5.2f}s"
            + (f"  {r.get('body')!r}"[:160] if r.get("body") else ""), color)
        time.sleep(args.gap)

    out = os.path.join(STATE, "probes")
    os.makedirs(out, exist_ok=True)
    path = os.path.join(out, datetime.datetime.now().strftime("%Y%m%d-%H%M%S") + ".json")
    with open(path, "w") as f:
        json.dump(results, f, indent=1, default=repr)
    say(f"results saved to {path}", "dim")
