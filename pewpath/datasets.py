"""Build immutable reference datasets from raw source payloads. Pure: no I/O, no network, no module state.

You fetch the data (PeeringDB, a geofeed, ...) and pass the parsed rows in; each builder returns a frozen,
versioned object that inference functions can later take as an explicit argument, like `hints=`. Building is
cheap, so keep the raw rows and rebuild after upgrading pewpath: a newer release may read the same rows better.

    fac = pewpath.datasets.from_peeringdb(fac_rows, netfac_rows)
    fac.by_asn(16509)                  # facilities where AWS is present
    fac.near(50.11, 8.68, km=100)      # facilities within 100 km of Frankfurt, nearest first

A facility is a place a network is *present*, not proof of where any one IP is.

    ex = pewpath.datasets.exchanges_from_peeringdb(ix_rows, ixlan_rows, ixpfx_rows, netixlan_rows)
    ex.at("192.0.2.5")                 # the exchange whose peering LAN holds this address, or None
    ex.members("Example-IX")           # ASNs with a port there

    aws = pewpath.datasets.from_cloud_ranges("aws", ip_ranges_json)
    aws.lookup("198.51.100.7")         # {'provider': 'aws', 'service': ..., 'region': ..., 'place': {...}, ...}

Hand them to `pewpath.describe_ip(..., data=Bundle(facilities=..., exchanges=..., cloud=(aws, ...)))`.
"""
import ipaddress
from dataclasses import dataclass, field
from types import MappingProxyType

from . import cloud
from .geohint import distance_km

SCHEMA = 1  # bump when the shape of a built dataset changes


@dataclass(frozen=True)
class Facility:
    id: int
    name: str
    city: str
    cc: str
    lat: float
    lon: float
    nets: int = 0                # networks present, as PeeringDB reports it (0 if the row has no net_count)
    asns: frozenset = frozenset()  # ASNs present in this facility, from the netfac rows you passed
    ixs: tuple = ()              # names of exchanges at this facility (needs ix_rows and ixfac_rows)

    @property
    def url(self):
        return f"https://www.peeringdb.com/fac/{self.id}"


@dataclass(frozen=True)
class Facilities:
    facilities: tuple = ()
    schema: int = SCHEMA
    source: str = "peeringdb"
    _by_asn: MappingProxyType = field(default_factory=lambda: MappingProxyType({}), repr=False, compare=False)

    def __len__(self):
        return len(self.facilities)

    def __iter__(self):
        return iter(self.facilities)

    def asns(self):
        """Every ASN that has at least one facility, sorted."""
        return tuple(sorted(self._by_asn))

    def by_asn(self, asn):
        """Facilities where `asn` (int or 'AS123') is present, sorted by name; empty when unknown."""
        try:
            asn = int(str(asn).upper().removeprefix("AS"))
        except ValueError:
            return ()
        return self._by_asn.get(asn, ())

    def near(self, lat, lon, km, asn=None):
        """Facilities within `km` of a point (optionally only where `asn` is present), nearest first."""
        pool = self.facilities if asn is None else self.by_asn(asn)
        hits = sorted(((distance_km(lat, lon, f.lat, f.lon), f.id, f) for f in pool), key=lambda t: t[:2])
        return tuple(f for d, _, f in hits if d <= km)


