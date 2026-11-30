# AirDrop protocol notes

These are black-box observations from packet captures, from running our own receiver and sender, and from reading the system log of a Mac we own while it received AirDrops.

Test devices:
- an iPhone 11 Pro Max on iOS 18.4
- an M1 Mac on macOS 13.5
- a Mac mini on macOS 26.3.1, used as an observer: `log show --info --debug` for `sharingd` narrates each step of a receive

All tests used "Everyone" mode. Anything marked **?** is a hypothesis.

## 1. Bluetooth LE (Continuity)

Apple devices advertise manufacturer data under company ID `0x004C`. The data is a sequence of TLVs: 1-byte type, 1-byte length, value. `airdrop_re/continuity.py` decodes them.

| Type | Name | Notes |
|---|---|---|
| `0x05` | AirDrop | 8 zero bytes, a version byte, then truncated 2-byte SHA-256 hashes of Apple ID, phone, email and email2 |
| `0x07` | Proximity Pairing | AirPods/Beats. Newer models don't match the older published layout |
| `0x09` | AirPlay Target | **Contains the receiver's LAN IPv4 address and port (7000) in cleartext**: `flags, seed?, ip[4], port[2]` |
| `0x0C` | Handoff | byte 0 = clipboard?; bytes 1–2 = **little-endian counter** that increments with each activity update; byte 3 = auth tag?; rest is encrypted |
| `0x0F` | Nearby Action | Wi-Fi password sharing, setup flows, etc. |
| `0x10` | Nearby Info | low nibble of byte 0 = activity level (screen on, locked, driving, call…). It changes on lock and unlock |
| `0x12` | Find My | |
| `0x16` | device ID? | `00` + 7 bytes. Stable for minutes at a time. Always present on AirPlay receivers, and sometimes sent alone. **Not** a NameDrop trigger (see §8) |
| `0x1C` | unknown | |

### The wake beacon

iPhones only start advertising `_airdrop._tcp` after they see a sender's AirDrop advertisement. Its manufacturer data is:

```
4c 00                     Apple company ID
05 12                     Continuity type 0x05 (AirDrop), 18 bytes
00 00 00 00 00 00 00 00   zero
01                        version
xx xx  xx xx  xx xx  xx xx  truncated SHA-256 of Apple ID, phone, email, email2
00
```

On Linux, `airdrop send` broadcasts it with zeroed hashes through BlueZ. Whether iOS needs real hashes in *Everyone* mode is untested. **?**

## 2. AWDL addressing

- All AirDrop traffic is IPv6 link-local on `awdl0`.
- **The AWDL MAC and IPv6 address rotate.** We saw several different addresses from the same Mac within minutes.
- Receivers advertise under a **random UUID hostname** (`xxxxxxxx-xxxx-…-xxxxxxxxxxxx.local`) that exists only on AWDL, not the machine's normal `.local` name.
- The Bonjour instance name is 12 hex characters and also rotates.

## 3. Bonjour

- Service type `_airdrop._tcp`. Apple's receivers listen on TCP **8770**; any port works, since it's advertised in the SRV record.
- The TXT record contains `flags=<decimal>`. Observed values: `1019` (`0x3FB`) from a MacBook, `14335` (`0x37FF`) from an iPhone, `111611` (`0x1B3FB`) from a Mac mini on macOS 26. It's a capability bitfield; decoding it is still TODO.
- iPhones only start advertising and answering after they see a sender's BLE AirDrop beacon.
- macOS 26 also advertises two more services on AWDL. See §7.

### macOS specifics for third-party code

- Register with `kDNSServiceFlagsIncludeAWDL` (`0x00100000`) on the `awdl0` interface index. The `dns-sd` CLI can't do this.
- Publish your own AAAA record for a private hostname with `DNSServiceRegisterRecord`, and update it when the awdl0 address rotates.
- **`awdl0` is a restricted interface.** Sockets need `setsockopt(SOL_SOCKET, SO_RECV_ANYIF /* 0x1104 */, 1)`. Without it, the kernel answers every incoming SYN with RST.

## 4. TLS

