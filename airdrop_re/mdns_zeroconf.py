"""Portable mDNS / DNS-SD backend (python-zeroconf), with the same API as bonjour.py.

Used on Linux, where an open AWDL implementation (OWL, owly) provides the
`awdl0` interface but there is no mDNSResponder to talk to. Everything runs
IPv6-only on that one interface, as AirDrop does.
"""
import socket
import threading
import time

from zeroconf import (AddressResolverIPv6, IPVersion, NonUniqueNameException, ServiceBrowser,
                      ServiceInfo, Zeroconf, ZeroconfServiceTypes)

_lock = threading.Lock()
_instances = {}
_resolved = {}  # hostname -> address, filled by resolve()


def _zc(interface):
    with _lock:
        if interface not in _instances:
            _instances[interface] = Zeroconf(interfaces=[socket.if_nametoindex(interface)],
                                             ip_version=IPVersion.V6Only)
        return _instances[interface]


def iface_address(interface):
    from .system import iface_address as addr
    return addr(interface)


def _fq(regtype):
    return regtype.rstrip(".") + ".local."


class HostRecord:
    """zeroconf answers AAAA for a service's host itself, so this only tracks the address."""

    def __init__(self, hostname, interface="awdl0", on_status=None):
        self.hostname, self.interface = hostname, interface
        self.addr = iface_address(interface)
        if not self.addr:
            raise OSError(f"{interface} has no IPv6 link-local address")
        (on_status or (lambda *a: None))(0, hostname, self.addr)

    def close(self):
        pass


class Registration:
    def __init__(self, name, regtype, port, txt: dict, interface="awdl0", on_status=None, host=None):
        self.zc = _zc(interface)
        self.interface = interface
        addr = iface_address(interface)
        if not addr:
            raise OSError(f"{interface} has no IPv6 link-local address")
        self.info = ServiceInfo(
            _fq(regtype), f"{name}.{_fq(regtype)}", port=port, properties=dict(txt),
            server=host or f"{socket.gethostname()}.local.",
            addresses=[socket.inet_pton(socket.AF_INET6, addr)])
        err = 0
        try:
            self.zc.register_service(self.info, allow_name_change=True)
        except NonUniqueNameException:
            err = -65548  # kDNSServiceErr_NameConflict, like dns_sd
        if on_status:
            on_status(err, name, "local.")
        self._stop = False
        self.addr = addr
        threading.Thread(target=self._watch, daemon=True).start()

    def _watch(self):
        # AWDL link-local addresses can change; keep the AAAA record current.
        while not self._stop:
            time.sleep(2)
            new = iface_address(self.interface)
            if new and new != self.addr and not self._stop:
                self.addr = new
                self.info.addresses = [socket.inet_pton(socket.AF_INET6, new)]
                self.zc.update_service(self.info)

    def close(self):
        self._stop = True
        try:
            self.zc.unregister_service(self.info)
        except Exception:
            pass


def browse(regtype="_airdrop._tcp", seconds=4.0, interface="awdl0"):
    found = {}
    suffix = "." + _fq(regtype)

    class Listener:
        def add_service(self, zc, type_, name):
            found[name[:-len(suffix)] if name.endswith(suffix) else name] = "local."

        def update_service(self, zc, type_, name):
            self.add_service(zc, type_, name)

        def remove_service(self, zc, type_, name):
            pass

    b = ServiceBrowser(_zc(interface), _fq(regtype), Listener())
    time.sleep(seconds)
    b.cancel()
    return list(found.items())


def browse_types(seconds=6.0, interface="awdl0"):
    types = ZeroconfServiceTypes.find(zc=_zc(interface), timeout=seconds)
    return sorted(t[:-len(".local.")] if t.endswith(".local.") else t for t in types)


def _v6(addresses):
    for a in addresses:
        a = a.split("%")[0]
        if a.lower().startswith("fe80"):
            return a
    return addresses[0].split("%")[0] if addresses else None


def resolve(name, regtype="_airdrop._tcp", domain="local.", interface="awdl0", seconds=3.0):
    info = _zc(interface).get_service_info(_fq(regtype), f"{name}.{_fq(regtype)}", timeout=int(seconds * 1000))
    if not info:
        return None
    txt = {(k.decode(errors="replace") if isinstance(k, bytes) else k):
           (v.decode(errors="replace") if isinstance(v, bytes) else (v or ""))
           for k, v in (info.properties or {}).items()}
    addr = _v6(info.parsed_scoped_addresses(IPVersion.V6Only))
    if addr:
        _resolved[info.server] = addr
    return info.server, info.port, txt


def addr_v6(host, interface="awdl0", seconds=3.0):
    if host in _resolved:
        return _resolved[host]
    r = AddressResolverIPv6(host)
    if r.request(_zc(interface), int(seconds * 1000)):
        return _v6(r.parsed_scoped_addresses())
    return None
