# airdrop-re

An independent, open-source implementation of the **AirDrop** protocol, written from scratch in Python.

Receive files from an iPhone, and send files to one, from your Mac's terminal, or from Linux with an open AWDL implementation ([docs/LINUX.md](docs/LINUX.md)). It uses our own code for discovery, TLS and the transfer format, and doesn't go through Apple's AirDrop service. Everything we learned along the way is documented in [`docs/PROTOCOL.md`](docs/PROTOCOL.md).

```
$ airdrop receive
Receiving as 'my-mac (AirDrop-RE)'. Files go to ~/Downloads/AirDrop-RE  (Ctrl-C to stop)
iPhone wants to send: IMG_0001.PNG
accepted
saved ~/Downloads/AirDrop-RE/IMG_0001.PNG (2,355,389 bytes)

$ airdrop send --to iPhone notes.txt
  • iPhone
Asking iPhone to accept notes.txt. Tap Accept on the iPhone.
Sent 1,204 bytes in 1.1s.

$ airdrop send --to iPhone https://example.com
Link delivered.
```

### AirDrop for any device: `airdrop bridge`

```
$ airdrop bridge
AirDrop bridge running. iPhones see it as 'AirDrop Bridge'.
Open on any device on this Wi-Fi:  http://192.168.1.20:8080/#k=…
```

Open that link on an Android phone, a Windows PC or anything with a browser, or scan the QR code it prints:
- **Send:** pick a nearby iPhone, iPad or Mac, choose files, a folder or a link, and tap Send. The usual AirDrop prompt appears on the Apple device.
- **Receive:** on the iPhone, share something and pick **AirDrop Bridge**. The request shows up on the web page with **Accept** and **Decline**, and accepted files can be downloaded from the page, one by one or all together as a zip.

The Mac does the AirDrop part with this project's own code; the browser only talks to the Mac. The link includes a random key, but anyone on your network who has it can use the bridge, so stop it with Ctrl-C when you're done.

> **Status:** early research project. Tested with an M1 Mac on macOS 13.5, a Mac mini on macOS 26 and an iPhone 11 Pro Max on iOS 18.4, in AirDrop's *Everyone for 10 Minutes* mode. *Contacts Only* mode needs Apple-signed identity certificates and isn't supported.

## Setup

Requirements: a Mac with Wi-Fi turned on and Python 3.9 or newer. For Linux, see [docs/LINUX.md](docs/LINUX.md).

