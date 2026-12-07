"""Internal, except `annotate_shared_ixs`: the hop half of placement, used by `pewpath.place` and `place_path`.

Hop rules: inferences about a traceroute path, as pure functions over its hop list (no network, no I/O).

A hop is a dict as a caller stores it with a trace: ttl, ip, name, rtt, asn, geo, and the annotations a caller adds
(`ix` when the address is on an IXP peering LAN). This module only reads and annotates those dicts.

  set_geo_conf         say how far to trust a hop's placement: "high", "medium" or "low" (plain GeoIP of a router)
  corroborate_geo      raise a "low" hop to "medium" when a better-placed hop of the same network is near
  refine_hop_geo       place a hop from its router name or the exchange it sits on, when GeoIP is only coarse
  annotate_shared_ixs  at an AS boundary, name the exchanges both networks are members of (a hint, not proof)
  drop_impossible_geo  drop placements that the round-trip times rule out (a 22 ms hop is not in Jakarta)
  placed_path          the located hops of a trace as map points, and how many hops follow the last one
"""
from . import geohint
from . import hints as _hints

# GeoIP fixes from these sources are authoritative: a router name does not override them
TRUSTED_SRC = ("hint", "cloud")
# a name that says "Toronto" outranks a GeoIP fix this far away (a registrant's town is a few hundred km off)
NAME_OVERRIDE_KM = 150
# GeoIP databases whose fixes are this close agree with each other (see geo_votes)
AGREE_KM = 300
# a vote this heavy (the caller's own `weight`, higher = more trusted: a fresh live lookup, say) with a fix this tight
# is believed on its own, whatever older or weaker databases say
TRUSTED_WEIGHT = 1.5
TRUSTED_RADIUS_KM = 100


def _age(seconds):
    if seconds is None:
        return None
    for unit, n in (("d", 86400), ("h", 3600), ("m", 60)):
        if seconds >= n:
            return f"{round(seconds / n)}{unit}"
    return f"{round(seconds)}s"


def _label(v):
    """'IPinfo API (live, 1h)' style: the vote's source with its kind and age, whatever the caller sent."""
    bits = [b for b in (v.get("kind"), _age(v.get("age")) if isinstance(v.get("age"), (int, float)) else None) if b]
    name = v.get("source") or "geo vote"
    return f"{name} ({', '.join(bits)})" if bits else name


def trusted_vote(g, votes):
    """(vote, notes) when one weighted vote deserves belief on its own, else (None, []).

    The top vote is the one marked `chosen`, or else the heaviest. It counts when its `weight` is at least 1.5,
    it is a city-level fix (a radius of 100 km or less, or no radius but a city) and it sits where the record's
    own point is. Weaker votes that disagree with it by more than 300 km are named in the notes and ignored.
    Votes without a `weight` are never trusted: the equal-weight rule handles those."""
    weighted = [v for v in votes if isinstance(v.get("weight"), (int, float)) and not isinstance(v.get("weight"), bool)]
    if not weighted:
        return None, []
    top = next((v for v in weighted if v.get("chosen")), None) or max(weighted, key=lambda v: v["weight"])
    radius = top.get("radius") if top.get("radius") is not None else g.get("radius")
    city = top.get("city") or g.get("city")
    if top["weight"] < TRUSTED_WEIGHT or not (radius <= TRUSTED_RADIUS_KM if radius is not None else city):
        return None, []
    if geohint.distance_km(top["lat"], top["lon"], g["lat"], g["lon"]) > AGREE_KM:
        return None, []
    notes = [f"{_label(top)}: {f'{radius:g} km, ' if radius is not None else ''}trusted source"]
    for v in votes:
        if v is top or (isinstance(v.get("weight"), (int, float)) and v["weight"] >= top["weight"]):
            continue
        km = geohint.distance_km(top["lat"], top["lon"], v["lat"], v["lon"])
        if km > AGREE_KM:
            notes.append(f"{_label(v)} disagrees by {km:,.0f} km, ignored")
    return top, notes


