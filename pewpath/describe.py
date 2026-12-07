"""describe_ip: what an address probably is, from the evidence you hand in. Pure: no I/O, no state.

Every fact is `{"value": ..., "confidence": "high"|"medium"|"low", "how": [short evidence strings]}`, and a fact is
absent when there is no evidence for it. Nothing is invented, and nothing is more precise than its evidence:

  network     the ASN and registry name you gave
  provider    the operating company or brand: published ranges, then the origin ASN, the registry name, reverse DNS
  cloud       provider, service and region from published cloud/CDN ranges
  exchange    the exchange whose peering LAN holds the address (exact); or, from two ASNs, a weak guess
  anonymizer  Tor exit or relay, VPN or proxy, from published lists you pass in; 'hosting' (a datacenter address) from the
              provider table is weak evidence and says nothing about use
  reputation  the blocklists that list the address: 'listed' is not 'malicious' (false positives, shared and stale entries)
  network_type residential | mobile | datacenter | other, with `detail`; an access ISP alone is only a weak 'residential'
  place       from the router name, an exchange, a cloud region, a hint or GeoIP, with `geo_conf` semantics
  datacenter  candidate facilities of the provider's ASNs, consistent with the place and the round-trip bound

GeoIP is a weak hint (often stale, IPv4 space is resold) and a round-trip time only bounds distance from where it was
measured, so neither alone makes a candidate list "the" answer.
"""
import ipaddress

from . import datasets, geohint, iplist, placement
from . import hints as hints_mod
from .hops import drop_impossible_geo, refine_hop_geo

FIBER_KM_PER_MS = 200   # one way, per ms of round trip / 2
RTT_SLACK_KM = 100
NEAR_KM = 150           # candidates within this of a confident place (or its radius)
WEAK_KM = 300           # ... of a plain GeoIP hint, which may be off by about this much
MAX_CANDIDATES = 10
_RANK = {"low": 0, "medium": 1, "high": 2}
_GEO_HOW = {"geoip": "GeoIP fix (a hint: may be stale or the registrant's address)", "ix": "address is on an exchange peering LAN",
            "rtt": "round-trip times rule out the GeoIP fix"}


def _fact(value, confidence, *how):
    return {"value": value, "confidence": confidence, "how": [h for h in how if h]}


def _bundle(data):
    if data is None:
        return datasets.Bundle()
    if isinstance(data, datasets.Bundle):
        return data
    return datasets.Bundle(**{k: data.get(k) for k in ("facilities", "exchanges", "cloud") if data.get(k) is not None})


def _cloud_match(ip, ranges):
    best = None
    for r in ranges:
        info = r.lookup(ip)
        if info and (best is None or int(info["prefix"].split("/")[1]) > int(best["prefix"].split("/")[1])):
            best = info
    return best


def _provider(ip, asn, name, as_name, cloud, h):
    cands = []   # (value, rank, confidence, how)
    if cloud:
        pn = h.provider_clouds.get(cloud["provider"], cloud["provider"])
        cands.append((pn, 3, "high", f"{cloud['prefix']} is in {pn}'s published ranges"))
    if asn in h.provider_asns:
        cands.append((h.provider_asns[asn], 2, "high", f"AS{asn} is {h.provider_asns[asn]}'s network"))
    if as_name:
        for rx, pn in h.provider_names:
            if rx.search(as_name):
                cands.append((pn, 1, "medium", f"registry name {as_name}"))
                break
    if name:
        for rx, pn in h.provider_hosts:
            if rx.search(name):
                cands.append((pn, 0, "medium", f"reverse DNS {name}"))
                break
    if not cands:
        return None
    cands.sort(key=lambda c: -c[1])
    value, _, conf, _ = cands[0]
    agree = [c[3] for c in cands if c[0] == value]
    other = [c for c in cands if c[0] != value]
    how = list(agree)
    if len(agree) > 1:
        conf = "high"
    if other:
        conf = "medium" if conf == "high" and cands[0][1] < 3 else conf
        how += [f"but {c[3]} says {c[0]}" for c in other]
    return _fact(value, conf, *how)


