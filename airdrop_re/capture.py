"""`airdrop capture`: guided recording for reverse-engineering a feature.

Logs every Apple BLE advertisement (with RSSI) and every Bonjour service type
seen on awdl0, while you press Enter to mark each step of the experiment.
Everything goes to ~/.airdrop-re/captures/<timestamp>/ and stays local.
"""
import asyncio
import datetime
import json
import os
import sys
import threading
import time

from .continuity import APPLE_COMPANY_ID
from .receiver import STATE

NAMEDROP_STEPS = [
    "Unlock BOTH iPhones and hold them about 1 m apart, near the Mac. Press Enter to start a 20 s baseline.",
    "BASELINE",
    "Now bring the tops of the two iPhones together. Press Enter the moment you start moving them.",
    "Press Enter as soon as the NameDrop screen (glow + contact poster) appears.",
    "On YOUR iPhone tap 'Receive Only' (or 'Share'). Press Enter when the exchange finishes.",
    "Move the phones apart. Press Enter.",
    "Finally try it once more, end to end, without stopping. Press Enter to finish.",
]


def add_args(ap):
    ap.add_argument("--name", default="namedrop", help="label for this capture")
    ap.add_argument("--baseline", type=float, default=20)


def run(args):
    from bleak import BleakScanner
    from . import system

    out = os.path.join(STATE, "captures", datetime.datetime.now().strftime("%Y%m%d-%H%M%S") + "-" + args.name)
    os.makedirs(out, exist_ok=True)
    ble = open(os.path.join(out, "ble.jsonl"), "a")
    events = open(os.path.join(out, "events.jsonl"), "a")
    lock = threading.Lock()
    t0 = time.time()
    counts = {"ble": 0}

    def event(kind, **kw):
        with lock:
            events.write(json.dumps({"t": time.time(), "kind": kind, **kw}) + "\n")
            events.flush()

    def on_adv(device, adv):
        data = adv.manufacturer_data.get(APPLE_COMPANY_ID)
        if data is None:
            return
        counts["ble"] += 1
        with lock:
            ble.write(json.dumps({"t": time.time(), "id": device.address, "rssi": adv.rssi,
                                  "data": data.hex(), "uuids": adv.service_uuids,
                                  "svc": {k: v.hex() for k, v in adv.service_data.items()}}) + "\n")

    stop = threading.Event()

    def services():
        seen = set()
        while not stop.is_set():
            try:
                types = system.mdns().browse_types(3, interface=system.IFACE)
            except Exception as e:
                event("services_error", error=repr(e))
                time.sleep(2)
                continue
            for t in types:
                if t not in seen:
                    seen.add(t)
                    event("service_type", type=t)
                    print(f"\n    [{time.time() - t0:6.1f}s] AWDL service: {t}", flush=True)
            event("service_snapshot", types=types)
    threading.Thread(target=services, daemon=True).start()

    async def main():
        async with BleakScanner(detection_callback=on_adv):
            loop = asyncio.get_running_loop()
            for i, step in enumerate(NAMEDROP_STEPS):
                if step == "BASELINE":
                    event("mark", step=i, text="baseline start")
                    print(f"  recording baseline for {args.baseline:.0f} s… keep the phones apart.", flush=True)
                    await asyncio.sleep(args.baseline)
                    event("mark", step=i, text="baseline end")
                    continue
                print(f"\n[{i}] {step}", flush=True)
                await loop.run_in_executor(None, sys.stdin.readline)
                event("mark", step=i, text=step)
                print(f"    marked at {time.time() - t0:.1f}s ({counts['ble']} BLE adverts so far)", flush=True)

    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        event("mark", text="interrupted")
    finally:
        stop.set()
        ble.close()
        events.close()
    print(f"\nDone. {counts['ble']} Apple BLE adverts recorded in {out}")
