"""One placement function for any address. Pure: nothing is fetched, nothing passed in is changed.

A remote host and a router on a traceroute are the same thing here: an address plus whatever is known about it.
`place` takes that evidence and returns one fact, `{"value": {...}, "confidence", "how"}`. `place_path` does the
same for every hop of a traceroute and then applies the checks that need the neighbours.

evidence keys (all optional; a missing one is skipped):
  geo      the GeoIP or hint record: {lat, lon, radius, city, cc, loc_src, anycast, cdn, edge, geo_votes, asn}
  asn      origin ASN of the address
  name     its reverse-DNS name
  ix       {name, city, country} when the address is on an exchange's peering LAN
  rtt      a round trip to it in ms (a ping, or the reply time of the hop)
  home     [lon, lat] of the machine that measured `rtt`, only when it is really known
  route    [lon, lat] of the best-placed hop before it on our own traceroute
  ip       the address, for `sites` hints that cover a prefix; prev: the previous placed hop (place_path sets it; place uses route)
  pops     {provider: {lat, lon, ...}} of the CDN PoPs that serve the caller; pop_asn: {asn: provider}

The order of evidence, strongest first:
  1. a hint or a published cloud range that the record already carries (geo["loc_src"])
  2. the exchange whose peering LAN holds the address
  3. a site, airport or city code in its name
  4. the one site of a single-site network (hints), when GeoIP has no city
  5. the nearest of a network's candidate cities from a `sites` hint (it outranks every GeoIP fix, but not a hint or
     cloud range the record carries); with no candidate in ping range, the previous hop, else unplaced
  6. anycast or CDN edge: no place of its own; the PoP that serves the caller when that is known
  7. the best-placed hop before it, when the GeoIP answer is vague or ruled out
  8. GeoIP at city level, at low confidence unless a name or several databases confirm it
  9. unplaced
Two checks apply throughout: a round trip too short for the distance removes a place, and a database's shrug
(0,0, a country centroid, Kansas City or mid-US for a big provider, a big provider's headquarters city from an `hq`
hint) is never a place.

value keys:
  via        "hint" | "cloud" | "ix" | "name" | "asn" | "pop" | "anycast" | "edge" | "traceroute" | "geoip" | "unplaced",
             or another loc_src the record carries (asn, registry)
  at         [lon, lat] to draw it at, or None
  city, cc   of that place when known; cc alone when only the country is known
  pop        the PoP dict when via is "pop"
  anycast    the address has no single place; edge: a CDN box near the caller
  unplaced   nothing supports a place: do not draw it
  ping_bad   a round trip ruled out the place the evidence pointed to
  coarse     a guess: unplaced, or placed only by registry address
  approx     [lon, lat] of the vague or rejected point, for a caller that shows unplaced addresses on request
  rejected   the geo record that was not used, when one was thrown out
  rule       the name rule that matched when via is "name" ("IATA code", "CLLI code", "hint: ..."), else None
  probable   the place is only the probable metro area of an unannounced address (a site rule's choice): radius_km
             says how far from the point it may be. Never a precise city
  radius_km  the metro scale of a probable place, else None
"""
import copy

from . import geohint, placement
from . import hints as _hints
from . import hops as _hops

_NOT_CHOSEN = (None, "geoip", "kansas", "null", "rtt", "hq")
_SHRUG = {"kansas": "GeoIP default (Kansas / mid-US) ignored", "null": "GeoIP 0,0 ignored",
          "hq": "GeoIP fix is the provider's headquarters, a default: ignored"}


def place(evidence, hints=None):
    """Placement fact for one address from all the evidence at once. See the module docstring for keys."""
    return _place(evidence or {}, hints or _hints.default())[0]


def _fact(via, at, conf, how, **more):
    v = {"via": via, "at": at, "city": None, "cc": None, "pop": None, "anycast": False, "edge": False,
         "unplaced": at is None and via == "unplaced", "ping_bad": False, "coarse": via == "unplaced",
         "approx": None, "rejected": None, "rule": None, "probable": False, "radius_km": None}
    v.update(more)
    return {"value": v, "confidence": conf, "how": how}