def set_geo_conf(hop, hints=None):
    """Set hop["geo_conf"] to "high" or "low" (or remove it when the hop has no placement) and return the hop.

    GeoIP of a router address is a hint, not a fact: it is often the owner's registered address, or stale.
    A placement is "high" when something other than plain GeoIP chose it (a router name, an exchange, a cloud
    range or a hint) or when the router's name puts it where GeoIP does. Plain GeoIP that nothing confirms is "low",
    or "medium" when the caller looked the address up in several GeoIP databases (`geo["geo_votes"]`, a list of
    {lat, lon}) and they agree within 300 km. Databases often share one registry source, so agreement is weaker
    than a name; a spread of more than 300 km is "low", and so is a hop whose own ASN differs from the one the
    database implies (`geo["asn"]`): the block was probably resold.
    """
    _drop_kansas(hop, hints)
    _drop_hq(hop, hints)
    g = hop.get("geo") or {}
    if g.get("lat") is None:
        hop.pop("geo_conf", None)
    elif hop.get("geo_src") not in (None, "geoip") or g.get("loc_src") in TRUSTED_SRC:
        hop["geo_conf"] = "high"
    else:
        place = geohint.from_hostname(hop["name"], hints=hints)[0] if hop.get("name") else None
        agrees = place and not geohint.contradicts(g, place, NAME_OVERRIDE_KM)
        votes = [v for v in g.get("geo_votes") or () if v.get("lat") is not None]
        spread = max((geohint.distance_km(a["lat"], a["lon"], b["lat"], b["lon"]) for i, a in enumerate(votes) for b in votes[i + 1:]),
                     default=None)
        resold = g.get("asn") and hop.get("asn") and g["asn"] != hop["asn"]
        trusted, notes = trusted_vote(g, votes)
        hop.pop("geo_notes", None)
        if agrees and not geohint.is_coarse(g):
            hop["geo_conf"] = "high"
        elif trusted and not resold:
            hop["geo_conf"] = "medium"   # one fresh, tight, trusted fix: one step above plain GeoIP
            hop["geo_notes"] = notes
        elif spread is not None and spread <= AGREE_KM and not resold:
            hop["geo_conf"] = "medium"
        else:
            hop["geo_conf"] = "low"
    return hop


def refine_hop_geo(hop, hints=None):
    """GeoIP often only knows a router's country (or its owner's HQ). Router names usually say
    where they are (yto20, sttlwa01, frankfurt): use that when GeoIP has no city, or when a name that
    stands on its own (numbered site code, CLLI, city word) puts the router somewhere GeoIP does not.
    Sets `geo_conf` too (see set_geo_conf): plain GeoIP is a weak hint.

    Updates and returns `hop`, and changes nothing else. hints: a hints.Hints; default is the packaged one."""
    _refine(hop, hints)
    return set_geo_conf(hop, hints)


def _drop_kansas(hop, hints):
    """A big provider's router GeoIP-placed on Kansas City or the US centroid is a database's shrug: unplace it.
    So is any router GeoIP-placed at 0,0. A name, an exchange, a cloud range or a hint that chose the place is kept."""
    g = hop.get("geo") or {}
    if geohint.is_null_island(g) and hop.get("geo_src") in (None, "geoip") and g.get("loc_src") not in TRUSTED_SRC:
        hop["geo_rejected"], hop["geo"], hop["geo_src"] = g, None, "null"   # 0,0 is no answer, whoever owns the address
        return
    h = hints or _hints.default()
    big = hop.get("asn") in h.own_datacenter_asns or hop.get("asn") in h.provider_asns
    if not (big and hop.get("geo_src") in (None, "geoip") and g.get("loc_src") not in TRUSTED_SRC and geohint.is_kansas_guess(g)):
        return
    place, how = geohint.from_hostname(hop["name"], hints=hints) if hop.get("name") else (None, None)
    if place and not geohint.contradicts(g, place, NAME_OVERRIDE_KM):   # the router's own name agreeing keeps it,
        hop["geo_src"] = how                                            # and it is now a name's place, not a shrug
    else:
        hop["geo_rejected"], hop["geo"], hop["geo_src"] = g, None, "kansas"


HQ_NEAR_KM, HQ_RTT_MS = 300, 15   # a probe this close to the headquarters, this fast, can really be talking to it