def _hint_prefix(ip, h):
    a, best = ipaddress.ip_address(ip), None
    for cidr, place, label in h.prefixes:
        try:
            net = ipaddress.ip_network(cidr, strict=False)
        except ValueError:
            continue
        if a.version == net.version and a in net and (best is None or net.prefixlen > best[0].prefixlen):
            best = (net, place, label)
    return best


def describe_ip(ip, *, asn=None, geo=None, name=None, rtt=None, data=None, hints=None,
                as_name=None, prev_asn=None, origin=None, now=None):
    """Probable facts about one address, as a dict of facts (see the module docstring); `{}` for a bad address.

    asn / as_name   origin ASN and the registry's name for it (e.g. "AMAZON-02"), if you have them
    geo             your GeoIP fix: {lat, lon, radius, cc, city, geo_votes?, asn?}; treated as a weak hint
    name            reverse DNS, if any
    rtt, origin     round-trip time in ms and (lat, lon) of where it was measured: bounds distance, never places
    prev_asn        the network before this one on a path: lets two ASNs suggest a shared exchange
    data            a datasets.Bundle (or dict with facilities / exchanges / cloud); parts you omit are skipped
    hints           a pewpath.Hints (default: the packaged one)
    now             epoch seconds: lets facts say how old a list was when you fetched it (`how`: 'fetched 2h ago')
    """
    try:
        ipaddress.ip_address(ip)
    except ValueError:
        return {}
    h = hints or hints_mod.default()
    data = _bundle(data)
    out = {}
    if asn or as_name:
        out["network"] = _fact({k: v for k, v in (("asn", asn), ("name", as_name)) if v}, "high", "given by the caller")

    cloud = _cloud_match(ip, data.cloud)
    if cloud:
        pn = h.provider_clouds.get(cloud["provider"], cloud["provider"])
        val = {k: cloud[k] for k in ("provider", "service", "region", "cdn") if cloud.get(k)}
        val["provider_name"] = pn
        out["cloud"] = _fact(val, "high", f"{cloud['prefix']} is in {pn}'s published ranges"
                             + (f" ({cloud['service']} {cloud['region']})".replace("  ", " ") if cloud.get("region") else ""),
                             "a CDN range: the edge nearest the client, not a fixed place" if cloud.get("cdn") else "")

    ex_hit = data.exchanges.at(ip) if data.exchanges else None
    if ex_hit:
        member = data.exchanges.port_asn(ip)
        out["exchange"] = _fact({"name": ex_hit.name, "city": ex_hit.city, "cc": ex_hit.cc, "member_asn": member}, "high",
                                "address is inside an exchange peering LAN: a member's router port",
                                f"PeeringDB lists it as AS{member}'s port" if member else "")
    elif data.exchanges and asn and prev_asn and asn != prev_asn:
        shared = sorted(data.exchanges.names_of_asn(asn) & data.exchanges.names_of_asn(prev_asn))
        if shared:
            out["exchange"] = _fact(shared, "low", f"AS{prev_asn} and AS{asn} are both members",
                                    "a guess: they may peer privately or elsewhere")

    prov = _provider(ip, asn, name, as_name, cloud, h)
    if prov:
        out["provider"] = prov
    anon = iplist.matches(data.lists, ip, iplist.ANON_KINDS)
    fact = _anonymizer(anon, prov, h, now)
    if fact:
        out["anonymizer"] = fact
    listed = iplist.matches(data.lists, ip, (iplist.BLOCKLIST,))
    if listed:
        def line(li):
            t = iplist.age(li.fetched_at, now)
            return f"on {li.name}" + (f" (level {li.level})" if li.level else "") + (f", list fetched {t} ago" if t else "")
        out["reputation"] = _fact([{"name": li.name, "level": li.level, "kind": li.kind} for li in listed], "medium",
                                  *(line(li) for li in listed),
                                  "listed is not malicious: blocklists have false positives, shared addresses and stale entries")
    nt = _network_type(asn, as_name, name, cloud, prov, anon, h, data)
    if nt:
        out["network_type"] = nt

    # ---- place: the same inference as a traceroute hop, plus the evidence that only a single address has
    hop = {"ip": ip, "name": name or "", "asn": asn, "geo": dict(geo or {})}
    if rtt is not None:
        hop["rtt"] = rtt
    hint = _hint_prefix(ip, h)
    if hint:
        hop["geo"] = dict(hint[1], radius=50, loc_src="hint")
        hop["geo_src"] = "hint"
    elif cloud and cloud.get("place"):
        hop["geo"] = dict(cloud["place"], radius=50, loc_src="cloud")
    elif ex_hit:
        hop["ix"] = {"city": ex_hit.city, "country": ex_hit.cc}
    if origin:
        hop["home"] = [origin[1], origin[0]]
    refine_hop_geo(hop, h)
    hop.pop("home", None)
    if origin and rtt is not None and (hop["geo"] or {}).get("lat") is not None:
        drop_impossible_geo([hop], origin=origin)
    g = hop.get("geo") or {}
    if g.get("lat") is not None and not hop.get("geo_rejected"):
        src = hop.get("geo_src") or "geoip"
        how = _GEO_HOW.get(src) or ("published cloud range region" if g.get("loc_src") == "cloud" else
                                    ("your hint for this prefix" if src == "hint" else src))
        if geohint.is_coarse(g):
            out["place"] = _fact({"cc": g.get("cc", "")}, "low", "GeoIP knows only the country") if g.get("cc") else None
            if out["place"] is None:
                del out["place"]
        else:
            conf = hop.get("geo_conf", "low")
            out["place"] = _fact({"city": g.get("city", ""), "cc": g.get("cc", ""), "lat": g["lat"], "lon": g["lon"],
                                  "radius": g.get("radius")}, conf, how,
                                 "plain GeoIP of a router is often wrong; treat as a hint" if conf == "low" else "")

    # ---- datacenter: candidates, never a single claim
    dc = _datacenter(data.facilities, asn, h, out.get("place"), g, rtt, origin)
    if dc:
        out["datacenter"] = dc
    return out