def _place(e, h):
    """(fact, hop): the fact, and the refined hop dict (geo, geo_src, geo_conf) the hop functions understand."""
    g0 = dict(e["geo"]) if e.get("geo") else None
    if placement.anycast_asn(e.get("asn"), h) and (g0 or {}).get("loc_src") not in _hops.TRUSTED_SRC and not (g0 or {}).get("anycast"):
        g0 = dict(g0 or {}, anycast=True)   # anycast by its network: an exchange or a name still places it, as for a flagged record
    hop = {"name": e.get("name") or None, "asn": e.get("asn"), "geo": g0, "ip": e.get("ip"), "home": e.get("home"), "rtt": e.get("rtt")}
    if e.get("ix"):
        hop["ix"] = e["ix"]
    _hops.refine_hop_geo(hop, h)   # exchange, name, Kansas and 0,0 rules; sets geo_src and geo_conf
    hop.pop("home", None), hop.pop("rtt", None)   # only the headquarters rule needed them
    src, g, rejected = hop.get("geo_src"), hop.get("geo"), hop.get("geo_rejected")
    home, rtt, route = e.get("home"), e.get("rtt"), e.get("route")

    chosen = None   # (via, [lon, lat], city, cc, confidence, sentence, rule)
    if src not in _NOT_CHOSEN:   # the exchange or the name chose the place
        if src == "ix":
            chosen = ("ix", [g["lon"], g["lat"]], g.get("city"), g.get("cc"), "high",
                      f"IX: {(e.get('ix') or {}).get('name') or 'peering LAN'}", None)
        else:
            chosen = ("name", [g["lon"], g["lat"]], g.get("city"), g.get("cc"), "high", f"name: {g.get('city')} ({src})", src)
    else:
        site = h.asn_places.get(e.get("asn"))
        if site and geohint.is_coarse(g) and (g or {}).get("loc_src") in (None, "country", "edge"):
            chosen = ("asn", [site["lon"], site["lat"]], site.get("city"), site.get("cc"), site.get("confidence", "medium"),
                      site.get("note", "network's only site (hints)"), None)
    if not chosen:
        chosen = _from_sites(e, g, h, home, rtt)
        if chosen and chosen[0] == "nosite":   # no listed site is within ping range: the registry address is no fallback
            said = chosen[5]
            prev = e.get("prev") or e.get("route")
            if prev:
                return _fact("traceroute", list(prev), "low", [said, "placed at best prior hop"]), hop
            return _fact("unplaced", None, "low", [said, "country only: not drawn"], cc=(g or {}).get("cc"), coarse=True), hop
    if chosen:
        via, at, city, cc, conf, said, rule, *more = chosen
        extra = more[0] if more else {}
        radius = g.get("radius") if g and via != "asn" else extra.get("radius_km", 100)
        if not (home and placement.ping_rules_out(home, at, rtt, radius)):
            return _fact(via, at, conf, [said], city=city, cc=cc, rule=rule, **extra), hop
        how = [said, f"{rtt:g} ms ping rules that out"]
        gone = g if via != "asn" else dict(g or {}, lat=at[1], lon=at[0], city=city, cc=cc)
        if route:
            return _fact("traceroute", list(route), "low", how + ["placed at best prior hop"],
                         ping_bad=True, approx=at, rejected=gone), hop
        return _fact("unplaced", None, "low", how, ping_bad=True, approx=at, rejected=gone), hop

    # nothing chose a place by itself: the record's own source, anycast and edge, the traceroute, then plain GeoIP
    rec = g or (dict(rejected, lat=None, lon=None) if rejected else {})   # a thrown-out fix keeps its flags, not its point
    if not g and src == "hq" and rec.get("loc_src") == "geoip":
        rec = {k: v for k, v in rec.items() if k != "loc_src"}   # plain GeoIP that was refused no longer counts as a source
    f = placement.place_host(rec, e.get("asn"), pops=e.get("pops"), pop_asn=e.get("pop_asn"), route=route, rtt=rtt, home=home, hints=h)
    v = f["value"]
    at = None if v["unplaced"] else v["at"]
    via = "unplaced" if v["unplaced"] else v["via"]
    how = [x for x in f["how"] if not x.startswith("record placed by") and not x.startswith("country only")]
    conf = f["confidence"]
    rule = None
    if via == "hostname":   # the record says a name placed it: the same answer as a name that places it here
        via, rule = "name", rec.get("loc_how") or None
    if via == "geoip":
        conf = hop.get("geo_conf") or "low"   # plain GeoIP is a weak hint unless a name or several databases confirm it
    first = _said("geoip" if v["ping_bad"] and via == "unplaced" else via, rec,
                 "low" if hop.get("geo_notes") else conf)   # a ruled-out fix is still named; one trusted vote is not "other databases"
    if first:
        how.insert(0, first)
    if not how:
        how.append(f"record placed by {via}")   # a record source nothing here names: still say who placed it
    if via == "geoip" and conf == "medium" and hop.get("geo_notes"):
        how.extend(hop["geo_notes"])   # which weighted source decided, and what it outweighed
    if src in _SHRUG:
        how.append(_SHRUG[src])
    if v["ping_bad"]:
        rejected = g
    if (at is not None and via not in ("pop", "traceroute") and not v["ping_bad"] and home
            and placement.ping_rules_out(home, at, rtt, rec.get("radius"))):
        # whoever placed the record (a cloud range, a hint, a name, a registry), the round trip still bounds it
        how = [first or (how[0] if how else f"record placed by {via}"), f"{rtt:g} ms ping rules that out"]
        if route:
            return _fact("traceroute", list(route), "low", how + ["placed at best prior hop"], ping_bad=True, approx=at, rejected=g), hop
        return _fact("unplaced", None, "low", how, ping_bad=True, approx=at, rejected=g), hop
    here = at is not None and g and at == [g.get("lon"), g.get("lat")]
    pop = v["pop"]
    approx = v["at"] if v["unplaced"] and v["at"] else [rejected["lon"], rejected["lat"]] if rejected and rejected.get("lat") is not None else None
    return _fact(via, at, conf, how,
                 city=(pop or {}).get("city") if via == "pop" else g.get("city") if here else None,
                 cc=(g or rejected or {}).get("cc") if via != "pop" and via != "traceroute" else None,
                 pop=pop, anycast=v["anycast"], edge=v["edge"], unplaced=v["unplaced"], ping_bad=v["ping_bad"],
                 coarse=v["coarse"], approx=approx, rejected=rejected, rule=rule), hop


