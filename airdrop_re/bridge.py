"""`airdrop bridge`: AirDrop for any device with a web browser.

The Mac runs our AirDrop receiver and sender, and serves a small web page on
the local network. From that page an Android phone, a Windows PC or anything
else can:

  * send files or links to a nearby iPhone, iPad or Mac (a normal AirDrop
    prompt appears there), and
  * receive what an iPhone sends to the bridge, with Accept / Decline on the
    page instead of auto-accepting.

The page is protected by a random key in its URL, printed at startup. Anyone
on the network with that URL can use the bridge, so stop it when you're done.
"""
import argparse
import json
import mimetypes
import os
import secrets
import shutil
import socket
import subprocess
import tempfile
import threading
import time
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from . import sender
from .bridge_page import PAGE
from .receiver import DEFAULT_OUT, STATE, AirDropServer, Receiver, log

DECIDE_TIMEOUT = 90       # seconds an incoming request waits for Accept/Decline on the page
MAX_STAGE_BYTES = 8 << 30  # largest single file the page may upload


def jpeg_thumb(data):
    """iOS sends FileIcon as JPEG 2000, which most browsers can't show. Convert with sips."""
    if not data:
        return None
    if data[:3] == b"\xff\xd8\xff":
        return data
    d = tempfile.mkdtemp()
    try:
        src, dst = os.path.join(d, "in.jp2"), os.path.join(d, "out.jpg")
        open(src, "wb").write(data)
        r = subprocess.run(["sips", "-Z", "320", "-s", "format", "jpeg", src, "--out", dst],
                           capture_output=True)
        return open(dst, "rb").read() if r.returncode == 0 and os.path.exists(dst) else None
    finally:
        shutil.rmtree(d, ignore_errors=True)


def lan_addresses():
    out = []
    for ifname in ("en0", "en1", "en2"):
        r = subprocess.run(["ipconfig", "getifaddr", ifname], capture_output=True, text=True)
        ip = r.stdout.strip()
        if ip:
            out.append(ip)
    return out


