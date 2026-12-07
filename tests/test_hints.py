import itertools
import json
import os
import tempfile
import unittest

import pewpath
from pewpath import geohint, hints


class HintsTest(unittest.TestCase):
    def test_shipped_file_is_generic_and_valid(self):
        h = hints.Hints().load([hints.DEFAULT_FILES[0]])
        self.assertEqual(h.errors, [])
        self.assertTrue(h.rules and h.edge_asns)
        self.assertEqual(h.prefixes, [])   # shipped hints never pin specific addresses
        self.assertTrue({16509, 15169, 8075, 32934, 36459, 13335, 20940, 16276, 2906, 714, 6939} <= h.own_datacenter_asns)

    def test_rules_asns_and_prefixes(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "mine.json")
            with open(p, "w") as fh:
                json.dump({"asn": {"AS64500": {"kind": "edge"}, "64501": {"city": "Toronto", "cc": "CA"}, "x": {}},
                           "prefix": {"203.0.113.0/24": {"lat": 1.5, "lon": 2.5, "label": "my vps"},
                                      "198.51.100.0/24": {"city": "Nowhere"}},
                           "hostname": [{"pattern": "^site-([a-z]{3})\\d", "iata": 1}, {"pattern": "("}]}, fh)
            h = hints.load([p])
        self.assertIn(64500, h.edge_asns)
        self.assertEqual(h.asn_places[64501]["city"], "Toronto")
        self.assertEqual(len(h.errors), 3)          # bad asn, unknown city, bad regex
        self.assertEqual(geohint.from_hostname("site-fra2.example.net", hints=h)[0]["city"], "Frankfurt")
        self.assertEqual(geohint.from_hostname("derp21b.tailscale.com", hints=h)[0]["city"], "Toronto")
        self.assertEqual([(c, p["lat"], lbl) for c, p, lbl in h.prefixes], [("203.0.113.0/24", 1.5, "my vps")])

    def test_shipped_rules(self):
        for name, city in (("derp15c.tailscale.com", "Johannesburg"), ("uschi6-vip-xdc-fx-104.aaplimg.com", "Chicago"),
                           ("usnyc3-ntp-004.aaplimg.com", "New York"), ("nlams1-edge-bx-002.aaplimg.com", "Amsterdam"),
                           ("ec2-3-14-210-135.us-east-2.compute.amazonaws.com", "Columbus"),
                           ("lcyyzn-in-f139.1e100.net", "Toronto"), ("ncyulj-in-f109.1e100.net", "Montreal"),
                           ("lga34s32-in-f14.1e100.net", "New York"), ("lb.fra.tailscale.com", "Frankfurt"),
                           ("toro-b5-link.ip.twelve99.net", "Toronto"), ("ewr-bb2-link.ip.twelve99.net", "Newark"),
                           ("ldn-bb2-link.ip.twelve99.net", "London"),
                           ("core11.nbg1.hetzner.com", "Nuremberg"), ("spine2.cloud1.ash.hetzner.com", "Ashburn"),
                           ("core5.hel1.hetzner.com", "Helsinki"),
                           ("vl211.chi-cs1-core-1.cdn77.com", "Chicago"), ("vl221.chi-cs1-dist-2.cdn77.com", "Chicago"),
                           ("be3.owr02.yhz30.ntwk.msn.net", "Halifax"), ("be2.ibr01.ork30.ntwk.msn.net", "Cork"),
                           ("be1.ibr01.ymq33.ntwk.msn.net", "Montreal"),
                           ("be7.owr02.lon24.ntwk.msn.net", "London"), ("be1010.rwa01.lon24.ntwk.msn.net", "London")):
            self.assertEqual(geohint.from_hostname(name)[0]["city"], city)
        self.assertIsNone(geohint.from_hostname("17-253-144-10-ntp.aaplimg.com")[0])   # an address, not a site
        self.assertIsNone(geohint.from_hostname("be2.ibr01.zzz30.ntwk.msn.net")[0])   # not an airport code: nothing is guessed
        edge = pewpath.place({"asn": 714, "name": "usnyc3-ntp-004.aaplimg.com"})   # an edge network, placed by its name
        self.assertEqual((edge["value"]["via"], edge["value"]["city"], edge["value"]["edge"]), ("name", "New York", False))