The quickest way is [pipx](https://pipx.pypa.io):

```
pipx install "git+https://github.com/faarisaahmed/airdrop-re.git"
airdrop doctor
```

Or from a clone:

```
git clone https://github.com/faarisaahmed/airdrop-re.git
cd airdrop-re
./setup.sh
```

`setup.sh` creates a virtualenv and links an `airdrop` command into `~/.local/bin`. Run `airdrop doctor` to check that everything is in place.

## Usage

On the iPhone, open **Control Center → AirDrop → Everyone for 10 Minutes**. AirDrop on the Mac also needs to be on (Contacts Only or Everyone), because macOS only keeps the AirDrop Wi-Fi link up when it is.

| Command | What it does |
|---|---|
| `airdrop receive` | Shows up as a separate device in nearby share sheets and saves incoming files to `~/Downloads/AirDrop-RE` |
| `airdrop list` | Lists nearby devices that can receive |
| `airdrop bridge` | Serves a web page that lets any device on your network send to and receive from nearby Apple devices |
| `airdrop send --to <name> <files, folders or links…>` | Sends files, folders, or web links, to the first nearby device whose name contains `<name>` |
| `airdrop sniff` | Decodes nearby Apple Bluetooth LE (Continuity) advertisements live |
| `airdrop doctor` | Checks the interface, mDNS, Bluetooth and tools, and says what to fix |

Received links are printed and appended to `links.txt` in the output folder. Nothing is opened automatically.

### Research commands

These are for studying the protocol on **devices you own**.

| Command | What it does |
|---|---|
| `airdrop receive -v --reply-extra '{"Key": true}'` | Prints every message in plaintext and adds extra keys to our replies |
| `airdrop send … --transfer-type T --ask-extra JSON` | Sends a modified `/Ask` |
| `airdrop probe --to <name>` | Sends `/Ask` with a series of `TransferType` guesses and times each answer. Nothing is uploaded |
| `airdrop services [--watch]` | Lists every Bonjour service type advertised over AWDL |
| `airdrop capture` | Guided recording of BLE advertisements and AWDL services. Press Enter to mark each step of an experiment |

Raw sessions, probe results and captures are kept in `~/.airdrop-re/`.

Useful flags:
- `-v` / `--verbose` prints every protocol message in plaintext.
- `receive --name "Kitchen Mac"` sets the name senders see.
- `receive --out DIR` changes where files are saved.
- `send --no-wake` skips opening Finder's AirDrop window.

## How it works

AirDrop is a stack of four layers:

1. **Bluetooth LE beacons.** A sender broadcasts a short Apple "Continuity" advertisement that wakes nearby receivers.
2. **AWDL (Apple Wireless Direct Link).** A peer-to-peer Wi-Fi link that hops channels so devices can talk directly while staying on their normal Wi-Fi. macOS exposes it as `awdl0`.
3. **Bonjour (mDNS/DNS-SD) over AWDL.** Receivers advertise `_airdrop._tcp`.
4. **HTTPS (TLS 1.3).** The sender calls `POST /Discover`, then `/Ask` (the receiver shows Accept/Decline), then `/Upload` with the files.

On a Mac, macOS runs layers 1 and 2 for us; on Linux, OWL or owly provides layer 2 and BlueZ layer 1. This project implements layers 3 and 4 from scratch:
- `airdrop_re/bonjour.py` is a ctypes binding to `dns_sd` that registers services and a private hostname on `awdl0`.
- `airdrop_re/receiver.py` is our own TLS server.
- `airdrop_re/sender.py` is our own client.
- `airdrop_re/mdns_zeroconf.py` is the same mDNS API on top of python-zeroconf, for Linux.
- `airdrop_re/cpio.py` extracts uploads as they stream in, refusing paths that escape the output folder.
- `airdrop_re/dvzip.py` encodes and decodes the `application/x-dvzip` transfer format current iOS uses, which isn't documented in the earlier research we found.

## Roadmap

- [x] Bluetooth LE Continuity sniffer
- [x] Receive from iPhone (iOS 18)
- [x] Send to iPhone (iOS 18)
- [x] Decode the `x-dvzip` upload format
- [x] Send and receive links
- [ ] NameDrop: find what triggers it (needs a raw BLE capture)
- [ ] macOS 26's "application service pairing" layer for AirDrop (see [PROTOCOL.md §7](docs/PROTOCOL.md))
- [ ] Decode the TXT `flags` capability bitfield
- [x] Web bridge: AirDrop from any browser on the network
- [ ] Throughput: measure a large iPhone → bridge transfer (see [PROTOCOL.md §9](docs/PROTOCOL.md))
- [x] Linux code path: zeroconf mDNS, BlueZ wake beacon, pure-Python extraction ([docs/LINUX.md](docs/LINUX.md))
- [ ] Linux: first iPhone transfer on real hardware (needs a USB Wi-Fi adapter AWDL can drive)
- [ ] Windows

## Prior work

Earlier academic work on AirDrop and AWDL by the [Open Wireless Link](https://owlink.org) project (TU Darmstadt SEEMOO lab), including OpenDrop and OWL, mapped much of this protocol in 2019. iOS has changed since then: TLS 1.3, a new upload format, and different certificate handling. This project documents the current behavior.

On Linux, [owly](https://github.com/t4t5/owly) and [airdrop-mt7921](https://github.com/jedbillyb/airdrop-mt7921) (2026) have AirDrop working with recent iPhones on top of open AWDL implementations. airdrop-re can run on the same link layers.

## Legal

This is independent interoperability research and is not affiliated with or endorsed by Apple Inc. "AirDrop", "iPhone" and "Mac" are trademarks of Apple Inc. Only use it with devices you own or have permission to use.

## License

MIT