METRO_RTT_MS = 12   # up to this round trip from home, a hop of a network with a site in the home metro is taken to be there
STRETCH = 1.5       # a farther site needs a round trip this many times its straight-line fibre floor: real paths are not straight


def _from_sites(e, g, h, home, rtt):
    """A network the hints list candidate cities for (a `sites` rule): None when no rule applies, else a choice tuple.

    The rule says GeoIP is no guide for this network (a registry address, or an HQ), so it outranks every GeoIP
    fix, trusted votes included; only a hint or a cloud range that placed the record, a name and an exchange beat
    it. Candidates a round trip from `home` cannot physically reach (no slack: a candidate is a known
    city) are dropped. A candidate stands for its metro area (`metro_km` around its centre): a GeoIP fix inside it
    agrees with the site, and the hop is put at the site, labelled with the metro's city. Otherwise a hop a few ms
    from `home` (METRO_RTT_MS) is in the home metro when that is a candidate and a firm hop (a name, an exchange) has not left it, and a
    farther site is chosen only when the round trip needs it (STRETCH times its straight-line floor), and a hop is
    not put nearer `home` than the previous placed hop was (no step back along the path). Of what is left the site nearest
    the previous placed hop (`prev`, or `route`) wins, else the one nearest `home`. When no candidate is within
    ping range, or there is no path context to choose by, the answer is "nosite": the caller falls back to the
    previous hop or to unplaced."""
    rule = h.sites_for(e.get("asn"), e.get("ip"))
    if not rule or (g or {}).get("loc_src") in _hops.TRUSTED_SRC:
        return None
    nosite = ("nosite", None, None, None, "low", f"{rule['note']}: no known site within ping range", None)
    prev = e.get("prev") or e.get("route")
    anchor, label = (prev, "previous hop") if prev else (home, "home")
    if not anchor:
        return ("nosite", None, None, None, "low", f"{rule['note']}: no path to choose a site by", None)
    fits = [p for p in rule["places"] if not (home and placement.ping_rules_out(home, [p["lon"], p["lat"]], rtt, 0, slack=0))]
    if not fits:
        return nosite

    def dist(a, p):
        return placement.distance_km(a, [p["lon"], p["lat"]])
    if not e.get("asn"):
        # An unannounced address (some of Bell's ARIN blocks): its GeoIP is where the block is registered, not where the
        # router is. It follows the stretch (the metro the path is already in, else the home metro) and never leads it out;
        # only a firm hop or an announced router with a clear reply time moves the path farther.
        def probable(p):
            return ("asn", [p["lon"], p["lat"]], p["city"], p["cc"], "low",
                    f"{rule['note']}: probable {p['city']} metro area (unannounced address), not a precise location", None,
                    {"probable": True, "radius_km": p["metro_km"]})
        stay = [p for p in fits if prev and dist(prev, p) <= p["metro_km"]]
        if stay:
            return probable(min(stay, key=lambda p: dist(prev, p)))
        homes = [p for p in fits if home and dist(home, p) <= p["metro_km"]]
        if homes:
            return probable(min(homes, key=lambda p: dist(home, p)))
    if e.get("site_force"):   # place_path found no clear step farther out for this hop: it stays where the stretch is
        held = [p for p in rule["places"] if dist(e["site_force"], p) <= p["metro_km"]]
        if held:
            at = min(held, key=lambda p: dist(e["site_force"], p))
            return ("asn", [at["lon"], at["lat"]], at["city"], at["cc"], "low",
                    f"{rule['note']}: with the stretch at {at['city']} (no clear step farther out)", None)
    if home and rtt is not None:
        near = [p for p in fits if dist(home, p) <= p["metro_km"]]
        far = [p for p in fits if dist(home, p) > p["metro_km"]]
        # a previous hop that a site rule itself guessed, or fell back to, is no evidence the path left the metro:
        # one slow reply (a router answering ICMP late) must not drag every later quick hop out to Montreal
        firm = e.get("prev_via") not in (None, "asn", "traceroute")
        left = firm and near and placement.distance_km(home, prev) > max(p["metro_km"] for p in near)   # the path is already out
        if near and rtt <= METRO_RTT_MS and not left:
            fits = near   # the home metro explains the round trip: it is the default
        else:
            reach = [p for p in far if rtt >= STRETCH * 2 * dist(home, p) / placement.KM_PER_MS_ONE_WAY]
            fits = reach or far or fits
        if prev and firm:   # the path only moves outward from home
            floor = placement.distance_km(home, prev) - 100
            fits = [p for p in fits if dist(home, p) >= floor] or fits
    if g and g.get("lat") is not None and (g.get("radius") or 0) < 500:   # a fix in a candidate's metro agrees with it
        fix = [g["lon"], g["lat"]]
        inside = [p for p in fits if dist(fix, p) <= p["metro_km"]]
        if inside:
            at = min(inside, key=lambda p: dist(fix, p))
            return ("asn", [at["lon"], at["lat"]], at["city"], at["cc"], "medium",
                    f"{rule['note']}: GeoIP fix in the {at['city']} metro agrees with a listed site", None)
    best = min(fits, key=lambda p: dist(anchor, p))
    return ("asn", [best["lon"], best["lat"]], best["city"], best["cc"], "low",
            f"{rule['note']}: nearest of {len(rule['places'])} sites to {label} ({best['city']})", None)