def _datacenter(fac, asn, h, place, geo, rtt, origin):
    if not fac or not asn:
        return None
    if asn in h.own_datacenter_asns:
        return None   # these networks run their own buildings: a PeeringDB facility near them is a guess about someone else's
    pname = h.provider_asns.get(asn)
    asns = sorted({a for a, n in h.provider_asns.items() if n == pname} | {asn}) if pname else [asn]
    pool = {f.id: f for a in asns for f in fac.by_asn(a)}
    if not pool:
        return None
    how = [f"{len(pool)} facilities where {pname or 'AS' + str(asn)} (" + ", ".join(f"AS{a}" for a in asns) + ") is present in PeeringDB"]
    ref, radius, conf = None, None, "low"
    if place and place["value"].get("lat") is not None:
        ref = (place["value"]["lat"], place["value"]["lon"])
        confident = place["confidence"] in ("high", "medium")
        radius = max(NEAR_KM if confident else WEAK_KM, place["value"].get("radius") or 0)
        conf = "medium" if confident else "low"
        how.append(f"within {radius:.0f} km of the place" + ("" if confident else " (a weak GeoIP hint)"))
    bound = None
    if origin and rtt is not None:
        bound = rtt / 2 * FIBER_KM_PER_MS + RTT_SLACK_KM
        how.append(f"within {bound:.0f} km of where the {rtt:g} ms round trip was measured")
    if ref is None and bound is None:
        return None   # every facility of a big provider is no information
    keep = []
    for f in pool.values():
        d_ref = geohint.distance_km(ref[0], ref[1], f.lat, f.lon) if ref else None
        if ref and d_ref > radius:
            continue
        if bound is not None and geohint.distance_km(origin[0], origin[1], f.lat, f.lon) > bound:
            continue
        keep.append((d_ref if ref else geohint.distance_km(origin[0], origin[1], f.lat, f.lon), f.name, f))
    if not keep:
        return None
    keep.sort(key=lambda t: t[:2])
    cands = [{"name": f.name, "city": f.city, "cc": f.cc, "lat": f.lat, "lon": f.lon, "url": f.url, "km": round(d)}
             for d, _, f in keep[:MAX_CANDIDATES]]
    if len(keep) > 3:
        conf = "low"
    if len(keep) > MAX_CANDIDATES:
        how.append(f"{len(keep)} candidates, nearest {MAX_CANDIDATES} shown")
    how.append("presence in a facility is not proof the address is there")
    return _fact(cands, conf, *how)


