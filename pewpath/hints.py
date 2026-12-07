"""Location hints / corrections, loaded at startup from JSON (stdlib only).

Files, merged in order (later wins):
  hints.json          shipped with pewpath: general, public facts about networks (CDN/edge
                      ASNs, router/host naming schemes). Contributions welcome.
  extra paths    passed to load(): files of your own, same schema (e.g. where your VPS really is)

Schema (all sections optional):
  {
    "asn":      {"36183": {"kind": "edge", "name": "Akamai"},              # served from a PoP near you
                 "393220": {"city": "San Jose", "cc": "US"}},              # this ASN lives in one place
    "prefix":   {"203.0.113.0/24": {"city": "Toronto", "cc": "CA"},        # or "lat"/"lon" instead of city
                 "198.51.100.7/32": {"lat": 43.7, "lon": -79.4, "label": "my VPS"}},
    "hostname": [{"pattern": "^derp(\\\\d+)[a-z]?\\\\.tailscale\\\\.com$", "map": {"21": "Toronto"}},
                 {"pattern": "^[a-z]{2}([a-z]{3})\\\\d+-vip-", "iata": 1}],   # capture group 1 is an airport code
    "provider": {"cloud": {"aws": "Amazon Web Services"},                  # cloud-range key -> provider name
                 "asn": {"16509": "Amazon Web Services"},                  # origin ASN -> provider (siblings share a name)
                 "hostname": [{"pattern": "\\.amazonaws\\.com$", "provider": "Amazon Web Services"}],
                 "name": [{"pattern": "^AMAZON-", "provider": "Amazon Web Services"}]}   # registry AS name
  }
"""
import ipaddress
import json
import os
import re
from functools import lru_cache
from types import MappingProxyType

from . import geohint

HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_FILES = [os.path.join(HERE, "hints.json")]


def _place(spec):
    """{"city": ..., "cc": ...} or {"lat": ..., "lon": ...} -> place dict, or None."""
    if spec.get("lat") is not None and spec.get("lon") is not None:
        return {"city": spec.get("city") or spec.get("label") or "", "cc": spec.get("cc", ""),
                "lat": float(spec["lat"]), "lon": float(spec["lon"])}
    p = geohint.city_lookup(spec.get("city", ""), spec.get("cc") or None)
    return dict(p) if p else None


HQ_KM = 50   # default radius of a provider's headquarters, in km
METRO_KM = 40   # default radius of a candidate city's metro area, in km (a `sites` city may give its own metro_km)