def _said(via, g, conf):
    """The short label for a place the record itself carries, for plain GeoIP, or for no place. Written once, here;
    a panel shows it as it is, so it is a few words, not a sentence."""
    where = g.get("city") or g.get("cc") or "?"
    if via == "cloud":
        c = g.get("cloud") or {}
        named = " ".join(str(x) for x in (c.get("provider"), c.get("region")) if x)
        return f"{named or 'cloud region'} (published ranges)"
    if via == "hint":
        return "hints file"
    if via == "name":
        return f"name: {where}" + (f" ({g['loc_how']})" if g.get("loc_how") else "")
    if via == "registry":
        return f"registry address: {where} (rough)"
    if via == "asn":
        return "network's only site (hints)"
    if via == "geoip":
        radius = f" ±{g['radius']} km" if g.get("radius") else ""
        backed = {"high": ", matches name", "medium": ", matches other databases"}.get(conf, "")
        return f"GeoIP: {where}{radius}{backed}"
    if via == "unplaced":
        return f"country only ({g['cc']})" if g.get("cc") else "no location data"
    return None


def place_path(hops, home=None, hints=None):
    """Place every hop of one traceroute. Returns {"hops": [...], "path": {...} or None}; `hops` is not changed.

    Each returned hop is a copy with `place` (the fact `place` returns for it) and the `geo`, `geo_src` and
    `geo_conf` the hop functions use. `path` is what `placed_path` returns: the map points, the hops at each (each
    summary also carries the fact's `how`), and how many hops follow the last placed one.

    A hop is placed exactly as `place` would place a host with the same evidence. Then the checks that need the
    rest of the path run: two hops cannot be further apart than their reply times allow, and a low-confidence hop
    is raised when a better-placed hop of the same network is near. A place an earlier run rejected is judged
    again from the original record. A hop's reply time counts as the least of its own and every later hop's: a slow
    reply is no distance. home: [lon, lat] of the machine that ran the trace, when really known."""
    h = hints or _hints.default()
    out, records = _place_hops(hops, home, h, {})
    forced = _unclear_steps(out, hops, home, h)
    if forced:   # a farther site after a middle step that is not clear: place the stretch again without inventing the step
        out, records = _place_hops(hops, home, h, forced)
    path = _hops.placed_path(out, h, origin=(home[1], home[0]) if home else None)
    return _finish(out, records, path)