def _drop_hq(hop, hints):
    """A big provider's router GeoIP-placed at the provider's headquarters (Redmond for Microsoft) is a database's
    fallback for the owner's registration, not where the router is: unplace it. A name that agrees, an exchange, a
    cloud range or a hint keeps it, and so does a reply time that fits (the probe is within HQ_NEAR_KM of it and the
    reply came in under HQ_RTT_MS: a Redmond hop seen from Seattle is Redmond)."""
    h = hints or _hints.default()
    g = hop.get("geo") or {}
    if not (g.get("lat") is not None and hop.get("geo_src") in (None, "geoip") and g.get("loc_src") not in TRUSTED_SRC):
        return
    q = next((q for q in h.hq_for(hop.get("asn"), hop.get("ip"))
              if geohint.distance_km(g["lat"], g["lon"], q["lat"], q["lon"]) <= q["radius_km"]), None)
    if not q:
        return
    place, how = geohint.from_hostname(hop["name"], hints=hints) if hop.get("name") else (None, None)
    if place and not geohint.contradicts(g, place, NAME_OVERRIDE_KM):
        hop["geo_src"] = how
        return
    home, rtt = hop.get("home"), hop.get("rtt")
    if home and rtt is not None and rtt <= HQ_RTT_MS and geohint.distance_km(home[1], home[0], q["lat"], q["lon"]) <= HQ_NEAR_KM:
        return
    hop["geo_rejected"], hop["geo"], hop["geo_src"] = g, None, "hq"


def _refine(hop, hints):
    g = hop.get("geo") or {}
    ix = hop.get("ix")
    if hop.get("geo_src") == "geoip":
        del hop["geo_src"]   # an earlier pass found no rule: look again (the name or the hints may say more now)
    if ix and not hop.get("geo_src") and (geohint.is_coarse(g) or g.get("anycast")):
        # an address on an exchange's peering LAN is a router port at the exchange, wherever its owner is registered
        place = geohint.city_lookup(ix.get("city"), ix.get("country"))
        if place:
            hop["geo"] = dict(g, lat=place["lat"], lon=place["lon"], radius=50, city=place["city"], cc=place["cc"])
            hop["geo"].pop("anycast", None)
            hop["geo_src"] = "ix"
            return hop
    if hop.get("geo_src") or not hop.get("name"):
        hop.setdefault("geo_src", "geoip")
        return hop
    if not (geohint.is_coarse(g) or g.get("anycast")):
        # a precise-looking fix is often the owner's registered address (a backbone router "in Florida"
        # named tor2): believe a strong name over it, unless the fix comes from a trusted source
        place, how = geohint.from_hostname(hop["name"], hints=hints)
        if place and g.get("loc_src") not in TRUSTED_SRC and geohint.contradicts(g, place, NAME_OVERRIDE_KM):
            hop["geo"] = dict(g, lat=place["lat"], lon=place["lon"], radius=50, city=place["city"], cc=place["cc"])
            hop["geo_src"] = how
        else:
            hop["geo_src"] = "geoip"
        return hop
    # a coarse fix's country is often the registrant's, not the router's: only trust it to
    # confirm weak (short-code) matches, strong ones (CLLI, numbered IATA, city names) stand alone
    place, how = geohint.from_hostname(hop["name"], hints=hints)
    if place is None and g.get("cc"):
        place, how = geohint.from_hostname(hop["name"], g["cc"], hints)
    if place:
        hop["geo"] = dict(g, lat=place["lat"], lon=place["lon"], radius=50, city=place["city"], cc=place["cc"])
        hop["geo"].pop("anycast", None)
        hop["geo_src"] = how
    else:
        hop["geo_src"] = "geoip"
    return hop


FIBER_KM_PER_MS = 200   # light in fibre, one way; the round trip never beats it, so this bound is safe


def _plain_geoip(hop):
    return hop.get("geo_src") in (None, "geoip") and hop["geo"].get("loc_src") not in TRUSTED_SRC


