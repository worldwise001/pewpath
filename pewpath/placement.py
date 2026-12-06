"""Internal: the host half of placement, used by `pewpath.place`. Not public API; call `pewpath.place`.

Where does a host sit on a map, and how sure are we? Pure.

`place_host` takes what a caller already knows about one remote host (its GeoIP/hint record, origin ASN, the
CDN PoPs that serve the caller, the last placed hop of a traceroute to it, a ping time) and returns one fact:
`{"value": {...}, "confidence", "how"}`. Nothing is fetched here and nothing is drawn: the caller decides how a dot
for an "anycast" or "edge" host is drawn (these have no single place) and how dots at the same spot stack.

value keys:
  via        what placed it: "pop" | "anycast" | "traceroute" | "edge" | the record's own loc_src (cloud, hint,
             hostname, asn, registry) | "geoip"
  at         [lon, lat] when a position is known (a PoP, a traceroute's last hop, a GeoIP fix), else None
  pop        the PoP dict when `via` is "pop", else None
  anycast    the address has no single place; you reach the PoP nearest you
  edge       a CDN/edge box near you; the country-level record is not where it is
  unplaced   nothing better than "somewhere in this country": do not draw it on a centroid
  ping_bad   a ping time from home rules out a plain GeoIP position (sets `unplaced`, or `via` "traceroute" when `route` is given)
  coarse     a guess: unplaced, or placed only by registry address
"""
import math

from . import geohint
from . import hints as _hints

# big anycast networks (matched by ASN once the origin AS is known) and big content/edge networks whose addresses
# GeoIP often knows only to the country. Hints.json adds more (kind "anycast" / "edge").
ANYCAST_ASNS = frozenset({13335, 209242, 54113, 19281, 3557, 36692})
EDGE_ASNS = frozenset({15169, 54113, 13335, 209242, 32934, 714, 6185, 20940, 16625, 36183})
# loc_src values that are not "a located fact": the record is a country centroid or a "near you" marker
EDGE_RTT_MS = 40   # a PoP near you answers faster than this round trip
WEAK_SRC = ("country", "edge", "anycast", "cdn")
VAGUE_RADIUS_KM = 500
KM_PER_MS_ONE_WAY = 200   # light in fibre, one way, per ms of round trip /2


def distance_km(a, b):
    """Great-circle km between two [lon, lat] points."""
    (lo1, la1), (lo2, la2) = ([math.radians(x) for x in p] for p in (a, b))
    h = math.sin((la2 - la1) / 2) ** 2 + math.cos(la1) * math.cos(la2) * math.sin((lo2 - lo1) / 2) ** 2
    return 2 * 6371 * math.asin(min(1.0, math.sqrt(h)))


def ping_rules_out(home, ll, rtt, radius=0, slack=100):
    """A round trip from `home` that is too short to reach `ll` (+ its error radius and slack) at light-in-fibre
    speed. Only a place it makes impossible: no stretch factor, no claim without a ping."""
    return rtt is not None and distance_km(home, ll) > rtt / 2 * KM_PER_MS_ONE_WAY + slack + (radius or 0)


def anycast_asn(asn, hints):
    """True for a network whose addresses are anycast as a rule."""
    return asn in ANYCAST_ASNS or asn in hints.anycast_asns


def place_host(geo, asn=None, *, pops=None, pop_asn=None, route=None, rtt=None, home=None, hints=None):
    """Placement fact for one remote host.

    geo: the host's record ({lat, lon, radius, loc_src, anycast, cdn, edge, ...}); asn: origin ASN or None;
    pops: {provider: {lat, lon, ...}} of PoPs serving the caller; pop_asn: {asn: provider};
    route: [lon, lat] of the last hop of our own traceroute to it that could be placed (or None);
    rtt: measured round trip in ms (or None); home: [lon, lat] only when it is the user's real location."""
    h = hints or _hints.default()
    g, pops, pop_asn = geo or {}, pops or {}, pop_asn or {}
    how = []
    anycast = bool(g.get("anycast")) or (anycast_asn(asn, h) and g.get("loc_src") not in ("hint", "cloud"))   # a hint or a cloud range stands
    placed_by = bool(g.get("loc_src")) and g["loc_src"] not in WEAK_SRC   # cloud, hint, hostname, asn, registry
    big = asn in h.own_datacenter_asns or asn in h.provider_asns
    kansas = bool(big and not placed_by and geohint.is_kansas_guess(g))   # a big provider's block GeoIP shrugged onto Kansas City
    null = not placed_by and geohint.is_null_island(g)   # 0,0 is a database's "no answer", for any network
    vague = (not anycast and not g.get("cdn") and not placed_by
             and (g.get("lat") is None or (g.get("radius") or 0) >= VAGUE_RADIUS_KM or kansas or null))
    prov = g["anycast"] if isinstance(g.get("anycast"), str) else g.get("cdn") or pop_asn.get(asn)
    pop = pops.get(prov) if prov else None
    pop = pop if pop and pop.get("lat") is not None else None
    # our own traceroute beats a centroid. For networks whose hosts answer from inside their own datacenters the
    # hop we can place is the nearest one before them (an ingress router or metro), so it is used, at low confidence
    own_dc = asn in h.own_datacenter_asns
    routed = bool(vague and not pop and route)
    if routed and own_dc:
        how.append("provider network: best prior hop")
    # an edge network listed by ASN is only an assumption: a ping that is too slow for a nearby PoP refutes it
    listed = bool(vague and (asn in EDGE_ASNS or asn in h.edge_asns))
    refuted = bool(listed and rtt is not None and rtt > EDGE_RTT_MS)
    edge = not anycast and not routed and (bool(g.get("edge")) or bool(g.get("cdn")) or (listed and not refuted))
    if refuted:
        how.append(f"{rtt:g} ms ping: too slow for an edge")
    elif edge and listed and not g.get("edge") and not g.get("cdn"):
        how.append("edge assumed from ASN" + (f", {rtt:g} ms ping fits" if rtt is not None else ", no ping yet"))
    use_pop = pop if (anycast or edge) else None
    unplaced = bool(vague and not routed and not edge)
    ping_bad = bool(not placed_by and not unplaced and not routed and not use_pop and not edge and not anycast
                    and home and g.get("lat") is not None and ping_rules_out(home, [g["lon"], g["lat"]], rtt, g.get("radius")))
    if ping_bad:
        how.append(f"{rtt:g} ms ping rules out GeoIP")
        if route:   # our own traceroute still says roughly where it is
            routed, unplaced = True, False
        else:
            unplaced = True
    via = ("pop" if use_pop else "anycast" if anycast else "traceroute" if routed else "edge" if edge
           else g.get("loc_src") or "geoip")
    at = ([use_pop["lon"], use_pop["lat"]] if use_pop else None if anycast or edge else
          list(route) if routed else [g["lon"], g["lat"]] if g.get("lat") is not None else None)
    how.insert(0, {"pop": "CDN PoP serving you", "anycast": "anycast: no single place",
                   "traceroute": "last placed traceroute hop", "edge": "edge network: no fixed place"}.get(
        via, f"record placed by {via}"))
    if unplaced:
        how.append("country only: not drawn")
    conf = "high" if via in ("cloud", "hint", "hostname") else "low" if unplaced or via in ("anycast", "edge", "traceroute", "registry") else "medium"
    return {"value": {"via": via, "at": at, "pop": use_pop, "anycast": anycast, "edge": edge, "unplaced": unplaced,
                      "ping_bad": ping_bad, "coarse": unplaced or g.get("loc_src") == "registry"},
            "confidence": conf, "how": how}
