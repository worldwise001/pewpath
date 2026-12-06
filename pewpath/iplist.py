"""Compact IP sets and published address lists (Tor exits, VPN ranges, blocklists). Pure: no I/O, no state.

An `IPSet` keeps sorted, merged ranges (not one object per address), so a list of hundreds of thousands of entries
costs a few MB and a lookup is a binary search. An `AddressList` is one published list: its kind, name, optional
severity `level` and the time you fetched it. Build them with the `pewpath.datasets` functions; the caller fetches.
"""
import ipaddress
from array import array
from bisect import bisect_right
from dataclasses import dataclass

MAX_RANGES = 1_000_000   # refuse a list bigger than this rather than quietly keep part of it
ANON_KINDS = ("tor-exit", "tor-relay", "vpn", "proxy")   # order: strongest evidence first
BLOCKLIST = "blocklist"


def parse_lines(lines):
    """ip_network objects from text lines: `#` and `;` start comments; bare IPs or CIDRs, v4 and v6; junk is skipped."""
    for line in lines:
        tok = line.split("#", 1)[0].split(";", 1)[0].strip().split()
        if not tok:
            continue
        try:
            yield ipaddress.ip_network(tok[0], strict=False)
        except ValueError:
            continue


def _merge(ranges):
    ranges.sort()
    out = []
    for s, e in ranges:
        if out and s <= out[-1][1] + 1:
            if e > out[-1][1]:
                out[-1][1] = e
        else:
            out.append([s, e])
    return out


class IPSet:
    """Immutable set of addresses as merged ranges. `ip in s` is a binary search; `len(s)` counts ranges."""
    __slots__ = ("_e4", "_e6", "_s4", "_s6")

    def __init__(self, networks=(), max_ranges=MAX_RANGES):
        v4, v6 = [], []
        for n in networks:
            (v4 if n.version == 4 else v6).append((int(n.network_address), int(n.broadcast_address)))
            if len(v4) + len(v6) > max_ranges * 2:
                raise ValueError(f"list has more than {max_ranges} entries")
        m4, m6 = _merge(v4), _merge(v6)
        if len(m4) + len(m6) > max_ranges:
            raise ValueError(f"list has more than {max_ranges} entries")
        object.__setattr__(self, "_s4", array("I", (s for s, _ in m4)))
        object.__setattr__(self, "_e4", array("I", (e for _, e in m4)))
        object.__setattr__(self, "_s6", tuple(s for s, _ in m6))
        object.__setattr__(self, "_e6", tuple(e for _, e in m6))

    def __setattr__(self, k, v):
        raise AttributeError("IPSet is immutable")

    def __len__(self):
        return len(self._s4) + len(self._s6)

    def __contains__(self, ip):
        try:
            a = ip if isinstance(ip, (ipaddress.IPv4Address, ipaddress.IPv6Address)) else ipaddress.ip_address(ip)
        except ValueError:
            return False
        starts, ends = (self._s4, self._e4) if a.version == 4 else (self._s6, self._e6)
        i = bisect_right(starts, int(a)) - 1
        return i >= 0 and int(a) <= ends[i]


@dataclass(frozen=True)
class AddressList:
    """One published list. `kind` is tor-exit, tor-relay, vpn, proxy or blocklist; `level` ranks blocklists (1 = fewest
    false positives); `fetched_at` is when you fetched it (epoch seconds), so facts can say how old their evidence is."""
    kind: str
    name: str
    ips: IPSet
    level: int | None = None
    fetched_at: float | None = None

    def __contains__(self, ip):
        return ip in self.ips

    def __len__(self):
        return len(self.ips)


def matches(lists, ip, kinds=None):
    """The lists containing `ip` (optionally only of `kinds`), most severe first: anonymizer kinds in ANON_KINDS order,
    blocklists by ascending level."""
    try:
        a = ipaddress.ip_address(ip)
    except ValueError:
        return ()
    hit = [li for li in lists if (kinds is None or li.kind in kinds) and a in li.ips]
    return tuple(sorted(hit, key=lambda li: (ANON_KINDS.index(li.kind) if li.kind in ANON_KINDS else len(ANON_KINDS),
                                             li.level if li.level is not None else 99, li.name)))


def age(fetched_at, now):
    """'5m', '3h' or '2d' between fetched_at and now, or '' when either is unknown."""
    if fetched_at is None or now is None:
        return ""
    s = max(0, now - fetched_at)
    return f"{s / 86400:.0f}d" if s >= 2 * 86400 else f"{s / 3600:.0f}h" if s >= 3600 else f"{s / 60:.0f}m"