class HeadquartersRuleTest(unittest.TestCase):
    def test_shipped_and_bad_entries(self):
        h = hints.default()
        self.assertEqual((h.hq[8075][0]["city"], h.hq[8075][0]["radius_km"]), ("Redmond", 50))
        self.assertEqual(h.hq[15169][0]["city"], "Mountain View")
        self.assertEqual([q["city"] for q in h.hq_for(577, None)], ["Ottawa", "Montreal"])   # a sites rule's, by ASN
        self.assertEqual(len(h.hq_for(None, "198.51.100.1")), 0)
        bad = hints.Hints()
        bad.merge({"asn": {"64500": {"hq": {"city": "Nowhereville"}}, "64501": {"hq": {"city": "Toronto", "cc": "CA", "radius_km": 20}}}})
        self.assertEqual(len(bad.errors), 1)
        self.assertEqual(bad.hq[64501][0]["radius_km"], 20)


class StatelessTest(unittest.TestCase):
    def extra(self, d, doc):
        p = os.path.join(d, "extra.json")
        with open(p, "w") as fh:
            json.dump(doc, fh)
        return p

    def test_load_returns_independent_hints_and_changes_no_global(self):
        with tempfile.TemporaryDirectory() as d:
            a = hints.load([self.extra(d, {"hostname": [{"pattern": "^zz-(\\d+)\\.", "map": {"7": "Toronto"}}], "asn": {"64500": {"kind": "edge"}}})])
        b = hints.load()
        self.assertEqual(geohint.from_hostname("zz-7.example.net", hints=a)[0]["city"], "Toronto")
        for other in (b, None):   # None: the shared default
            self.assertEqual(geohint.from_hostname("zz-7.example.net", hints=other), (None, None))
        self.assertIn(64500, a.edge_asns)
        self.assertNotIn(64500, b.edge_asns)
        self.assertNotIn(64500, hints.default().edge_asns)
        self.assertFalse(hasattr(geohint, "RULES"))
        self.assertIs(hints.default(), hints.default())

    def test_hints_are_read_only_once_built(self):
        h = hints.load()
        with self.assertRaises(AttributeError):
            h.rules = ()
        with self.assertRaises(RuntimeError):
            h.merge({"asn": {"1": {"kind": "edge"}}})
        with self.assertRaises(RuntimeError):
            h.load([])
        with self.assertRaises(AttributeError):
            h.edge_asns.add(1)
        with self.assertRaises(TypeError):
            h.asn_places[1] = {}

    def test_calls_do_not_mutate_hints_or_the_gazetteer(self):
        h = hints.default()
        before = (h.edge_asns, h.rules, dict(h.asn_places), dict(geohint.IATA), repr(geohint.PLACES))
        place, _ = geohint.from_hostname("core2.fmt2.he.net")
        place["city"] = "Elsewhere"                      # callers get copies
        geohint.city_lookup("Toronto")["city"] = "Elsewhere"
        self.assertEqual(geohint.from_hostname("core2.fmt2.he.net")[0]["city"], "Fremont")
        self.assertEqual(geohint.city_lookup("Toronto")["city"], "Toronto")
        self.assertEqual(before, (h.edge_asns, h.rules, dict(h.asn_places), dict(geohint.IATA), repr(geohint.PLACES)))


if __name__ == "__main__":
    unittest.main()


