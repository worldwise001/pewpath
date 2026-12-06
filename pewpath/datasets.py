"""Build immutable reference datasets from raw source payloads. Pure: no I/O, no network, no module state.

You fetch the data (PeeringDB, a geofeed, ...) and pass the parsed rows in; each builder returns a frozen,
versioned object that inference functions can later take as an explicit argument, like `hints=`. Building is
cheap, so keep the raw rows and rebuild after upgrading pewpath: a newer release may read the same rows better.

    fac = pewpath.datasets.from_peeringdb(fac_rows, netfac_rows)
    fac.by_asn(16509)                  # facilities where AWS is present
    fac.near(50.11, 8.68, km=100)      # facilities within 100 km of Frankfurt, nearest first

A facility is a place a network is *present*, not proof of where any one IP is.
"""
from dataclasses import dataclass, field
from types import MappingProxyType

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