def _rule_hop(c, h):
    v = c["place"]["value"]
    return v["via"] == "asn" and v["at"] is not None and c.get("geo", {}).get("loc_src") == "asn" and h.sites_for(c.get("asn"), c.get("ip"))


def _unclear_steps(out, hops, home, h):
    """{hop index: [lon, lat] to stay at, or the far site}: a site rule's hops placed at a middle metro (Montreal) before a
    firmly evidenced farther site (a name's Ashburn). The step is kept only when it is clear: two or more such hops, the
    reply time well past the home-metro bound, and the far site's own floor met. Otherwise the middle hops go straight to
    the far site if their reply time allows it, else stay where the stretch already was."""
    if not home:
        return {}
    eff = _effective_rtts(hops)
    forced = {}
    for j, c in enumerate(out):
        v = c["place"]["value"]
        if v["via"] not in ("name", "ix") or v["at"] is None or eff[j] is None:
            continue
        rule = h.sites_for(c.get("asn"), c.get("ip"))
        far = rule and next((p for p in rule["places"] if placement.distance_km(v["at"], [p["lon"], p["lat"]]) <= p["metro_km"]), None)
        if not far or placement.distance_km(home, [far["lon"], far["lat"]]) <= far["metro_km"]:
            continue
        group, metro = [], max(p["metro_km"] for p in rule["places"])
        for i in range(j - 1, -1, -1):
            r = out[i]
            if not _rule_hop(r, h) or h.sites_for(r.get("asn"), r.get("ip")) is not rule:
                continue   # another network's hop in between is neither evidence for the step nor against it
            at = r["place"]["value"]["at"]
            if placement.distance_km(home, at) <= metro or placement.distance_km(at, [far["lon"], far["lat"]]) <= far["metro_km"]:
                break   # the home metro, or the far site itself: the group of middle hops ends here
            group.append(i)
        if not group:
            continue
        group.reverse()
        floor_far = STRETCH * 2 * placement.distance_km(home, [far["lon"], far["lat"]]) / placement.KM_PER_MS_ONE_WAY
        clear = (len(group) >= 2 and all(eff[i] is not None and eff[i] >= METRO_RTT_MS * 1.25 for i in group)
                 and eff[j] >= floor_far)
        if clear:
            continue
        before = next((out[i]["place"]["value"]["at"] for i in range(group[0] - 1, -1, -1) if out[i]["place"]["value"]["at"]), None)
        for i in group:
            if eff[i] is not None and eff[i] >= floor_far:
                forced[i] = [far["lon"], far["lat"]]
            elif before:
                forced[i] = before
    return forced


def _effective_rtts(hops):
    # a router cannot be farther than a later hop that answers sooner: a slow reply (ICMP rate limiting, a busy control
    # plane) is an upper bound, not a position. Each hop is judged by the least of its own and every later reply time.
    effective, soonest = [None] * len(hops), None
    for i in range(len(hops) - 1, -1, -1):
        r = hops[i].get("rtt")
        if isinstance(r, (int, float)) and not isinstance(r, bool):
            soonest = r if soonest is None else min(soonest, r)
            effective[i] = soonest
    return effective