def _num(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def from_peeringdb(fac_rows, netfac_rows, ix_rows=None, ixfac_rows=None):
    """Facilities with the ASNs present in each, from PeeringDB `fac` and `netfac` rows (lists of dicts).

    Needed fields: fac `id`, `name`, `city`, `country`, `latitude`, `longitude` (`net_count` optional);
    netfac `local_asn`, `fac_id`. `ix_rows` (`id`, `name`) with `ixfac_rows` (`ix_id`, `fac_id`) add the exchanges.
    Rows that are not dicts, lack an id, or have no usable coordinates are skipped.
    """
    facs = {}
    for r in fac_rows or ():
        if not isinstance(r, dict):
            continue
        lat, lon = _num(r.get("latitude")), _num(r.get("longitude"))
        if r.get("id") is None or lat is None or lon is None or not (-90 <= lat <= 90 and -180 <= lon <= 180):
            continue
        facs[r["id"]] = r
    asns, ixs = {}, {}
    for r in netfac_rows or ():
        if isinstance(r, dict) and r.get("fac_id") in facs and isinstance(r.get("local_asn"), int):
            asns.setdefault(r["fac_id"], set()).add(r["local_asn"])
    names = {r.get("id"): r.get("name") for r in ix_rows or () if isinstance(r, dict) and r.get("name")}
    for r in ixfac_rows or ():
        if isinstance(r, dict) and r.get("fac_id") in facs and r.get("ix_id") in names:
            ixs.setdefault(r["fac_id"], set()).add(names[r["ix_id"]])
    built = tuple(sorted((
        Facility(id=i, name=r.get("name") or "", city=r.get("city") or "", cc=r.get("country") or "",
                 lat=round(float(r["latitude"]), 3), lon=round(float(r["longitude"]), 3),
                 nets=r.get("net_count") if isinstance(r.get("net_count"), int) else 0,
                 asns=frozenset(asns.get(i, ())), ixs=tuple(sorted(ixs.get(i, ()))))
        for i, r in facs.items()), key=lambda f: (f.name, f.id)))
    index = {}
    for f in built:
        for a in f.asns:
            index.setdefault(a, []).append(f)
    return Facilities(built, _by_asn=MappingProxyType({a: tuple(v) for a, v in index.items()}))


# ---------------------------------------------------------------- exchanges

@dataclass(frozen=True)
class Exchange:
    id: int
    name: str
    city: str = ""
    cc: str = ""
    prefixes: tuple = ()        # peering LAN prefixes, as strings
    members: frozenset = frozenset()  # ASNs with a port (needs netixlan rows)

    @property
    def url(self):
        return f"https://www.peeringdb.com/ix/{self.id}"


@dataclass(frozen=True)
class Exchanges:
    exchanges: tuple = ()
    schema: int = SCHEMA
    source: str = "peeringdb"
    _lans: MappingProxyType = field(default_factory=lambda: MappingProxyType({}), repr=False, compare=False)   # version -> plen -> net -> id
    _lens: MappingProxyType = field(default_factory=lambda: MappingProxyType({}), repr=False, compare=False)
    _ports: MappingProxyType = field(default_factory=lambda: MappingProxyType({}), repr=False, compare=False)  # address -> (ix id, asn)
    _by_id: MappingProxyType = field(default_factory=lambda: MappingProxyType({}), repr=False, compare=False)

    def __len__(self):
        return len(self.exchanges)

    def __iter__(self):
        return iter(self.exchanges)

    def get(self, ix):
        """An Exchange by PeeringDB id or exact name, or None."""
        if ix in self._by_id:
            return self._by_id[ix]
        return next((e for e in self.exchanges if e.name == ix), None)

    def at(self, ip):
        """The Exchange whose peering LAN contains `ip` (longest prefix), or None. A hit means the address is a member's
        router port on that exchange's fabric, wherever the owner is registered."""
        try:
            a = ipaddress.ip_address(ip)
        except ValueError:
            return None
        x, bits = int(a), a.max_prefixlen
        for plen in self._lens.get(a.version, ()):
            ix = self._lans[a.version][plen].get(x >> (bits - plen) << (bits - plen))
            if ix is not None:
                return self._by_id.get(ix)
        return None

    def port_asn(self, ip):
        """The ASN PeeringDB lists for exactly this address on an exchange LAN (needs netixlan rows), or None."""
        try:
            a = str(ipaddress.ip_address(ip))
        except ValueError:
            return None
        hit = self._ports.get(a)
        return hit[1] if hit else None

    def members(self, ix):
        """ASNs with a port at the exchange (id or name); empty when unknown."""
        e = self.get(ix)
        return e.members if e else frozenset()

    def of_asn(self, asn):
        """Exchanges `asn` (int or 'AS123') has a port at, sorted by name."""
        try:
            asn = int(str(asn).upper().removeprefix("AS"))
        except ValueError:
            return ()
        return tuple(sorted((e for e in self.exchanges if asn in e.members), key=lambda e: (e.name, e.id)))

    def names_of_asn(self, asn):
        """Set of exchange names: the `ix_names` function `annotate_shared_ixs` wants is `lambda a: ex.names_of_asn(a)`."""
        return {e.name for e in self.of_asn(asn)}


def exchanges_from_peeringdb(ix_rows, ixlan_rows, ixpfx_rows, netixlan_rows=None):
    """Exchanges with their peering LAN prefixes and (optionally) member ports, from PeeringDB rows.

    Needed fields: `ix` id, name (city, country optional); `ixlan` id, ix_id; `ixpfx` ixlan_id, prefix;
    `netixlan` (optional) asn, ix_id, ipaddr4, ipaddr6. Prefixes are linked to exchanges only through `ixlan`:
    a prefix whose ixlan is unknown is skipped, never guessed.
    """
    ixs = {r["id"]: r for r in ix_rows or () if isinstance(r, dict) and r.get("id") is not None and r.get("name")}
    lan_ix = {r["id"]: r["ix_id"] for r in ixlan_rows or () if isinstance(r, dict) and r.get("ix_id") in ixs and r.get("id") is not None}
    lans, prefixes = {4: {}, 6: {}}, {}
    for r in ixpfx_rows or ():
        if not isinstance(r, dict) or r.get("ixlan_id") not in lan_ix:
            continue
        try:
            net = ipaddress.ip_network(r.get("prefix"), strict=False)
        except (ValueError, TypeError):
            continue
        ix = lan_ix[r["ixlan_id"]]
        lans[net.version].setdefault(net.prefixlen, {})[int(net.network_address)] = ix
        prefixes.setdefault(ix, set()).add(str(net))
    members, ports = {}, {}
    for r in netixlan_rows or ():
        if not isinstance(r, dict) or r.get("ix_id") not in ixs or not isinstance(r.get("asn"), int):
            continue
        members.setdefault(r["ix_id"], set()).add(r["asn"])
        for k in ("ipaddr4", "ipaddr6"):
            try:
                ports[str(ipaddress.ip_address(r.get(k)))] = (r["ix_id"], r["asn"])
            except (ValueError, TypeError):
                pass
    built = tuple(sorted((
        Exchange(id=i, name=r["name"], city=r.get("city") or "", cc=r.get("country") or "",
                 prefixes=tuple(sorted(prefixes.get(i, ()))), members=frozenset(members.get(i, ())))
        for i, r in ixs.items()), key=lambda e: (e.name, e.id)))
    return Exchanges(built,
                     _lans=MappingProxyType({v: MappingProxyType({n: MappingProxyType(t) for n, t in tt.items()}) for v, tt in lans.items()}),
                     _lens=MappingProxyType({v: tuple(sorted(tt, reverse=True)) for v, tt in lans.items()}),
                     _ports=MappingProxyType(ports), _by_id=MappingProxyType({e.id: e for e in built}))


# ---------------------------------------------------------------- cloud ranges

def from_cloud_ranges(provider, payload):
    """A `cloud.CloudRanges` from one provider's published list: `provider` is one of cloud.PARSERS ("aws", "gcp", "oracle",
    "digitalocean", "linode"); `payload` is the parsed JSON (aws, gcp, oracle) or the geofeed text (digitalocean, linode)."""
    if provider not in cloud.PARSERS:
        raise ValueError(f"unknown provider {provider!r}; one of {', '.join(sorted(cloud.PARSERS))}")
    try:
        return cloud.CloudRanges(cloud.PARSERS[provider](payload))
    except (AttributeError, TypeError, KeyError):
        return cloud.CloudRanges()  # a reply of the wrong shape: an empty table, not a crash


# ---------------------------------------------------------------- bundle

@dataclass(frozen=True)
class Bundle:
    """Everything `describe_ip(data=...)` can use; each part is optional. `cloud` is one CloudRanges or a tuple of them."""
    facilities: Facilities | None = None
    exchanges: Exchanges | None = None
    cloud: tuple = ()

    def __post_init__(self):
        c = self.cloud
        object.__setattr__(self, "cloud", (c,) if isinstance(c, cloud.CloudRanges) else tuple(c or ()))