- **TLS 1.3** (`TLS_AES_128_GCM_SHA256` or `TLS_AES_256_GCM_SHA384`), x25519, GREASE, `compress_certificate`. Because it's TLS 1.3, the certificates are encrypted and passive observers can no longer see sender identity the way they could with TLS 1.2.
- Between Apple devices it's **mutual TLS**: the client sends roughly 2.8 KB of certificate data.
- **Receiver certificate (us acting as the server):** iOS 18.4 rejected a self-signed **EC P-256** certificate and accepted a self-signed **RSA-2048** one. One test each.
- **Sender certificate (us acting as the client):** a self-signed RSA client certificate was rejected with `certificate_unknown`. Presenting **no client certificate** worked, against an iPhone and against Macs in Everyone mode.

## 5. HTTP exchange

All requests are `POST`, `User-Agent: AirDrop/1.0`. Request bodies use `Transfer-Encoding: chunked`. Plist bodies are binary plists.

### `/Discover`
- Sent on its own connection with `Connection: close`, often twice.
- Request: `{ SenderRecordData: <CMS blob> }`. The blob is about 3.8 KB of PKCS#7 signed data and unwraps with `security cms -D`. It contains `Version`, `altDsID`, `encDsID`, `ValidAsOf`, `SuggestValidDuration` (2,592,000 s = 30 days), `ValidatedEmailHashes`, `ValidatedPhoneHashes` (full SHA-256 hex).
- What a macOS 26 receiver does with it, per its log: it verifies the signed record, compares the hashes with its contacts and, for a stranger, logs "Hashes in validation record are not recognized" and sends a "non-contact response".
- Response: `{ ReceiverComputerName, ReceiverMediaCapabilities, [ReceiverRecordData], [IsAirDropable] }`. `ReceiverMediaCapabilities` is UTF-8 JSON:
  - A minimal receiver sends `{"Version": 1}`.
  - Apple devices send `Version: 3` with a VideoToolbox codec table (HEVC profiles, Dolby Vision levels, ProRes, HDR flags). This is probably how senders decide whether to transcode HEIC or HEVC.

### `/Ask`
- Sent on a keep-alive connection that's then reused for `/Upload`. It blocks until the user taps Accept or Decline.
- Request keys seen from iOS 18.4: `TransferID {id}`, `TransferType`, `SenderRecordData`, `SenderID` (12 hex), `BundleID` (the sending app, e.g. `com.apple.mobileslideshow`), `SenderComputerName`, `SenderModelName` (just `"iPhone"`, not the model identifier), `Items`, `ConvertMediaFormats`, `FileIcon` (thumbnail, **JPEG 2000**), and `Files[ {FileName, FileType (UTI), FileSize, FileBomPath, FileIsDirectory, ShouldConvertMediaFormats} ]`.
- A minimal accepted request needs only `SenderComputerName`, `BundleID`, `SenderModelName`, `SenderID`, `ConvertMediaFormats` and `Files`. `FileIcon` and `TransferType` are optional.
- **Accept** returns `200` with `{ ReceiverComputerName, ReceiverModelName, … }`. iOS also includes `SupportsContactExchange` and `IDSSessionID`, among others.
- **Decline** returns **`401`**.
- **After a decline, iOS stalls further `/Ask` requests** for a while without showing a prompt.

#### `TransferType`
It's a Swift `Codable` enum, so each value is a one-key dictionary:

| Value | What it carries |
|---|---|
| `{"files": {}}` | Files listed in `Files`, followed by `/Upload`. `Items` is empty |
| `{"links": {}}` | URL strings in `Items`, with an empty `Files`. **The link is complete in `/Ask`; no `/Upload` follows** |

- iOS 18.4 does **not** reject values it doesn't know. A made-up value still produces a prompt, so you can't find other values by timing.
- A macOS 26 receiver logs "Transfer type … is supported" for each request, but redacts the value.
- Sharing a contact card from the share sheet is an ordinary `files` transfer: `BundleID com.apple.MobileAddressBook`, a `public.vcard` file and a large thumbnail.
- Replying `SupportsContactExchange: true` from our receiver didn't change what the iPhone sent.

### `/Upload`
- Headers from iOS 18.4: `Content-Type: application/x-dvzip`, `TotalBytes`, `TransferID`, and further sender-identifying headers.
- iOS 18.4 accepts an `x-dvzip` body generated by us.