def _place_hops(hops, home, h, forced):
    out, records = [], []
    effective = _effective_rtts(hops)
    for i, given in enumerate(hops):
        c = copy.deepcopy(given)
        if c.get("geo_rejected") and not c.get("geo"):   # an earlier verdict is not evidence: start from the record
            c["geo"] = c.pop("geo_rejected")
            c.pop("geo_src", None)
        records.append(copy.deepcopy(c.get("geo")))   # what a later run must start from if this one rejects the place
        if c.get("geo_src") in _NOT_CHOSEN:
            c.pop("geo_src", None)
        c.pop("geo_conf", None)
        c.pop("place", None)
        ev = {k: c.get(k) for k in ("geo", "asn", "name", "ix", "rtt", "ip")}
        ev["rtt"] = effective[i] if effective[i] is not None else ev["rtt"]
        ev["site_force"] = forced.get(i)
        ev["home"] = home
        last = next((x["place"]["value"] for x in reversed(out) if x["place"]["value"]["at"]), None)
        ev["prev"] = last["at"] if last else None
        ev["prev_via"] = last["via"] if last else None
        # a name that places the hop today is judged again (an earlier run may have put it elsewhere), not trusted as saved
        renamed = False
        if c.get("geo_src") and c["geo_src"] != "ix" and c.get("name") and c.get("geo") and c["geo"].get("lat") is not None:
            now = _place({"name": c["name"], "asn": c.get("asn"), "geo": None}, h)[0]["value"]
            renamed = (now["via"] == "name" and now["at"] is not None
                       and geohint.distance_km(now["at"][1], now["at"][0], c["geo"]["lat"], c["geo"]["lon"]) > 50)   # it moved
        if renamed:
            ev["geo"] = None   # the saved place came from the name, so the name decides again; it is not GeoIP evidence
        saved = c.get("geo") or {}
        # a name or an exchange chose this place in an earlier run and the first record is gone
        if c.get("geo_src") and not renamed and saved.get("lat") is not None and saved.get("lon") is not None:
            fact = _fact("ix" if c["geo_src"] == "ix" else "name", [c["geo"]["lon"], c["geo"]["lat"]], "high",
                         [f"IX: {(c.get('ix') or {}).get('name') or 'peering LAN'}" if c["geo_src"] == "ix"
                           else f"name: {c['geo'].get('city') or '?'} ({c['geo_src']})"], city=c["geo"].get("city"), cc=c["geo"].get("cc"),
                         rule=None if c["geo_src"] == "ix" else c["geo_src"])
        else:
            fact, hop = _place(ev, h)
            for k in ("geo", "geo_src", "geo_conf", "geo_rejected"):
                c.pop(k, None)
                if hop.get(k) is not None:
                    c[k] = hop[k]
            v = fact["value"]
            if v["ping_bad"] and c.get("geo"):
                c["geo_rejected"], c["geo"], c["geo_src"] = c["geo"], None, "rtt"
                c.pop("geo_conf", None)
            elif v["via"] == "asn" and v["at"]:   # the network's one site: the hop is there, so the path draws it there
                c["geo"] = dict(c.get("geo") or {}, lat=v["at"][1], lon=v["at"][0], radius=v["radius_km"] or 100,
                            city=v["city"], cc=v["cc"], loc_src="asn")
                c["geo_src"] = "geoip"
                c.pop("geo_rejected", None)
            elif v["anycast"] and v["at"] is None and c.get("geo"):
                c["geo"] = dict(c["geo"], anycast=True)   # no single place: the path functions skip it
        c["place"] = fact
        out.append(c)
    return out, records


def _finish(out, records, path):
    for c, record in zip(out, records, strict=True):
        f, v = c["place"], c["place"]["value"]
        if c.get("geo_src") == "rtt" and v["at"] is not None:   # the rest of the path ruled this hop's place out
            c["place"] = _fact("unplaced", None, "low", f["how"] + ["path reply times rule it out"],
                               cc=v["cc"], ping_bad=True, approx=v["at"], rejected=c.get("geo_rejected"))
        if c.get("geo_src") == "rtt":   # keep the record, not the place a name or an exchange derived from it
            if record:
                c["geo_rejected"] = record
            else:
                c.pop("geo_rejected", None)
        elif v["via"] == "geoip" and c.get("geo_conf"):
            f["confidence"] = c["geo_conf"]   # a same-network neighbour may have raised it
    if path:   # the hop summaries at each map point say how the hop was placed, in the fact's own words
        facts = {(c.get("ttl"), c.get("ip")): c["place"] for c in out}
        for group in path["hops"]:
            for s in group:
                s["how"] = list((facts.get((s["ttl"], s["ip"])) or {}).get("how") or [])
    return {"hops": out, "path": path}
