# Running airdrop-re on Linux

> **Status:** the Linux code path is written and tested piece by piece, but hasn't completed a transfer with an iPhone on real Linux hardware yet. Reports are welcome.
> - Our zeroconf mDNS backend interoperates with Apple's mDNSResponder.
> - Upload extraction is pure Python.
> - The full send/receive path ran over link-local IPv6 using the Linux backends.

On a Mac, macOS provides the AWDL Wi-Fi link (`awdl0`), mDNS and the Bluetooth wake beacon, and airdrop-re does the rest. On Linux, these pieces replace them:

| Layer | macOS | Linux |
|---|---|---|
| AWDL link (`awdl0`) | built in | an open implementation: [OWL](https://github.com/seemoo-lab/owl) or [owly](https://github.com/t4t5/owly) |
| mDNS / DNS-SD on `awdl0` | mDNSResponder (`dns_sd`) | [python-zeroconf](https://github.com/python-zeroconf/python-zeroconf), our `mdns_zeroconf.py` |
| BLE wake beacon | Finder's AirDrop window | BlueZ `btmgmt add-adv` |
| Thumbnails | `sips` | Pillow (optional) |
| Unwrapping sender records | `security cms` | `openssl cms` |

Everything above the link layer is the same code on both systems: TLS, `/Discover` `/Ask` `/Upload`, x-dvzip, cpio, links and the web bridge.

## 1. Hardware

AWDL needs a Wi-Fi adapter that does **monitor mode with frame injection**. Most built-in laptop cards and the Raspberry Pi's built-in Wi-Fi don't, so plan on a USB adapter. Chipsets other projects report working:

- **MediaTek MT7612U** (`mt76x2u` driver, mainline kernel): owly lists it as working in exclusive mode. Adapters such as the Alfa AWUS036ACM use this chip.
- **Atheros AR9271** (USB) and **AR9280**: the chips OWL was developed on.
- **MediaTek MT7921 / MT7922 / MT7925**, **Intel AX200-series**: owly lists these with different levels of support. See its hardware table.

Check the adapter's chipset before buying, not just the brand: the same product name sometimes ships with different chips.

Any Linux machine with that adapter works. A Raspberry Pi 4 or 5 is a good always-on choice. Its built-in Bluetooth can send the wake beacon.

## 2. Start an AWDL link

Follow your chosen project's instructions. With OWL:

```
sudo owl -i wlan1        # wlan1 = the USB adapter; creates the awdl0 interface
```

If you use owly, run only its AWDL link and not its own AirDrop service, because both want port 8771.

## 3. Install and check

```
git clone https://github.com/faarisaahmed/airdrop-re.git
cd airdrop-re
./setup.sh               # on Linux this also installs zeroconf and Pillow
airdrop doctor
```

`airdrop doctor` checks the interface, mDNS, Bluetooth and tools, and says what to fix. Set `AIRDROP_IFACE` if your AWDL interface isn't called `awdl0`.

## 4. Use it

```
airdrop receive                  # shows up in iPhone share sheets
sudo -E airdrop send --to iPhone photo.jpg
airdrop bridge                   # the web page, for any device on your network
```

Sending needs the BLE wake beacon, and `btmgmt` needs root or `CAP_NET_ADMIN`. Without the beacon, iPhones don't start advertising.

If a firewall is running, allow TCP 8771 on `awdl0` (receiving) and the bridge's web port (8080) on your LAN.

## Known limits

- AWDL implementations on Linux are experimental. Other projects report slow transfers. owly mentions a 2.4 MB photo taking 10–17 s on channel 6, and [airdrop-mt7921](https://github.com/jedbillyb/airdrop-mt7921) reports 40–67 kB/s. Throughput depends on the link layer, not on this code.
- Only *Everyone for 10 Minutes* mode works, as on macOS.