### Receive steps on macOS 26
The receiver's log names four stages for each transfer:
1. `PreChecks`
2. `PreAccept`: the `/Ask` and the prompt. It includes an "Auto-accept evaluation" based on whether the sender is a contact and on a PIN, plus `contentCanAutoAccept`, `isOnlyExchange` and `isPreviewSensitive` checks.
3. `PostAccept`: the `/Upload`.
4. `Linger`: about 5 s after the upload finishes.

A link transfer goes from Accept to the end of `PostAccept` in about half a second, with no `/Upload`.

## 6. `application/x-dvzip`

```
body   := block*
block  := u32be header || payload[header & 0x7fffffff]
          header bit 31 set   -> payload stored raw
          header bit 31 clear -> payload is a zlib stream
          each block decodes to at most 128 KiB
```

The concatenated output is an **odc cpio** archive (magic `070707`) containing `.`, `./<name>`, and AppleDouble `./._<name>` metadata entries. Example: a 2.3 MB PNG became 20 blocks, 9 of them stored raw because PNG data barely compresses. It decoded byte-exact to the sender's `TotalBytes`.

Older research describes a gzip-compressed cpio body (`application/x-cpio`). We haven't tested whether current iOS still accepts that; `airdrop send --format cpio` sends it.

## 7. macOS 26: an "application service pairing" layer

A Mac on macOS 26.3.1 advertises two more Bonjour services on AWDL alongside `_airdrop._tcp`. Both are served by `rapportd`, not `sharingd`, on high ports next to each other:

| Service | TXT keys |
|---|---|
| `_appSvcPrePair._tcp` | `sn=com.apple.sharingd.AirDrop`, `at=<12 hex>`, `sid=<UUID>`, `dnm=<device name>` |
| `_applicationServicePairing._tcp` | `sn=com.apple.sharingd.AirDrop`, `at=<12 hex>`, `sid=<UUID>` |

- `sn` looks like a service name, so this is a generic pairing layer and AirDrop is one service registered with it.
- The pre-pair port completes a TLS 1.3 handshake **without a client certificate**. After that it expects a message we haven't decoded yet. Its log mentions Network.framework's `Distributed` transport and an `actorID`, so the messages may be Swift Distributed Actor calls.
- A plain TLS attempt on the pairing port gets an `internal_error` alert.
- The same Mac has a `PINPairingAirDrop` preference, and its receive step evaluates a PIN. That suggests the layer is for pairing with a non-contact using a code. **?**
- Transfers from an iOS 18.4 iPhone to this Mac used classic `_airdrop._tcp` only, and never touched these services.

## 8. NameDrop (iOS 17+), work in progress

- Holding two unlocked iPhones together shows the contact exchange screen only if the other person doesn't already have your current card. Otherwise both phones briefly show "Connected" and nothing is exchanged.
- To repeat the gesture, lock and unlock both phones.
- Through macOS CoreBluetooth we saw **no advertisement that marks the gesture**:
  - Nearby Info only changes with lock state.
  - `0x16` shows up with no gesture happening.
  - macOS delivers only about one advertisement per device every 1.5 s and hides BLE connections.
- Next step: a raw BLE capture (Linux `btmon`, or an nRF52840 running Nordic's sniffer firmware).

## 9. Observed timing (Apple ↔ Apple, 41 MB video)

| t | event |
|---|---|
| 0.18 s | `/Discover` |
| 3.47 s | `/Ask` (≈92 KB incl. thumbnail) |
| 6.69 s | Accept (human delay) |
| 7.08 s → 8.9 s | `/Upload`, ≈185 Mbit/s |

### Our implementation's throughput

An earlier note recorded about 20 Mbit/s for an iPhone → our receiver transfer. That was a single 2.3 MB PNG, which is too small for TCP to ramp up, so it doesn't show a real gap. Measured since:

| Test | Result |
|---|---|
| Our receiver, 100 MB over loopback TLS, including dvzip decode and extraction | ≈2.4 Gbit/s (CPU isn't the limit) |
| Our sender → our receiver over `awdl0` on the same Mac, 50 MB | ≈440 Mbit/s |

The receiver now decodes `x-dvzip` as the body arrives (one disk write) and asks for a 4 MB socket buffer. The sender streams the archive instead of building it in memory. A large iPhone → Mac measurement over the radio is still to do.