def _provider_kind(prov, h):
    return h.provider_kinds.get(prov["value"]) if prov else None


def _anonymizer(matched, prov, h, now):
    if matched:
        top = matched[0]
        tor = top.kind.startswith("tor-")
        val = {"kind": top.kind}
        if not tor:
            val["name"] = top.name
        how = [f"{li.name} lists this address" + (f", fetched {iplist.age(li.fetched_at, now)} ago" if iplist.age(li.fetched_at, now) else "")
               for li in matched]
        return _fact(val, "high" if tor else "medium", *how)
    if _provider_kind(prov, h) == "hosting":
        return _fact({"kind": "hosting"}, "low", f"datacenter address: {prov['value']} is a hosting provider",
                     "says nothing about whether it is a VPN or proxy")
    return None


def _network_type(asn, as_name, name, cloud, prov, anon, h, data):
    """residential | mobile | datacenter | other, strongest evidence first; see the module docstring for the limits."""
    def fact(value, conf, detail, *how):
        f = _fact(value, conf, *how)
        if detail:
            f["detail"] = detail
        return f
    net = data.networks.get(asn) if data.networks and asn else None
    info = net.info_type if net else ""
    ptr_mobile = name and any(rx.search(name) for rx in h.ptr["mobile"])
    ptr_res = name and any(rx.search(name) for rx in h.ptr["residential"])
    # a name that embeds the address is only a guess at a consumer pool: a known provider or a CDN / edge / anycast network
    # (cdn-185-199-108-153.github.com on Fastly) names its servers that way too
    content = bool(prov) or asn in h.own_datacenter_asns or asn in h.edge_asns or asn in placement.EDGE_ASNS or placement.anycast_asn(asn, h)
    ptr_oct = (name and any(rx.search(name) for rx in h.ptr["octets"]) and not content
               and not any(rx.search(name) for rx, _ in h.provider_hosts))
    mobile_asn = asn in h.mobile_asns or (as_name and any(rx.search(as_name) for rx in h.mobile_names))
    kind = _provider_kind(prov, h)
    if anon:
        li = anon[0]
        return fact("datacenter", "high" if li.kind.startswith("tor-") else "medium", "anonymizer",
                    f"listed as {li.kind} ({li.name}): not a home connection even if the network is an access ISP")
    if cloud:
        return fact("datacenter", "high", "cdn" if cloud.get("cdn") else "cloud", "inside a published cloud/CDN range")
    if kind == "hosting":
        return fact("datacenter", "medium", "hosting", f"{prov['value']} is a hosting provider")
    if mobile_asn or ptr_mobile:
        why = ["mobile carrier network" if mobile_asn else "", "reverse DNS looks like a mobile pool" if ptr_mobile else ""]
        return fact("mobile", "medium", "mobile carrier", *why, "mobile addresses are shared and rotate quickly")
    if info == "Content":
        return fact("datacenter", "low", "content network", "PeeringDB lists the network as Content")
    if ptr_res:
        return fact("residential", "medium", "access", "reverse DNS looks like a consumer access pool (dynamic, dhcp, dsl, cable...)",
                    "business lines use such names too")
    if info == "Cable/DSL/ISP":
        return fact("residential", "low", "residential or business access", "PeeringDB lists the network as Cable/DSL/ISP",
                    "access networks carry both home and business lines")
    other = {"Enterprise": "business", "Educational/Research": "education", "NSP": "backbone", "Non-Profit": "non-profit",
             "Government": "government", "Network Services": "backbone", "Route Server": "backbone"}.get(info)
    if other:
        return fact("other", "low", other, f"PeeringDB lists the network as {info}")
    if kind == "transit":
        return fact("other", "low", "backbone", f"{prov['value']} is a transit carrier")
    if ptr_oct:
        return fact("residential", "low", "residential or business access", "reverse DNS embeds the address, as consumer pools often do",
                    "cloud and hosting hosts do this too")
    return None