def drop_impossible_geo(hops, slack_km=100, origin=None):
    """Unplace hops whose location the round-trip times rule out, with no knowledge of where the trace started.

    Both replies went out from, and back to, the same source, so two hops can be at most
    (rtt_a + rtt_b) / 2 * 200 km apart. A pair further apart than that cannot both be where they are said
    to be (GeoIP puts a block registered in Jakarta in Jakarta, however close the router really is). The hop
    in the most such pairs is the wrong one (on a tie: a plain GeoIP fix before one chosen from a name, an
    exchange or a hint, then the slower reply). Its `geo` moves to `geo_rejected` and `geo_src` becomes "rtt".

    origin: (lat, lon) of the machine that ran the trace, when the caller really knows it. Then each hop is also
    checked alone: a reply after `rtt` ms came from at most rtt / 2 * 200 km away (a 5 ms reply is not from
    London). Only that physical bound is used, never a stretch factor: real paths reach about 70% of it.
    Round-trip times only reject or demote placements; they never create one.

    Changes the hop dicts in place and returns them. Hops without a placement or an rtt, and country-level or anycast placements, are left alone."""
    live = [h for h in hops if (h.get("geo") or {}).get("lat") is not None and h.get("rtt")
            and (h["geo"].get("radius") or 0) < 500 and not h["geo"].get("anycast")]   # a country centroid claims nothing
    if origin:
        for h in list(live):
            g = h["geo"]
            if geohint.distance_km(origin[0], origin[1], g["lat"], g["lon"]) > h["rtt"] * FIBER_KM_PER_MS / 2 + slack_km + (g.get("radius") or 0):
                h["geo_rejected"], h["geo"], h["geo_src"] = g, None, "rtt"
                h.pop("geo_conf", None)
                live.remove(h)
    while True:
        bad = {id(h): 0 for h in live}
        for i, a in enumerate(live):
            for b in live[i + 1:]:
                ga, gb = a["geo"], b["geo"]
                limit = (a["rtt"] + b["rtt"]) * FIBER_KM_PER_MS / 2 + slack_km + (ga.get("radius") or 0) + (gb.get("radius") or 0)
                if geohint.distance_km(ga["lat"], ga["lon"], gb["lat"], gb["lon"]) > limit:
                    bad[id(a)] += 1
                    bad[id(b)] += 1
        # on a tie a plain GeoIP fix goes before one a name, an exchange or a hint chose, and then the slower reply
        worst = max(live, key=lambda h: (bad[id(h)], _plain_geoip(h), h["rtt"]), default=None)
        if worst is None or not bad[id(worst)]:
            return hops
        worst["geo_rejected"], worst["geo"], worst["geo_src"] = worst["geo"], None, "rtt"
        worst.pop("geo_conf", None)
        live.remove(worst)


BACKTRACK_MIN_KM = 1000   # a plain GeoIP hop this far from the placed hop before it is checked for a reply that came too soon
BACKTRACK_STRETCH = 0.6   # a real leg adds at least this share of the fibre bound (real paths reach about 70% of it)
BACKTRACK_JITTER_MS = 25  # reply times wobble; a hop must be this much too fast before it counts


def drop_backtracking_geo(hops):
    """Unplace a plain GeoIP fix that the path leading to it makes impossible.

    A hop further along the path cannot reply sooner than the hop before it plus the time the leg between their two
    places takes. When a router named in Tokyo is followed by one that GeoIP puts in Tempe, 9,500 km on, but whose
    reply is no slower, the GeoIP fix is stale (Akamai's deployed hosts are the usual case). Only a plain GeoIP fix
    goes: a name, hint, exchange or cloud range is not judged against its neighbour, and the neighbour must be placed
    by a name, hint or exchange, or by a GeoIP fix a name or other databases confirm. The place moves to `geo_rejected` and `geo_src` becomes "rtt".
    Changes the hop dicts in place and returns them."""
    last = None
    for h in hops:
        g = h.get("geo") or {}
        if g.get("lat") is None or not h.get("rtt") or (g.get("radius") or 0) >= 500 or g.get("anycast"):
            continue
        if last is not None and _plain_geoip(h) and h.get("geo_conf", "low") == "low":
            lg = last["geo"]
            km = geohint.distance_km(lg["lat"], lg["lon"], g["lat"], g["lon"])
            if km >= BACKTRACK_MIN_KM and h["rtt"] + BACKTRACK_JITTER_MS < last["rtt"] + BACKTRACK_STRETCH * km / (FIBER_KM_PER_MS / 2):
                h["geo_rejected"], h["geo"], h["geo_src"] = g, None, "rtt"
                h.pop("geo_conf", None)
                continue
        if not _plain_geoip(h) or h.get("geo_conf") in ("medium", "high"):   # only a well-placed hop is a reference for the next
            last = h
    return hops