class Bridge:
    def __init__(self, args):
        self.args = args
        self.lock = threading.Lock()
        self.changed = threading.Condition(self.lock)
        self.version = 0
        self.devices = {}      # id -> rx dict (from sender.collect)
        self.scanning = False
        self.last_scan = None
        self.jobs = []         # outgoing transfers, newest last
        self.incoming = {}     # id -> pending/decided request
        self.received = []     # files and links that arrived
        self.files = {}        # id -> path, for downloads
        self.thumbs = {}       # id -> jpeg bytes
        self.stage_dir = tempfile.mkdtemp(prefix="airdrop-bridge-")
        self.staged = {}       # id -> path
        self.scan_lock = threading.Lock()

    # ---- state ---------------------------------------------------------
    def bump(self):
        """Call with self.lock held after changing state; wakes long-polling pages."""
        self.version += 1
        self.changed.notify_all()

    def snapshot(self):
        with self.lock:
            return {
                "version": self.version,
                "name": self.args.name,
                "scanning": self.scanning,
                "lastScan": self.last_scan,
                "devices": [{"id": k, "name": rx["name"]} for k, rx in self.devices.items()],
                "jobs": self.jobs[-20:],
                "incoming": [{k: v for k, v in r.items() if k != "event"}
                             for r in self.incoming.values()][-20:],
                "received": self.received[-50:],
            }

    # ---- scanning ------------------------------------------------------
    def scan_args(self):
        return argparse.Namespace(include_self=False, browse_seconds=self.args.browse_seconds,
                                  client_cert="auto", verbose=self.args.verbose)

    def scan(self, wake=True):
        if not self.scan_lock.acquire(blocking=False):
            return
        try:
            with self.lock:
                self.scanning = True
                self.bump()
            if wake and not self.args.no_wake:
                sender.wake()
            found = sender.collect(self.scan_args())
            with self.lock:
                self.devices = {secrets.token_hex(4): rx for rx in found}
                self.last_scan = time.time()
        except Exception as e:
            log(f"scan failed: {e!r}", "r")
        finally:
            with self.lock:
                self.scanning = False
                self.bump()
            self.scan_lock.release()

    # ---- outgoing ------------------------------------------------------
    def send(self, device_id, staged_ids, links):
        with self.lock:
            rx = self.devices.get(device_id)
            paths = [self.staged[s] for s in staged_ids if s in self.staged]
        if rx is None:
            raise ValueError("unknown device; scan again")
        if not paths and not links:
            raise ValueError("nothing to send")
        job = {"id": secrets.token_hex(4), "to": rx["name"], "status": "asking",
               "what": ", ".join(links or [os.path.basename(p) for p in paths]),
               "sent": 0, "total": sum(os.path.getsize(p) for p in paths), "t": time.time()}
        with self.lock:
            self.jobs.append(job)
            self.bump()
        threading.Thread(target=self._send, args=(job, rx, paths, links), daemon=True).start()
        return job["id"]

    def _send(self, job, rx, paths, links):
        def update(**kw):
            with self.lock:
                job.update(kw)
                self.bump()

        meta = [sender.file_meta(p) for p in paths]
        ns = argparse.Namespace(name=self.args.name, bundle_id=None, transfer_type=None, ask_extra=None)
        ask = sender.build_ask(ns, meta, sender.thumbnail(paths[0]) if paths else None)
        if links:
            ask["Items"] = list(links)
            ask["TransferType"] = {"links": {}}

        last = [0.0]

        def progress(stage, sent):
            now = time.time()
            if now - last[0] > 0.25 or sent == job["total"]:
                last[0] = now
                update(status=stage, sent=sent)

        for attempt in (1, 2):
            try:
                total, secs = sender.ask_and_send(rx, ask, paths, on_progress=progress)
                update(status="done", sent=job["total"],
                       detail=f"{total * 8 / max(secs, 1e-6) / 1e6:.0f} Mbit/s" if paths else "")
                log(f"bridge: sent {job['what']} to {rx['name']}", "g")
                break
            except sender.Declined:
                update(status="declined")
                break
            except (OSError, ConnectionError) as e:
                # AWDL addresses rotate; find the device again by name and retry once.
                if attempt == 2 or job["status"] != "asking":
                    update(status="failed", detail=str(e) or type(e).__name__)
                    break
                update(detail="reconnecting…")
                fresh = [r for r in sender.collect(self.scan_args()) if r["name"] == rx["name"]]
                if not fresh:
                    update(status="failed", detail=f"{rx['name']} is no longer visible")
                    break
                rx = fresh[0]
            except Exception as e:
                update(status="failed", detail=str(e) or type(e).__name__)
                break
        for p in paths:
            with self.lock:
                for k, v in list(self.staged.items()):
                    if v == p:
                        del self.staged[k]
            shutil.rmtree(os.path.dirname(p), ignore_errors=True)

    # ---- incoming (called from the AirDrop receiver threads) -----------
    def decide(self, info):
        rid = secrets.token_hex(4)
        thumb = jpeg_thumb(info.get("icon"))
        req = {"id": rid, "sender": info["sender"], "files": info["files"], "links": info["links"],
               "status": "pending", "t": time.time(), "expires": time.time() + DECIDE_TIMEOUT,
               "thumb": bool(thumb), "event": threading.Event()}
        with self.lock:
            if thumb:
                self.thumbs[rid] = thumb
            self.incoming[rid] = req
            self.bump()
        log(f"bridge: waiting for Accept/Decline on the web page ({DECIDE_TIMEOUT}s)", "y")
        if not req["event"].wait(DECIDE_TIMEOUT):
            with self.lock:
                req["status"] = "expired"
                self.bump()
        return req["status"] == "accepted"

    def answer(self, rid, accept):
        with self.lock:
            req = self.incoming.get(rid)
            if not req or req["status"] != "pending":
                return False
            req["status"] = "accepted" if accept else "declined"
            req["event"].set()
            self.bump()
        return True

    def on_file(self, path, sender_info):
        fid = secrets.token_hex(6)
        with self.lock:
            self.files[fid] = path
            self.received.append({"id": fid, "kind": "file", "name": os.path.basename(path),
                                  "size": os.path.getsize(path), "t": time.time(),
                                  "from": (sender_info or {}).get("sender")})
            self.bump()

    def on_link(self, link, sender_info):
        with self.lock:
            self.received.append({"id": secrets.token_hex(6), "kind": "link", "url": link,
                                  "t": time.time(), "from": (sender_info or {}).get("sender")})
            self.bump()

    def stage(self, name, rfile, length):
        name = os.path.basename(name.replace("\\", "/")).strip() or "file"
        sid = secrets.token_hex(6)
        d = os.path.join(self.stage_dir, sid)
        os.makedirs(d)
        path = os.path.join(d, name)
        remaining = length
        with open(path, "wb") as f:
            while remaining:
                chunk = rfile.read(min(remaining, 1 << 20))
                if not chunk:
                    raise ConnectionError("upload interrupted")
                f.write(chunk)
                remaining -= len(chunk)
        with self.lock:
            self.staged[sid] = path
        return sid