class SitesTest(unittest.TestCase):
    """`sites`: a network placed at the nearest of a few candidate cities, given the path (documentation addresses)."""

    def hints(self):
        spec = {"sites": [{"note": "Example Net sites: made up", "asn": [64500], "prefix": ["203.0.113.0/24"],
                           "cities": ["Toronto", "Montreal", "Chicago", {"city": "Remote", "cc": "CA", "lat": 49.9, "lon": -97.1}]}]}
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "h.json")
            with open(path, "w") as fh:
                json.dump(spec, fh)
            h = pewpath.load([path])
        self.assertEqual(h.errors, ())
        return h

    def place(self, h, **ev):
        ottawa = {"lat": 45.42, "lon": -75.7, "radius": 20, "city": "Ottawa", "cc": "CA"}
        return pewpath.place(dict({"ip": "203.0.113.7", "asn": 64500, "geo": ottawa}, **ev), hints=h)

    def test_nearest_to_the_previous_hop(self):
        h = self.hints()
        f = self.place(h, route=[-79.38, 43.65])
        self.assertEqual((f["value"]["city"], f["confidence"], f["value"]["via"]), ("Toronto", "low", "asn"))
        self.assertIn("Example Net sites: nearest of 4 sites to previous hop (Toronto)", f["how"])
        self.assertEqual(self.place(h, route=[-73.57, 45.5])["value"]["city"], "Montreal")
        self.assertEqual(self.place(h, route=[-87.6, 41.9])["value"]["city"], "Chicago")

    def test_a_ping_drops_a_far_candidate(self):
        h = self.hints()
        # the hop answers in 3 ms from Toronto: Montreal (500 km) and Chicago cannot be it, even though the previous hop is nearer Montreal
        f = self.place(h, route=[-73.57, 45.5], home=[-79.38, 43.65], rtt=3.0)
        self.assertEqual(f["value"]["city"], "Toronto")
        # from Vancouver in 1 ms nothing fits: the registry record is no fallback, the previous hop is
        far = self.place(h, home=[-123.1, 49.28], rtt=1.0, route=[-123.0, 49.2])
        self.assertEqual((far["value"]["via"], far["value"]["at"], far["confidence"]), ("traceroute", [-123.0, 49.2], "low"))
        self.assertEqual(far["how"], ["Example Net sites: no known site within ping range", "placed at best prior hop"])
        alone = self.place(h, home=[-123.1, 49.28], rtt=1.0)   # and with no route it stays unplaced
        self.assertTrue(alone["value"]["unplaced"])
        self.assertEqual(alone["how"][0], "Example Net sites: no known site within ping range")

    def test_a_fast_first_hop_is_in_the_home_metro_and_a_later_one_at_a_farther_candidate(self):
        h = self.hints()
        home = [-79.38, 43.65]
        first = self.place(h, home=home, rtt=2.0, route=home)
        self.assertEqual((first["value"]["city"], first["value"]["via"]), ("Toronto", "asn"))
        # 9 ms from Toronto is no reason to leave it: Montreal is 504 km away and real paths are not straight
        self.assertEqual(self.place(h, home=home, rtt=9.0, route=home)["value"]["city"], "Toronto")
        # 20 ms needs the farther site: the next hop steps out to Montreal
        later = self.place(h, home=home, rtt=20.0, route=home)
        self.assertEqual(later["value"]["city"], "Montreal")
        # once a name or an exchange puts the path at Montreal a quick hop stays with it (no zigzag back to the home metro)
        self.assertEqual(self.place(h, home=home, rtt=10.0, prev=[-73.57, 45.5], prev_via="name")["value"]["city"], "Montreal")
        # but a previous hop that only a site rule guessed (one slow ICMP reply) does not drag it out
        self.assertEqual(self.place(h, home=home, rtt=10.0, prev=[-73.57, 45.5], prev_via="asn")["value"]["city"], "Toronto")
        # and a hop after one placed in Chicago does not zigzag back to Toronto
        out = self.place(h, home=home, rtt=20.0, route=[-87.6, 41.9])
        self.assertEqual(out["value"]["city"], "Chicago")

    def test_rtt_too_large_for_the_home_metro_leaves_it(self):
        h = self.hints()
        home = [-79.38, 43.65]
        # the previous hop is in Toronto, but 14 ms is more than the home metro explains: the next candidate wins
        f = self.place(h, home=home, rtt=14.0, route=[-79.38, 43.65])
        self.assertEqual(f["value"]["city"], "Montreal")
        # a farther site needs 1.5 times its straight-line floor (Montreal: 5 ms): 6 ms cannot be it, 8 ms could
        self.assertEqual(self.place(h, home=[-73.57, 45.5], rtt=6.0, route=[-73.57, 45.5])["value"]["city"], "Montreal")   # home metro
        self.assertNotEqual(self.place(h, home=home, rtt=13.0, route=home, ip="203.0.113.9")["value"]["city"], "Chicago")

    def test_a_slow_reply_followed_by_quick_ones_is_no_distance(self):
        h = self.hints()
        home = [-79.38, 43.65]
        ottawa = {"lat": 45.42, "lon": -75.7, "radius": 20, "city": "Ottawa", "cc": "CA"}

        def hop(ttl, ip, rtt):
            return {"ttl": ttl, "ip": ip, "rtt": rtt, "asn": 64500, "name": "", "private": False, "geo": dict(ottawa)}

        def cities(*rtts):
            hops = [hop(i + 2, f"203.0.113.{i + 7}", r) for i, r in enumerate(rtts)]
            out = pewpath.place_path(hops, home=home, hints=h)["hops"]
            return [c["place"]["value"]["city"] for c in out]
        # 74 ms, then 8 ms and 9 ms: a router cannot be farther than a later hop that answers sooner, so all stay at home
        self.assertEqual(cities(74.0, 8.0, 9.0), ["Toronto"] * 3)
        # the same 74 ms with nothing quicker after it is a real distance: it moves out
        self.assertEqual(cities(74.0, 80.0, 90.0)[0], "Montreal")
        # and a quick reply never makes an earlier, quicker hop slower
        self.assertEqual(cities(3.0, 8.0, 74.0)[:2], ["Toronto", "Toronto"])

    def chain(self, h, rtts, asns=None, home=(-79.38, 43.65)):
        """Cities of a path: a home router answering in 4.6 ms, then one hop per reply time (documentation addresses)."""
        ottawa = {"lat": 45.42, "lon": -75.7, "radius": 20, "city": "Ottawa", "cc": "CA"}
        hops = [{"ttl": 1, "ip": "198.51.100.1", "rtt": 4.6, "asn": 64999, "name": "", "private": False,
                 "geo": {"lat": 43.65, "lon": -79.38, "radius": 20, "city": "Toronto", "cc": "CA"}}]
        for i, r in enumerate(rtts):
            hops.append({"ttl": i + 2, "ip": f"203.0.113.{i + 7}", "rtt": r, "asn": (asns or {}).get(i, 64500), "name": "",
                         "private": False, "geo": dict(ottawa)})
        out = pewpath.place_path(hops, home=list(home), hints=h)["hops"]
        return [c["place"]["value"]["city"] for i, c in enumerate(out) if i and hops[i]["asn"] == 64500]

    def test_the_users_pattern_of_slow_and_quick_replies_stays_in_the_home_metro(self):
        self.assertEqual(self.chain(self.hints(), [74.0, 10.0, 78.0, 8.0]), ["Toronto"] * 4)

    def test_a_real_chain_switches_once_from_the_home_metro_to_the_farther_one(self):
        cities = self.chain(self.hints(), [5.0, 6.0, 12.0, 14.0, 16.0])
        self.assertEqual(cities, ["Toronto", "Toronto", "Toronto", "Montreal", "Montreal"])
        self.assertEqual(sum(a != b for a, b in itertools.pairwise(cities)), 1)

    def test_two_stretches_of_one_network_apart_decide_independently(self):
        h = self.hints()
        # a different network (AS64501) sits between them; the first stretch is quick, the second is genuinely far
        cities = self.chain(h, [5.0, 6.0, 30.0, 40.0, 45.0], asns={2: 64501})
        self.assertEqual(cities, ["Toronto", "Toronto", "Montreal", "Montreal"])
        # both quick: both stay home, the different network's slow reply being no distance
        self.assertEqual(self.chain(h, [5.0, 6.0, 80.0, 8.0, 9.0], asns={2: 64501}), ["Toronto"] * 4)

    def test_a_geoip_fix_back_in_the_home_metro_does_not_pull_a_far_stretch_home(self):
        h = self.hints()
        toronto = {"lat": 43.65, "lon": -79.38, "radius": 20, "city": "Toronto", "cc": "CA"}
        ottawa = {"lat": 45.42, "lon": -75.7, "radius": 20, "city": "Ottawa", "cc": "CA"}
        rows = [(2, 5.0, ottawa), (3, 21.0, ottawa), (4, 22.0, toronto), (5, 25.0, ottawa)]
        hops = [{"ttl": t, "ip": f"203.0.113.{t + 6}", "rtt": r, "asn": 64500, "name": "", "private": False, "geo": dict(g)} for t, r, g in rows]
        out = pewpath.place_path(hops, home=[-79.38, 43.65], hints=h)["hops"]
        # the 22 ms hop's GeoIP fix says Toronto, but the stretch has left it: a fix agrees with a site only inside the stretch's choice
        self.assertEqual([c["place"]["value"]["city"] for c in out], ["Toronto", "Montreal", "Montreal", "Montreal"])

    def three_sites(self):
        spec = {"sites": [{"note": "Example Net sites: made up", "asn": [64500], "cities": ["Toronto", "Montreal", "Ashburn", "Seattle"]}]}
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "h.json")
            with open(path, "w") as fh:
                json.dump(spec, fh)
            return pewpath.load([path])

    def steps(self, rtts, firm_at=None, site="bx1-ashburnbk"):
        """Cities along a path from Toronto; the hop at index `firm_at` is named for a site (a site code: firm evidence)."""
        ottawa = {"lat": 45.42, "lon": -75.7, "radius": 20, "city": "Ottawa", "cc": "CA"}
        hops = [{"ttl": i + 1, "ip": f"203.0.113.{i + 7}", "rtt": r, "asn": 64500, "private": False, "geo": dict(ottawa),
                 "name": f"{site}.example.net" if i == firm_at else ""} for i, r in enumerate(rtts)]
        out = pewpath.place_path(hops, home=[-79.38, 43.65], hints=self.three_sites())["hops"]
        return [c["place"]["value"]["city"] for c in out]

    def test_a_clear_step_through_montreal_to_a_named_ashburn_is_kept(self):
        # quick, then two hops well past the home metro, then a hop named for Ashburn whose reply time meets its floor
        self.assertEqual(self.steps([5.0, 20.0, 22.0, 24.0], firm_at=3), ["Toronto", "Montreal", "Montreal", "Ashburn"])

    def test_a_lone_middle_hop_is_not_a_step_so_the_stretch_goes_straight_to_a_named_ashburn(self):
        self.assertEqual(self.steps([5.0, 20.0, 24.0], firm_at=2), ["Toronto", "Ashburn", "Ashburn"])

    def test_a_middle_hop_the_far_site_floor_does_not_allow_stays_in_the_stretch(self):
        # 20 ms is past the home metro but under Seattle's floor (50 ms): no invented Montreal, the hop stays at Toronto
        self.assertEqual(self.steps([5.0, 20.0, 60.0], firm_at=2, site="core1.sea1"), ["Toronto", "Toronto", "Seattle"])

    def test_a_name_for_ashburn_with_a_reply_too_quick_for_it_keeps_ashburn_out(self):
        cities = self.steps([5.0, 20.0, 22.0, 3.0], firm_at=3)
        self.assertNotIn("Ashburn", cities)
        self.assertEqual(cities[:3], ["Toronto"] * 3)   # the quick reply makes the earlier slow ones no distance; nothing bounces

    def test_no_path_ever_alternates_between_cities(self):
        import random
        h = self.hints()
        rng = random.Random(7)
        for _ in range(300):
            n = rng.randint(2, 7)
            rtts = [round(rng.choice([2.0, 5.0, 9.0, 11.0, 13.0, 20.0, 40.0, 75.0, rng.uniform(1, 120)]), 1) for _ in range(n)]
            cities = self.chain(h, rtts)
            seen = []
            for c in cities:
                if not seen or seen[-1] != c:
                    seen.append(c)
            self.assertEqual(len(seen), len(set(seen)), f"{rtts} -> {cities}")   # no city is left and then returned to
            if "Toronto" in seen:
                self.assertEqual(seen.index("Toronto"), 0, f"{rtts} -> {cities}")   # home first, never back to it

    def test_bell_border_router_names_with_a_city_and_site_letters_place_by_name(self):
        h = pewpath.load()
        for name, city in (("telus_bx1-torontoxn", "Toronto"), ("bx10-chicagodt_et-8/1/2_ae8.net.example.net", "Chicago")):
            f = pewpath.place({"name": name, "asn": 577, "ip": "203.0.113.9"}, hints=h)
            self.assertEqual((f["value"]["via"], f["value"]["city"]), ("name", city), name)
        # a different token is not guessed at
        self.assertNotEqual(pewpath.place({"name": "bx3-nowherexx.example.net", "ip": "203.0.113.9"}, hints=h)["value"]["via"], "name")

    def test_an_unannounced_address_is_a_probable_metro_that_follows_the_stretch_and_never_leads_it(self):
        h = self.hints()
        home = [-79.38, 43.65]
        unannounced = {"ip": "203.0.113.7", "geo": {"lat": 45.42, "lon": -75.7, "radius": 20, "city": "Ottawa", "cc": "CA"}}
        f = pewpath.place(dict(unannounced, home=home, rtt=40.0, prev=home), hints=h)   # a slow reply does not lead it out
        v = f["value"]
        self.assertEqual((v["via"], v["city"], f["confidence"], v["probable"], v["radius_km"]), ("asn", "Toronto", "low", True, 40.0))
        self.assertIn("probable Toronto metro area (unannounced address), not a precise location", f["how"][0])
        # its own GeoIP fix, even one inside a candidate's metro, neither overrides nor sharpens the place
        fix = {"lat": 43.59, "lon": -79.64, "radius": 5, "city": "Mississauga", "cc": "CA"}
        g = pewpath.place(dict(unannounced, geo=fix, home=home, rtt=5.0, prev=home), hints=h)["value"]
        self.assertEqual((g["city"], g["at"], g["probable"]), ("Toronto", [-79.38, 43.65], True))
        # it follows a path that a firm or announced hop already moved out
        away = pewpath.place(dict(unannounced, home=home, rtt=12.0, prev=[-73.57, 45.5]), hints=h)["value"]
        self.assertEqual((away["city"], away["probable"]), ("Montreal", True))
        # an announced address (AS64500) keeps the better trust: no probable flag, and a far reply time does move it
        a = self.place(h, home=home, rtt=40.0, prev=home)["value"]
        self.assertEqual((a["city"], a["probable"], a["radius_km"]), ("Montreal", False, None))

    def test_unannounced_hops_alone_never_move_a_path_out_of_the_home_metro(self):
        h = self.hints()
        hops = [{"ttl": i + 2, "ip": f"203.0.113.{i + 7}", "rtt": r, "name": "", "private": False,
                 "geo": {"lat": 45.42, "lon": -75.7, "radius": 20, "city": "Ottawa", "cc": "CA"}}
                for i, r in enumerate([6.0, 25.0, 60.0, 90.0])]
        out = pewpath.place_path(hops, home=[-79.38, 43.65], hints=h)["hops"]
        self.assertEqual([c["place"]["value"]["city"] for c in out], ["Toronto"] * 4)
        self.assertTrue(all(c["place"]["value"]["probable"] for c in out))

    def test_a_geoip_fix_in_a_candidates_metro_agrees_with_the_site(self):
        h = self.hints()
        # Mississauga is ~25 km from Toronto's centre: inside the metro, so the site is confirmed and labelled Toronto
        fix = {"lat": 43.59, "lon": -79.64, "radius": 20, "city": "Mississauga", "cc": "CA"}
        f = self.place(h, geo=fix, route=[-73.57, 45.5])
        self.assertEqual((f["value"]["city"], f["confidence"], f["value"]["via"]), ("Toronto", "medium", "asn"))
        self.assertIn("GeoIP fix in the Toronto metro agrees with a listed site", f["how"][0])
        # a fix outside every metro (Ottawa) is not an agreement: the path decides
        self.assertEqual(self.place(h, route=[-73.57, 45.5])["value"]["city"], "Montreal")

    def test_without_a_route_the_nearest_to_home_wins_and_with_neither_it_is_unplaced(self):
        h = self.hints()
        self.assertEqual(self.place(h, home=[-87.6, 41.9])["value"]["city"], "Chicago")
        none = self.place(h)
        self.assertTrue(none["value"]["unplaced"])
        self.assertEqual(none["how"][0], "Example Net sites: no path to choose a site by")

    def test_by_asn_a_name_ix_or_hint_wins_and_a_trusted_vote_does_not(self):
        h = self.hints()
        self.assertEqual(pewpath.place({"asn": 64500, "route": [-73.57, 45.5]}, hints=h)["value"]["city"], "Montreal")
        self.assertEqual(self.place(h, name="core1.fra1.example.net", route=[-79.38, 43.65])["value"]["city"], "Frankfurt")
        ix = {"name": "TorIX", "city": "Toronto", "country": "CA"}
        coarse = {"lat": 37.75, "lon": -97.8, "radius": 1000, "cc": "CA"}
        self.assertEqual(self.place(h, geo=coarse, ix=ix, route=[-73.57, 45.5])["value"]["via"], "ix")
        pinned = self.place(h, geo={"lat": 41.9, "lon": -87.6, "city": "Chicago", "cc": "US", "loc_src": "hint"}, route=[-79.38, 43.65])
        self.assertEqual(pinned["value"]["city"], "Chicago")
        vote = {"source": "Live", "kind": "live", "age": 60, "weight": 1.9, "lat": 45.42, "lon": -75.7, "radius": 10,
                "city": "Ottawa", "chosen": True}
        g = {"lat": 45.42, "lon": -75.7, "radius": 10, "city": "Ottawa", "cc": "CA", "geo_votes": [vote]}
        # a sites rule says GeoIP is no guide for this network: even a trusted live vote does not outrank it
        self.assertEqual(self.place(h, geo=g, route=[-79.38, 43.65])["value"]["city"], "Toronto")

    def test_place_path_uses_the_previous_placed_hop(self):
        h = self.hints()
        ottawa = {"lat": 45.42, "lon": -75.7, "radius": 20, "city": "Ottawa", "cc": "CA"}
        hops = [{"ttl": 1, "ip": "192.0.2.1", "name": "core1.yto1.example.net", "asn": 64501, "rtt": 1.0},
                {"ttl": 2, "ip": "203.0.113.9", "asn": 64500, "rtt": 4.0, "geo": ottawa}]
        out = pewpath.place_path(hops, home=[-79.38, 43.65], hints=h)["hops"]
        self.assertEqual(out[1]["place"]["value"]["city"], "Toronto")

    def test_bad_rules_are_reported(self):
        from pewpath.hints import Hints
        h = Hints()
        h.merge({"sites": [{"asn": ["x"], "cities": ["Nowhere"]}, {"cities": ["Toronto"]}, {"prefix": ["nope"], "asn": [1], "cities": ["Toronto"]}]})
        self.assertEqual(len(h.errors), 5)

    def test_the_shipped_bell_rule_beats_a_trusted_live_ottawa_vote(self):
        h = pewpath.load()
        rule = h.sites_for(577, None)
        self.assertEqual(sorted(p["city"] for p in rule["places"]), ["Ashburn", "Chicago", "Montreal", "New York", "Seattle", "Toronto"])
        self.assertIs(h.sites_for(6539, None), rule)
        self.assertIs(h.sites_for(None, "142.113.0.1"), rule)
        self.assertIs(h.sites_for(None, "64.231.9.9"), rule)
        self.assertIsNone(h.sites_for(64500, "203.0.113.7"))
        vote = {"source": "Live", "kind": "live", "age": 60, "weight": 1.9, "lat": 45.34, "lon": -75.58, "radius": 25,
                "city": "Ottawa", "chosen": True}
        old = {"source": "File", "kind": "file", "age": 36000000, "weight": 0.1, "lat": 43.63, "lon": -79.37}
        geo = {"lat": 45.34, "lon": -75.58, "radius": 25, "city": "Ottawa", "cc": "CA", "geo_votes": [vote, old]}
        toronto = [-79.38, 43.65]
        # 4.6 ms from Toronto: Montreal (504 km) is out of range, the home metro is not, and the registry's Ottawa is no fallback
        for ev in (dict(asn=577), dict(ip="142.113.0.2"), dict(ip="64.231.9.10", asn=64999)):
            f = pewpath.place(dict(ev, geo=geo, home=toronto, rtt=4.6, route=toronto), hints=h)
            self.assertEqual((f["value"]["via"], f["value"]["city"], f["confidence"]), ("asn", "Toronto", "low"))
            gone = pewpath.place(dict(ev, geo=geo, home=toronto, rtt=4.6), hints=h)
            self.assertEqual(gone["value"]["city"], "Toronto")
        # a candidate within range and nearest the path wins: 90 ms from Toronto, previous hop in Chicago
        f = pewpath.place({"asn": 577, "geo": geo, "home": toronto, "rtt": 90.0, "route": [-87.6, 41.9]}, hints=h)
        self.assertEqual((f["value"]["city"], f["value"]["via"]), ("Chicago", "asn"))