def annotate_shared_ixs(hops, ix_names):
    """At each AS boundary with no hop on an IXP peering LAN between the two networks, set `ix_guess` to the
    exchanges both are members of. It is only a hint: the two may peer privately or at another exchange.

    ix_names(asn) -> set of exchange names that network is a member of.
    """
    prev, lan = None, False
    for h in hops:
        if h.get("ix"):
            lan = True
        asn = h.get("asn")
        if not asn:
            continue
        if prev and asn != prev and not lan:
            common = sorted(ix_names(prev) & ix_names(asn))
            if common:
                h["ix_guess"] = common[:40]
        lan = False   # only an exchange hop *between* two networks' hops counts
        prev = asn
    return hops


def corroborate_geo(hops, km=AGREE_KM):
    """Raise a "low" hop to "medium" when another hop of the same network (ASN), whose placement is "medium" or
    "high", sits within `km` of it. One network's wrong fix (a resold block) rarely lands beside its own
    well-placed routers. It never moves a hop and never copies a place from a neighbour: addresses next to each
    other can belong to different networks in different cities. Annotates in place and returns `hops`."""
    placed = [h for h in hops if (h.get("geo") or {}).get("lat") is not None and h.get("asn")]
    for h in placed:
        if h.get("geo_conf") != "low":
            continue
        g = h["geo"]
        if any(o is not h and o["asn"] == h["asn"] and o.get("ip") != h.get("ip") and o.get("geo_conf") in ("medium", "high")
               and geohint.distance_km(g["lat"], g["lon"], o["geo"]["lat"], o["geo"]["lon"]) <= km for o in placed):
            h["geo_conf"] = "medium"
    return hops


def placed_path(hops, hints=None, origin=None):
    """{path: [[lon, lat], ...], hops: [[hop, ...], ...], tail: n} for the hops we could place, or None.

    Country-level fixes are centroids, not router locations, so they are skipped. Hops in one place share a
    point. `tail` counts the hops after the last placed one: few means the target is close to that point.
    Like refine_hop_geo it annotates the hop dicts it is given (geo, geo_src) and changes nothing else; hops the
    round-trip times rule out are dropped first (see drop_impossible_geo; `origin` is passed on to it).
    """
    pts, info, last_placed = [], [], -1
    for h in hops:
        refine_hop_geo(h, hints)  # traces saved before hints existed get them too
    drop_impossible_geo(hops, origin=origin)
    drop_backtracking_geo(hops)
    corroborate_geo(hops)
    for n, h in enumerate(hops):
        g = h.get("geo") or {}
        if g.get("lat") is None or (g.get("radius") or 0) >= 500 or g.get("anycast"):
            continue
        p = [round(g["lon"], 3), round(g["lat"], 3)]
        hop = {"ttl": h.get("ttl"), "ip": h.get("ip"), "name": h.get("name", ""), "rtt": h.get("rtt"),
               "asn": h.get("asn"), "as_name": h.get("as_name") or h.get("owner", ""),
               "city": g.get("city", ""), "cc": g.get("cc", ""), "geo_src": h.get("geo_src", "geoip"), "geo_conf": h.get("geo_conf", "low"),
               "ix": (h.get("ix") or {}).get("name")}
        last_placed = n
        if pts and abs(pts[-1][0] - p[0]) < 0.3 and abs(pts[-1][1] - p[1]) < 0.3:
            info[-1].append(hop)  # same place as the previous hop: one dot, several routers
            continue
        pts.append(p)
        info.append([hop])
    if not pts:
        return None
    return {"path": pts, "hops": info, "tail": len(hops) - 1 - last_placed}