class BridgeAirDropServer(AirDropServer):
    """Our AirDrop receiver, with decisions and results routed to the bridge."""
    bridge = None

    def decide(self, info):
        return self.bridge.decide(info)

    def on_file(self, path, sender_info):
        self.bridge.on_file(path, sender_info)

    def on_link(self, link, sender_info):
        self.bridge.on_link(link, sender_info)


class WebHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version = "airdrop-bridge"
    sys_version = ""

    def log_message(self, fmt, *args):
        pass

    @property
    def bridge(self):
        return self.server.bridge

    def send(self, code, body=b"", ctype="application/json", headers=None):
        if isinstance(body, (dict, list)):
            body = json.dumps(body).encode()
        elif isinstance(body, str):
            body = body.encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        for k, v in (headers or {}).items():
            self.send_header(k, v)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def authorized(self, query):
        key = self.headers.get("X-Key") or (query.get("k") or [""])[0]
        return secrets.compare_digest(key, self.server.key)

    def json_body(self):
        n = int(self.headers.get("Content-Length") or 0)
        if n > 1 << 20:
            raise ValueError("body too large")
        return json.loads(self.rfile.read(n) or b"{}")

    def do_GET(self):
        url = urllib.parse.urlsplit(self.path)
        q = urllib.parse.parse_qs(url.query)
        if url.path == "/":
            # The key is checked by the API; the page itself is static.
            self.send(200, PAGE, "text/html; charset=utf-8",
                      {"Content-Security-Policy": "default-src 'self'; img-src 'self' blob:; "
                       "style-src 'unsafe-inline'; script-src 'unsafe-inline'"})
            return
        if not self.authorized(q):
            self.send(403, {"error": "bad or missing key"})
            return
        if url.path == "/api/state":
            since = int((q.get("since") or ["-1"])[0])
            with self.bridge.lock:
                if self.bridge.version == since:
                    self.bridge.changed.wait(25)  # long-poll
            self.send(200, self.bridge.snapshot())
        elif url.path.startswith("/files/"):
            fid = url.path.split("/")[2]
            path = self.bridge.files.get(fid)
            if not path or not os.path.isfile(path):
                self.send(404, {"error": "not found"})
                return
            name = os.path.basename(path)
            ctype = mimetypes.guess_type(name)[0] or "application/octet-stream"
            size = os.path.getsize(path)
            self.send_response(200)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(size))
            self.send_header("Content-Disposition",
                             "attachment; filename*=UTF-8''" + urllib.parse.quote(name))
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            with open(path, "rb") as f:
                shutil.copyfileobj(f, self.wfile, 1 << 20)
        elif url.path.startswith("/thumb/"):
            data = self.bridge.thumbs.get(url.path.split("/")[2])
            self.send(200, data, "image/jpeg") if data else self.send(404, {"error": "not found"})
        else:
            self.send(404, {"error": "not found"})

    def do_POST(self):
        url = urllib.parse.urlsplit(self.path)
        q = urllib.parse.parse_qs(url.query)
        if not self.authorized(q):
            self.send(403, {"error": "bad or missing key"})
            return
        try:
            if url.path == "/api/scan":
                threading.Thread(target=self.bridge.scan, daemon=True).start()
                self.send(200, {"ok": True})
            elif url.path == "/api/stage":
                n = int(self.headers.get("Content-Length") or 0)
                if n <= 0 or n > MAX_STAGE_BYTES:
                    self.send(413, {"error": "file is empty or too large"})
                    return
                name = urllib.parse.unquote(self.headers.get("X-Filename") or "file")
                self.send(200, {"id": self.bridge.stage(name, self.rfile, n)})
            elif url.path == "/api/send":
                body = self.json_body()
                links = [str(u).strip() for u in body.get("links") or [] if sender.is_link(str(u).strip())]
                jid = self.bridge.send(str(body.get("to")), [str(s) for s in body.get("files") or []], links)
                self.send(200, {"id": jid})
            elif url.path == "/api/answer":
                body = self.json_body()
                ok = self.bridge.answer(str(body.get("id")), bool(body.get("accept")))
                self.send(200 if ok else 409, {"ok": ok})
            else:
                self.send(404, {"error": "not found"})
        except ValueError as e:
            self.send(400, {"error": str(e)})


class WebServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True


def add_args(ap):
    ap.add_argument("--name", default="AirDrop Bridge", help="name iPhones see in their share sheet")
    ap.add_argument("--web-port", type=int, default=8080, help="port of the web page on your network")
    ap.add_argument("--bind", default="0.0.0.0", help="address the web page listens on")
    ap.add_argument("--out", default=os.path.join(DEFAULT_OUT, "Bridge"), help="where received files are saved")
    ap.add_argument("--key", help="access key in the URL (default: random each run)")
    ap.add_argument("--browse-seconds", type=float, default=5)
    ap.add_argument("--no-wake", action="store_true", help="don't open Finder's AirDrop window when scanning")
    ap.add_argument("-v", "--verbose", action="store_true")


def run(args):
    bridge = Bridge(args)
    rx_args = argparse.Namespace(out=args.out, cert="rsa", port=8771, name=args.name, model="MacBookPro17,1",
                                 reject=False, verbose=args.verbose, reply_extra=None, no_bonjour=False,
                                 flags="1019")
    BridgeAirDropServer.bridge = bridge
    receiver = Receiver(rx_args, server_cls=BridgeAirDropServer).start()

    web = WebServer((args.bind, args.web_port), WebHandler)
    web.bridge = bridge
    web.key = args.key or secrets.token_urlsafe(6)

    log(f"AirDrop bridge running. iPhones see it as '{args.name}'. Received files go to {args.out}", "b")
    addrs = lan_addresses() if args.bind == "0.0.0.0" else [args.bind]
    for ip in addrs or ["<this Mac's IP>"]:
        log(f"Open on any device on this Wi-Fi:  http://{ip}:{args.web_port}/#k={web.key}", "g")
    host = socket.gethostname()
    log(f"                              or:  http://{host if host.endswith('.local') else host + '.local'}:"
        f"{args.web_port}/#k={web.key}", "dim")
    log("Anyone with that link can send and receive through this Mac. Ctrl-C to stop.", "dim")

    threading.Thread(target=bridge.scan, daemon=True).start()
    try:
        web.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        web.server_close()
        receiver.close()
        shutil.rmtree(bridge.stage_dir, ignore_errors=True)