class Hints:
    """Hostname rules, ASN facts and prefix hints. Build with load(), then use: after freeze() (which load() calls)
    the object is read-only, so one instance can be shared freely and two never affect each other."""

    _frozen = False

    def __setattr__(self, name, value):
        if self._frozen:
            raise AttributeError("Hints is frozen")
        object.__setattr__(self, name, value)

    def freeze(self):
        """Make the contents read-only (tuples, frozensets, read-only mappings). Returns self."""
        if not self._frozen:
            self.edge_asns, self.anycast_asns = frozenset(self.edge_asns), frozenset(self.anycast_asns)
            self.own_datacenter_asns = frozenset(self.own_datacenter_asns)
            self.asn_places = MappingProxyType(dict(self.asn_places))
            self.hq = MappingProxyType(dict(self.hq))
            self.prefixes, self.rules = tuple(self.prefixes), tuple(self.rules)
            self.sites = tuple(self.sites)
            self.provider_asns = MappingProxyType(dict(self.provider_asns))
            self.provider_clouds = MappingProxyType(dict(self.provider_clouds))
            self.provider_hosts, self.provider_names = tuple(self.provider_hosts), tuple(self.provider_names)
            self.provider_kinds = MappingProxyType(dict(self.provider_kinds))
            self.mobile_asns, self.mobile_names = frozenset(self.mobile_asns), tuple(self.mobile_names)
            self.ptr = MappingProxyType({k: tuple(v) for k, v in self.ptr.items()})
            self.files, self.errors = tuple(self.files), tuple(self.errors)
            object.__setattr__(self, "_frozen", True)
        return self

    def __init__(self):
        self.edge_asns, self.anycast_asns, self.asn_places = set(), set(), {}
        self.hq = {}   # ASN -> tuple of {city, cc, lat, lon, radius_km}: where the network is registered, a GeoIP default, not a host's place
        self.own_datacenter_asns = set()   # networks big enough that their hosts sit in their own datacenters
        self.prefixes = []        # [(cidr, place, label)]: the caller builds its own lookup from these
        self.rules = []           # [(compiled, spec)]
        self.sites = []           # [{asns, nets, places, note}]: networks placed at the nearest of a few candidate cities
        self.provider_asns, self.provider_clouds = {}, {}   # ASN -> provider name; cloud-range key -> provider name
        self.provider_kinds = {}   # provider name -> hosting | transit | vpn
        self.mobile_asns, self.mobile_names = set(), []   # mobile carriers: ASNs and AS-name regexes
        self.ptr = {"residential": [], "mobile": [], "octets": []}   # compiled reverse-DNS patterns
        self.provider_hosts, self.provider_names = [], []   # [(compiled, provider)] on reverse DNS / on the registry AS name
        self.files, self.errors = [], []

    def load(self, paths):
        """Merge JSON files into this (not yet frozen) object, later files winning. Returns self."""
        if self._frozen:
            raise RuntimeError("Hints is frozen")
        for path in paths:
            if not path or not os.path.exists(path):
                continue
            try:
                with open(path, encoding="utf-8") as fh:
                    self.merge(json.load(fh))
                self.files.append(path)
            except (OSError, ValueError) as e:
                self.errors.append(f"{path}: {e}")
        return self

    def _hq(self, spec, where):
        """The `hq` of an asn or sites entry (one place or a list) -> tuple of places with radius_km; bad ones are errors."""
        out = []
        for q in ([spec] if isinstance(spec, dict) else spec or ()):
            p = _place(q) if isinstance(q, dict) else None
            if not p:
                self.errors.append(f"{where}: hq: unknown city {q!r} (give lat/lon)")
                continue
            try:
                km = float(q.get("radius_km", HQ_KM))
            except (TypeError, ValueError):
                km = HQ_KM
            out.append(dict(p, radius_km=km))
        return tuple(out)

    def hq_for(self, asn, ip):
        """The headquarters places GeoIP may answer instead of a router of this network: its asn entry's, plus those of a sites rule covering it."""
        rule = self.sites_for(asn, ip)
        return tuple(self.hq.get(asn, ())) + (rule["hq"] if rule else ())

    def _site_rule(self, spec):
        asns, nets, places = set(), [], []
        for a in spec.get("asn") or ():
            try:
                asns.add(int(str(a).upper().removeprefix("AS")))
            except ValueError:
                self.errors.append(f"sites: bad asn {a!r}")
        for cidr in spec.get("prefix") or ():
            try:
                nets.append(ipaddress.ip_network(cidr, strict=False))
            except ValueError:
                self.errors.append(f"sites: bad prefix {cidr!r}")
        for c in spec.get("cities") or ():
            p = _place({"city": c} if isinstance(c, str) else c)
            if p:
                try:
                    km = float(c.get("metro_km", METRO_KM)) if isinstance(c, dict) else METRO_KM
                except (TypeError, ValueError):
                    km = METRO_KM
                places.append(dict(p, metro_km=km))   # the city stands for its metro area: this far from its centre
            else:
                self.errors.append(f"sites: unknown city {c!r} (give lat/lon)")
        if (asns or nets) and places:
            self.sites.append({"asns": frozenset(asns), "nets": tuple(nets), "places": tuple(places),
                               "note": str(spec.get("note") or "network sites (hints)").split(":")[0][:80],
                               "hq": self._hq(spec.get("hq"), "sites")})
        elif spec:
            self.errors.append("sites: a rule needs asn or prefix, and cities")

    def sites_for(self, asn, ip):
        """The first sites rule that covers this ASN or address, or None."""
        try:
            addr = ipaddress.ip_address(ip) if ip else None
        except ValueError:
            addr = None
        for rule in self.sites:
            if asn in rule["asns"] or (addr is not None and any(addr.version == n.version and addr in n for n in rule["nets"])):
                return rule
        return None

    def merge(self, d):
        if self._frozen:
            raise RuntimeError("Hints is frozen")
        for asn, spec in (d.get("asn") or {}).items():
            try:
                n = int(str(asn).upper().removeprefix("AS"))
            except ValueError:
                self.errors.append(f"bad asn {asn!r}")
                continue
            kind = spec.get("kind")
            if kind == "edge":
                self.edge_asns.add(n)
            elif kind == "anycast":
                self.anycast_asns.add(n)
            if spec.get("own_datacenter"):
                self.own_datacenter_asns.add(n)
            hq = self._hq(spec.get("hq"), f"asn {asn}")
            if hq:
                self.hq[n] = hq
            p = _place(spec)
            if p:
                if spec.get("note"):
                    p["note"] = str(spec["note"])
                if spec.get("confidence") in ("low", "medium", "high"):
                    p["confidence"] = spec["confidence"]
                self.asn_places[n] = p
        for cidr, spec in (d.get("prefix") or {}).items():
            p = _place(spec)
            if p:
                self.prefixes.append((cidr, p, spec.get("label", "")))
            else:
                self.errors.append(f"prefix {cidr}: unknown city {spec.get('city')!r} (give lat/lon)")
        for spec in d.get("sites") or ():
            self._site_rule(spec)
        prov = d.get("provider") or {}
        for asn, name in (prov.get("asn") or {}).items():
            try:
                self.provider_asns[int(str(asn).upper().removeprefix("AS"))] = str(name)
            except ValueError:
                self.errors.append(f"bad provider asn {asn!r}")
        self.provider_kinds.update({str(k): str(v) for k, v in (prov.get("kind") or {}).items()})
        mob = d.get("mobile") or {}
        for a in mob.get("asn") or ():
            if isinstance(a, int):
                self.mobile_asns.add(a)
        for key, into in (("name", self.mobile_names), *((k, self.ptr[k]) for k in self.ptr)):
            src = mob if key == "name" and into is self.mobile_names else (d.get("ptr") or {})
            for pat in src.get(key) or ():
                try:
                    into.append(re.compile(pat, re.I))
                except (re.error, TypeError) as e:
                    self.errors.append(f"pattern {pat!r}: {e}")
        self.provider_clouds.update({str(k): str(v) for k, v in (prov.get("cloud") or {}).items()})
        for key, into in (("hostname", self.provider_hosts), ("name", self.provider_names)):
            for spec in prov.get(key) or []:
                try:
                    into.append((re.compile(spec["pattern"], re.I), str(spec["provider"])))
                except (KeyError, re.error) as e:
                    self.errors.append(f"provider {key} rule {spec!r}: {e}")
        for spec in d.get("hostname") or []:
            try:
                self.rules.append((re.compile(spec["pattern"], re.I), spec))
            except (KeyError, re.error) as e:
                self.errors.append(f"hostname rule {spec!r}: {e}")

    def place_for_name(self, name):
        """(place, how) from the hostname rules, or (None, None)."""
        for rx, spec in self.rules:
            m = rx.search(name or "")
            if not m:
                continue
            if "map" in spec:
                city = spec["map"].get(m.group(1))
                p = geohint.city_lookup(city) if city else None
            elif "iata" in spec:
                p = geohint.IATA.get(m.group(int(spec["iata"])).lower())
            else:
                p = _place(spec)
            if p:
                note = spec.get("note") or spec["pattern"]
                return dict(p), "hint: " + (note.split(":")[0] if ":" in note else note)[:80]   # "Apple edge: <country>..." names the rule
        return None, None


def load(extra=()):
    """A NEW read-only Hints: the packaged hints.json plus the extra files. Changes no global state."""
    return Hints().load([*DEFAULT_FILES, *extra]).freeze()


@lru_cache(maxsize=1)
def default():
    """The shared Hints built once from the packaged hints.json; used when a function gets no `hints`."""
    return load()