class BellHeadquartersTest(unittest.TestCase):
    """Bell's GeoIP fixes at Ottawa (registrant) and Montreal (BCE headquarters) are defaults, not router places."""
    TORONTO = [-79.38, 43.65]
    OTTAWA = {"lat": 45.42, "lon": -75.70, "radius": 20, "city": "Ottawa", "cc": "CA", "loc_src": "geoip"}
    MONTREAL = {"lat": 45.50, "lon": -73.57, "radius": 20, "city": "Montreal", "cc": "CA", "loc_src": "geoip"}

    def test_ottawa_and_montreal_fixes_are_dropped(self):
        h = pewpath.load()
        for geo in (self.OTTAWA, self.MONTREAL):
            for ev in ({"asn": 577}, {"asn": None, "ip": "142.113.0.2"}):   # by ASN, and by prefix for an unannounced block
                f = pewpath.place(dict(ev, geo=dict(geo), home=self.TORONTO, rtt=4.6, route=self.TORONTO), hints=h)
                self.assertEqual((f["value"]["via"], f["value"]["city"]), ("asn", "Toronto"))   # the sites rule decides
        # the hop functions drop the fix itself: geo_src hq, the fix kept in geo_rejected
        from pewpath import hops as _hops
        for geo in (self.OTTAWA, self.MONTREAL):
            hop = {"asn": 577, "ip": "203.0.113.5", "name": "", "geo": dict(geo)}
            _hops.refine_hop_geo(hop, h)
            self.assertEqual((hop["geo_src"], hop["geo_rejected"]["city"], hop["geo"]), ("hq", geo["city"], None))

    def test_a_hop_that_needs_montreal_is_still_placed_there(self):
        f = pewpath.place({"asn": 577, "geo": dict(self.MONTREAL), "home": self.TORONTO, "rtt": 20.0, "route": [-73.57, 45.5]})
        self.assertEqual((f["value"]["via"], f["value"]["city"]), ("asn", "Montreal"))

    def test_a_named_montreal_or_ottawa_router_is_kept(self):
        for name, city in (("agg1.montreal.bell.example.net", "Montreal"), ("agg1.ottawa.bell.example.net", "Ottawa")):
            geo = self.MONTREAL if city == "Montreal" else self.OTTAWA
            f = pewpath.place({"asn": 577, "name": name, "geo": dict(geo), "home": self.TORONTO, "rtt": 8.0})
            self.assertEqual((f["value"]["via"], f["value"]["city"]), ("name", city), name)

    def test_other_cities_for_bell_are_left_alone(self):
        from pewpath import hops as _hops
        chicago = {"lat": 41.88, "lon": -87.63, "radius": 20, "city": "Chicago", "cc": "US", "loc_src": "geoip"}
        hop = {"asn": 577, "name": "", "geo": chicago}
        _hops.refine_hop_geo(hop, pewpath.load())
        self.assertNotEqual(hop["geo_src"], "hq")
