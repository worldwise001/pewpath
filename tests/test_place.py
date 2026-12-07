import copy
import unittest

import pewpath

TORONTO = [-79.38, 43.65]
LAUDERDALE = {"lat": 26.139, "lon": -80.121, "radius": 5, "cc": "US", "city": "Fort Lauderdale"}
PARIS = {"lat": 48.85, "lon": 2.35, "radius": 20, "cc": "FR", "city": "Paris"}
US = {"lat": 37.75, "lon": -97.82, "radius": 1000, "cc": "US"}
HE_NAME = "hundredgige0-0-0-7.core3.tor2.he.net"


def value(**evidence):
    return pewpath.place(evidence)["value"]


class OneFunctionTest(unittest.TestCase):
    def test_a_host_and_a_hop_with_the_same_evidence_get_the_same_place(self):
        cases = [dict(geo=LAUDERDALE, asn=6939, name=HE_NAME), dict(geo=PARIS, asn=64500), dict(geo=US, asn=64500),
                 dict(geo=PARIS, asn=13335), dict(geo=US, asn=16509, name="ae1.yto20.example.net"),
                 dict(geo=US, asn=64500, ix={"name": "DE-CIX Frankfurt", "city": "Frankfurt", "country": "DE"})]
        for ev in cases:
            with self.subTest(ev=ev):
                as_host = pewpath.place(ev)
                as_hop = pewpath.place_path([dict(ev, ttl=3, ip="192.0.2.3")])["hops"][0]["place"]
                self.assertEqual(as_host, as_hop)

    def test_evidence_is_not_changed(self):
        ev = dict(geo=dict(LAUDERDALE), asn=6939, name=HE_NAME)
        hops = [dict(ev, ttl=1, ip="192.0.2.1", rtt=3.0)]
        before = copy.deepcopy((ev, hops))
        pewpath.place(ev)
        pewpath.place_path(hops, home=TORONTO)
        self.assertEqual((ev, hops), before)

    def test_no_evidence_is_unplaced(self):
        for ev in ({}, None, {"asn": 64500}):
            v = pewpath.place(ev)["value"]
            self.assertEqual((v["via"], v["at"], v["unplaced"]), ("unplaced", None, True))


class LadderTest(unittest.TestCase):
    def test_a_name_places_a_host_as_it_places_a_router(self):
        v = value(geo=LAUDERDALE, asn=6939, name=HE_NAME)
        self.assertEqual((v["via"], v["city"], v["cc"]), ("name", "Toronto", "CA"))
        self.assertTrue(v["rule"].startswith("hint"))
        self.assertEqual(pewpath.place(dict(geo=LAUDERDALE, name=HE_NAME))["confidence"], "high")

    def test_an_exchange_places_the_address_at_the_exchange(self):
        v = value(geo=US, asn=64500, ix={"name": "DE-CIX Frankfurt", "city": "Frankfurt", "country": "DE"})
        self.assertEqual((v["via"], v["city"]), ("ix", "Frankfurt"))

    def test_a_name_or_an_exchange_beats_an_anycast_network(self):
        self.assertEqual(value(geo=US, asn=13335, name="ae1.yto20.example.net")["city"], "Toronto")
        self.assertEqual(value(geo=PARIS, asn=13335)["via"], "anycast")   # nothing but GeoIP: no place of its own

    def test_a_record_a_name_placed_reads_like_a_name_that_places_it_here(self):
        f = pewpath.place(dict(geo=dict(PARIS, loc_src="hostname", loc_how="IATA code")))
        self.assertEqual((f["value"]["via"], f["value"]["rule"], f["how"]), ("name", "IATA code", ["name: Paris (IATA code)"]))

    def test_a_hint_or_a_cloud_range_stands_on_an_anycast_network(self):
        for src in ("hint", "cloud"):
            v = value(geo=dict(PARIS, loc_src=src), asn=13335, name="ae1.yto20.example.net")
            self.assertEqual((v["via"], v["city"]), (src, "Paris"))

    def test_a_trusted_record_stands(self):
        v = value(geo=dict(PARIS, loc_src="cloud"), asn=16509, name=HE_NAME)
        self.assertEqual((v["via"], v["city"]), ("cloud", "Paris"))
        self.assertEqual(pewpath.place(dict(geo=dict(PARIS, loc_src="hint")))["confidence"], "high")

    def test_plain_geoip_is_low_unless_something_confirms_it(self):
        self.assertEqual(pewpath.place(dict(geo=PARIS, asn=64500))["confidence"], "low")
        votes = dict(PARIS, geo_votes=[{"lat": 48.85, "lon": 2.35}, {"lat": 48.9, "lon": 2.3}])
        self.assertEqual(pewpath.place(dict(geo=votes, asn=64500))["confidence"], "medium")
        self.assertEqual(pewpath.place(dict(geo=PARIS, asn=64500, name="ae1.par1.example.net"))["confidence"], "high")

    def test_a_vague_answer_goes_to_the_best_hop_before_it(self):
        v = value(geo=US, asn=64500, route=TORONTO)
        self.assertEqual((v["via"], v["at"], v["city"]), ("traceroute", TORONTO, None))

    def test_unplaced_keeps_the_country_and_the_point_it_did_not_use(self):
        v = value(geo=US, asn=64500)
        self.assertEqual((v["at"], v["cc"], v["approx"]), (None, "US", [-97.82, 37.75]))

    def test_a_single_site_network_is_placed_at_its_site_when_geoip_has_no_city(self):
        v = value(geo=US, asn=393220)
        self.assertEqual((v["via"], v["city"], v["at"]), ("asn", "San Jose", [-121.89, 37.34]))
        self.assertEqual(value(geo=PARIS, asn=393220)["via"], "geoip")            # a city-level answer stands
        self.assertEqual(value(geo=US, asn=393220, name="ae1.yto20.example.net")["via"], "name")
        self.assertIsNone(value(geo=US, asn=393220, rtt=2.0, home=TORONTO)["at"])   # a ping still rules it out


class WordingTest(unittest.TestCase):
    """`how` is what a panel shows as it is: a few words per line, true for a host and for a router alike."""

    def how(self, **evidence):
        return pewpath.place(evidence)["how"]

    def test_the_first_line_says_what_placed_it(self):
        self.assertEqual(self.how(geo=PARIS, asn=64500), ["GeoIP: Paris ±20 km"])
        self.assertEqual(self.how(geo=PARIS, name="ae1.par1.example.net"), ["GeoIP: Paris ±20 km, matches name"])
        self.assertEqual(self.how(geo=US, asn=64500), ["country only (US)"])
        self.assertEqual(self.how(), ["no location data"])
        self.assertEqual(self.how(geo=PARIS, asn=64500, rtt=2.0, home=TORONTO), ["GeoIP: Paris ±20 km", "2 ms ping rules out GeoIP"])
        cloud = dict(PARIS, loc_src="cloud", cloud={"provider": "AWS", "region": "eu-west-3"})
        self.assertEqual(self.how(geo=cloud), ["AWS eu-west-3 (published ranges)"])
        self.assertEqual(self.how(geo=US, ix={"name": "DE-CIX Frankfurt", "city": "Frankfurt", "country": "DE"}), ["IX: DE-CIX Frankfurt"])
        self.assertEqual(self.how(geo=US, name="ae1.yto20.example.net")[0][:13], "name: Toronto")

    def test_an_edge_network_is_not_said_to_be_near_you(self):
        how = self.how(geo=US, asn=20940)
        self.assertEqual(how[0], "edge network: no fixed place")
        self.assertFalse(any("near you" in line for line in how))
        self.assertIn("edge assumed from ASN, no ping yet", how)   # pewpew-map's "edge?" badge reads this

    def test_every_line_is_short(self):
        cases = [dict(geo=US, asn=20940, rtt=120), dict(geo=PARIS, asn=64500, rtt=2.0, home=TORONTO),
                 dict(geo={"lat": 39.10, "lon": -94.58, "radius": 20, "city": "Kansas City"}, asn=16509, route=TORONTO),
                 dict(geo=US, name="ae1.syd1.example.net", rtt=5.0, home=TORONTO, route=TORONTO), dict(geo={"lat": 0, "lon": 0}),
                 dict(geo=US, asn=393220), dict(geo=dict(PARIS, loc_src="registry")), dict(geo=US, asn=13335)]
        for ev in cases:
            for line in pewpath.place(ev)["how"]:
                with self.subTest(line=line):
                    self.assertLessEqual(len(line), 60)
                    self.assertFalse(line.endswith("."))


class VetoTest(unittest.TestCase):
    def test_a_round_trip_rules_out_a_place_a_name_chose(self):
        ev = dict(geo=US, asn=64500, name="ae1.syd1.example.net", rtt=5.0, home=TORONTO)
        f = pewpath.place(ev)
        self.assertEqual((f["value"]["at"], f["value"]["ping_bad"], f["value"]["rejected"]["city"]), (None, True, "Sydney"))
        self.assertEqual(pewpath.place(dict(ev, route=TORONTO))["value"]["via"], "traceroute")
        self.assertEqual(pewpath.place(dict(ev, home=None))["value"]["city"], "Sydney")   # home unknown: no claim

    def test_a_round_trip_rules_out_a_place_the_record_carries(self):
        for src in ("cloud", "hint", "hostname", "registry"):
            with self.subTest(src=src):
                ev = dict(geo=dict(PARIS, loc_src=src), rtt=2.0, home=TORONTO)
                v = pewpath.place(ev)["value"]
                self.assertEqual((v["at"], v["ping_bad"], v["rejected"]["city"]), (None, True, "Paris"))
                self.assertEqual(pewpath.place(dict(ev, route=TORONTO))["value"]["at"], TORONTO)
                self.assertEqual(pewpath.place(dict(ev, rtt=95.0))["value"]["city"], "Paris")   # a ping that fits changes nothing
                hop = pewpath.place_path([dict(ttl=1, ip="192.0.2.1", rtt=2.0, geo=ev["geo"])], home=TORONTO)["hops"][0]
                self.assertEqual(hop["place"]["value"]["at"], None)

    def test_a_shrug_keeps_the_records_flags(self):
        pops = {"cloudflare": {"lat": 43.7, "lon": -79.4, "city": "Toronto"}}
        v = value(geo={"lat": 0.0, "lon": 0.0, "anycast": "cloudflare"}, pops=pops)
        self.assertEqual((v["via"], v["city"], v["anycast"]), ("pop", "Toronto", True))

    def test_how_says_why_a_shrug_was_dropped(self):
        how = " ".join(pewpath.place(dict(geo={"lat": 39.10, "lon": -94.58, "radius": 20, "city": "Kansas City"}, asn=16509))["how"])
        self.assertIn("Kansas", how)
        self.assertIn("0,0", " ".join(pewpath.place(dict(geo={"lat": 0, "lon": 0}))["how"]))


class PathTest(unittest.TestCase):
    TOR = {"lat": 43.65, "lon": -79.38, "radius": 20, "city": "Toronto", "cc": "CA"}
    JKT = {"lat": -6.21, "lon": 106.84, "radius": 20, "city": "Jakarta", "cc": "ID"}

    def hops(self, *specs):
        return [dict(s, ttl=n + 1, ip=f"192.0.2.{n + 1}") for n, s in enumerate(specs)]

    def test_the_path_checks_reach_the_hops_fact(self):
        out = pewpath.place_path(self.hops({"rtt": 1.0, "geo": self.TOR}, {"rtt": 7.0, "geo": self.TOR}, {"rtt": 22.0, "geo": self.JKT}))
        v = out["hops"][2]["place"]["value"]
        self.assertEqual((v["at"], v["unplaced"], v["rejected"]["city"]), (None, True, "Jakarta"))
        self.assertEqual(out["path"]["path"], [[-79.38, 43.65]])
        self.assertEqual(out["path"]["tail"], 1)
        self.assertEqual(out["path"]["hops"][0][0]["how"], ["GeoIP: Toronto ±20 km"])

    def test_an_earlier_rejection_is_judged_again_from_the_record(self):
        saved = self.hops({"rtt": 250.0, "geo": None, "geo_rejected": dict(self.JKT), "geo_src": "rtt"})
        v = pewpath.place_path(saved, home=TORONTO)["hops"][0]["place"]["value"]
        self.assertEqual(v["city"], "Jakarta")   # 250 ms from Toronto can reach Jakarta

    def test_a_same_network_neighbour_raises_the_confidence_in_the_fact(self):
        near = {"lat": 43.7, "lon": -79.4, "radius": 20, "city": "North York", "cc": "CA"}
        out = pewpath.place_path(self.hops({"asn": 6939, "name": HE_NAME, "geo": LAUDERDALE}, {"asn": 6939, "geo": near}))
        self.assertEqual([h["place"]["confidence"] for h in out["hops"]], ["high", "medium"])

    def test_an_anycast_networks_router_with_only_geoip_is_not_a_point_on_the_path(self):
        out = pewpath.place_path(self.hops({"rtt": 1.0, "geo": self.TOR}, {"rtt": 3.0, "asn": 13335, "geo": dict(PARIS)}))
        self.assertEqual(out["path"]["path"], [[-79.38, 43.65]])
        self.assertIsNone(out["hops"][1]["place"]["value"]["at"])

    def test_a_big_providers_router_in_kansas_city_with_a_kansas_city_name_is_placed_by_the_name(self):
        kc = {"lat": 39.10, "lon": -94.58, "radius": 50, "cc": "US", "city": "Kansas City"}
        fact = pewpath.place({"geo": kc, "asn": 16509, "name": "be2.mci01.example.com"})
        self.assertEqual((fact["value"]["via"], fact["value"]["city"], fact["confidence"]), ("name", "Kansas City", "high"))
        self.assertEqual((fact["value"]["rule"], fact["how"]), ("IATA code", ["name: Kansas City (IATA code)"]))
        hop = pewpath.place_path([{"ip": "198.51.100.1", "asn": 16509, "name": "be2.mci01.example.com", "geo": dict(kc)}])["hops"][0]
        self.assertEqual((hop["place"], hop["geo_src"]), (fact, "IATA code"))
        nameless = pewpath.place({"geo": kc, "asn": 16509})
        self.assertTrue(nameless["value"]["unplaced"])

    def test_a_single_site_networks_router_is_a_point_on_the_path(self):
        out = pewpath.place_path(self.hops({"asn": 393220, "geo": dict(US)}, {"asn": 393220, "geo": {"lat": 0.0, "lon": 0.0}}))
        self.assertEqual(out["path"]["path"], [[-121.89, 37.34]])
        for hop in out["hops"]:
            self.assertEqual((hop["place"]["value"]["via"], hop["geo"]["city"], hop["geo_src"]), ("asn", "San Jose", "geoip"))

    def test_an_exchange_or_a_name_places_an_anycast_networks_router_whatever_geoip_says(self):
        ix = {"name": "DE-CIX Frankfurt", "city": "Frankfurt", "country": "DE"}
        for geo in (PARIS, US):   # a city-level GeoIP answer changes nothing: the network is anycast either way
            out = pewpath.place_path(self.hops({"asn": 13335, "geo": dict(geo), "ix": ix},
                                               {"asn": 13335, "geo": dict(geo), "name": "ae1.yto20.example.net"}))
            self.assertEqual([h["place"]["value"]["via"] for h in out["hops"]], ["ix", "name"])
            self.assertEqual(out["path"]["path"], [h["place"]["value"]["at"] for h in out["hops"]])

    def test_a_rejected_hop_keeps_its_record_so_a_second_run_agrees(self):
        ix = {"name": "DE-CIX Frankfurt", "city": "Frankfurt", "country": "DE"}
        first = pewpath.place_path(self.hops({"rtt": 2.0, "geo": dict(US), "ix": ix, "name": "ae1.yto20.example.net"}), home=TORONTO)["hops"]
        self.assertEqual((first[0]["place"]["value"]["at"], first[0]["geo_rejected"]), (None, US))   # not the Frankfurt it derived
        again = pewpath.place_path(first, home=TORONTO)["hops"]
        self.assertEqual(again[0]["place"], first[0]["place"])
        bare = pewpath.place_path(self.hops({"rtt": 2.0, "ix": ix}), home=TORONTO)["hops"][0]
        self.assertNotIn("geo_rejected", bare)   # there was no record to keep

    def test_an_empty_or_unplaceable_trace_has_no_path(self):
        self.assertEqual(pewpath.place_path([]), {"hops": [], "path": None})


if __name__ == "__main__":
    unittest.main()


class StaleAkamaiTest(unittest.TestCase):
    @staticmethod
    def hop(ttl, name, rtt, lat, lon, city, src=None):
        return {"ttl": ttl, "ip": f"23.0.0.{ttl}", "name": name, "rtt": rtt, "asn": 20940, "geo_src": src,
                "geo": {"lat": lat, "lon": lon, "radius": 20, "city": city, "cc": "X"}}

    def test_a_name_saved_by_an_older_run_is_judged_again(self):
        # saved as Toronto by the "tor" in a rack name, before the fabric rule read the site (tyo02) instead
        h = self.hop(20, "lo1.r21b.tor02.tyo02.fab.netarch.akamai.com", 266, 43.65, -79.38, "Toronto", "hostname")
        got = pewpath.place_path([h])["hops"][0]["place"]["value"]
        self.assertEqual((got["via"], got["city"]), ("name", "Tokyo"))

    def test_a_stale_geoip_hop_after_a_named_one_is_dropped_when_its_reply_came_too_soon(self):
        tokyo = self.hop(13, "ae13.r02.tyo03.icn.netarch.akamai.com", 234, 35.68, 139.69, "Tokyo", "IATA code")
        tempe = self.hop(21, "a23-206-5-233.deploy.static.akamaitechnologies.com", 231, 33.42, -111.91, "Tempe")
        out = pewpath.place_path([tokyo, tempe])
        self.assertEqual(out["hops"][1]["place"]["value"]["via"], "unplaced")
        self.assertIn("path reply times rule it out", out["hops"][1]["place"]["how"])
        self.assertEqual(out["path"]["path"], [[139.69, 35.68]])

    def test_a_plausible_far_hop_stays(self):
        tokyo = self.hop(13, "ae13.r02.tyo03.icn.netarch.akamai.com", 234, 35.68, 139.69, "Tokyo", "IATA code")
        tempe = self.hop(21, "a23-206-5-233.deploy.static.akamaitechnologies.com", 330, 33.42, -111.91, "Tempe")   # 96 ms later
        self.assertEqual(pewpath.place_path([tokyo, tempe])["hops"][1]["place"]["value"]["city"], "Tempe")


class HetznerTest(unittest.TestCase):
    def test_hetzner_without_a_city_is_placed_in_germany_at_low_confidence(self):
        f = pewpath.place({"asn": 24940, "geo": {"cc": "DE", "radius": 1000}})
        self.assertEqual((f["value"]["via"], f["value"]["city"], f["value"]["cc"], f["confidence"]), ("asn", "Nuremberg", "DE", "low"))
        self.assertIn("Germany", f["how"][0])

    def test_a_real_geoip_city_wins(self):
        geo = {"lat": 60.17, "lon": 24.94, "radius": 20, "city": "Helsinki", "cc": "FI"}
        self.assertEqual(pewpath.place({"asn": 24940, "geo": geo})["value"]["city"], "Helsinki")

    def test_a_hints_pin_can_carry_its_own_confidence_and_wording(self):
        import json
        import os
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "h.json")
            json.dump({"asn": {"64500": {"city": "Toronto", "cc": "CA", "confidence": "high", "note": "AS64500 is one office"}}}, open(path, "w"))
            f = pewpath.place({"asn": 64500, "geo": {"cc": "CA", "radius": 1000}}, hints=pewpath.load([path]))
        self.assertEqual((f["confidence"], f["how"]), ("high", ["AS64500 is one office"]))


LIVE = {"source": "Live API", "kind": "live", "age": 3600, "weight": 1.9, "lat": 48.85, "lon": 2.35, "radius": 20,
        "city": "Paris", "cc": "FR", "chosen": True}
STALE = {"source": "Old DB", "kind": "file", "age": 36000000, "weight": 0.1, "lat": 37.98, "lon": 23.73, "radius": 50}   # Athens


class WeightedVotesTest(unittest.TestCase):
    def fact(self, votes, geo=PARIS, **ev):
        return pewpath.place(dict(ev, geo=dict(geo, geo_votes=votes), asn=64500, ip="198.51.100.7"))

    def test_a_fresh_trusted_fix_is_medium_on_its_own(self):
        f = self.fact([LIVE])
        self.assertEqual((f["value"]["city"], f["confidence"]), ("Paris", "medium"))
        self.assertEqual(f["how"], ["GeoIP: Paris ±20 km", "Live API (live, 1h): 20 km, trusted source"])

    def test_a_stale_file_far_away_is_named_and_ignored(self):
        f = self.fact([LIVE, STALE])
        self.assertEqual(f["confidence"], "medium")
        self.assertIn("Old DB (file, 417d) disagrees by 2,096 km, ignored", f["how"])

    def test_the_same_fix_without_weights_is_as_before(self):
        plain = [{k: v for k, v in LIVE.items() if k in ("lat", "lon")}, {"lat": 37.98, "lon": 23.73}]
        self.assertEqual(self.fact(plain)["confidence"], "low")   # spread, no agreement
        self.assertEqual(self.fact(plain[:1])["confidence"], "low")
        agree = plain[:1] + [{"lat": 48.9, "lon": 2.3}]
        self.assertEqual(self.fact(agree)["confidence"], "medium")
        self.assertNotIn("trusted source", " ".join(self.fact(agree)["how"]))

    def test_only_stale_votes_behave_as_before(self):
        near = dict(STALE, lat=48.9, lon=2.3)
        self.assertEqual(self.fact([near])["confidence"], "low")
        self.assertEqual(self.fact([STALE, near])["confidence"], "low")
        self.assertEqual(self.fact([dict(STALE, weight=1.4, chosen=True), near])["confidence"], "low")

    def test_a_coarse_or_wide_fix_is_not_trusted(self):
        wide = dict(LIVE, radius=400)
        self.assertEqual(self.fact([wide], geo=dict(PARIS, radius=400))["confidence"], "low")
        nocity = {k: v for k, v in LIVE.items() if k not in ("radius", "city")}
        self.assertEqual(self.fact([nocity], geo={"lat": 48.85, "lon": 2.35, "cc": "FR"})["confidence"], "low")
        nor = {k: v for k, v in LIVE.items() if k != "radius"}   # no radius, but it names a city
        self.assertEqual(self.fact([nor], geo={k: v for k, v in PARIS.items() if k != "radius"})["confidence"], "medium")

    def test_a_fast_ping_still_rules_a_trusted_fix_out(self):
        f = self.fact([LIVE], rtt=2.0, home=TORONTO)
        self.assertEqual((f["value"]["at"], f["confidence"]), (None, "low"))
        self.assertTrue(f["value"]["ping_bad"])

    def test_a_name_rule_beats_a_trusted_fix(self):
        nyc = dict(LIVE, lat=40.71, lon=-74.0, city="New York", cc="US")
        f = self.fact([nyc], geo={"lat": 40.71, "lon": -74.0, "radius": 20, "cc": "US", "city": "New York"},
                      name="core1.fra1.example.net")
        self.assertEqual((f["value"]["via"], f["value"]["city"], f["confidence"]), ("name", "Frankfurt", "high"))

    def test_a_trusted_kansas_guess_is_still_dropped_for_a_big_provider(self):
        kc = dict(LIVE, lat=39.1, lon=-94.58, city="Kansas City", cc="US")
        f = pewpath.place({"asn": 15169, "ip": "203.0.113.9", "geo": dict(kc, geo_votes=[kc])})
        self.assertIsNone(f["value"]["at"])
        self.assertEqual((f["value"]["rejected"]["city"], f["confidence"]), ("Kansas City", "low"))

    def test_unknown_keys_and_odd_weights_are_ignored(self):
        odd = [dict(LIVE, weight="high", extra=1), dict(STALE, weight=True)]
        self.assertEqual(self.fact(odd)["confidence"], "low")

    def test_a_resold_block_stays_low(self):
        f = pewpath.place({"asn": 64999, "ip": "198.51.100.7", "geo": dict(PARIS, asn=64500, geo_votes=[LIVE])})
        self.assertEqual(f["confidence"], "low")


class NeverRaisesTest(unittest.TestCase):
    """A ping that rules out a place whose record carries no readable source label used to raise IndexError."""

    def test_an_unlabelled_record_ruled_out_by_a_ping_is_unplaced_with_a_reason(self):
        ev = dict(geo={"lat": 48.85, "lon": 2.35, "loc_src": "weird"}, rtt=0.5, home=TORONTO, ip="198.51.100.7")
        f = pewpath.place(ev)
        self.assertIsNone(f["value"]["at"])
        self.assertEqual(f["how"], ["record placed by weird", "0.5 ms ping rules that out"])
        g = pewpath.place(dict(ev, route=[-75.7, 45.4]))
        self.assertEqual((g["value"]["via"], g["value"]["at"]), ("traceroute", [-75.7, 45.4]))
        hop = pewpath.place_path([dict(ev, ttl=1)], home=TORONTO)["hops"][0]
        self.assertTrue(hop["place"]["how"])

    def test_combinations_of_hop_fields_never_raise(self):
        import itertools
        geos = [None, {}, {"cc": "FR"}, {"lat": 48.85, "lon": 2.35}, dict(PARIS), dict(PARIS, loc_src="registry"),
                dict(PARIS, loc_src="hint"), dict(PARIS, loc_src="weird"), dict(PARIS, edge=True), dict(PARIS, anycast=True),
                dict(PARIS, cdn="x"), dict(PARIS, geo_votes=[dict(LIVE)]), dict(PARIS, geo_votes=[{"lat": 48.85, "lon": 2.35}])]
        for g, name, asn, rtt, src in itertools.product(geos, (None, "core1.fra1.example.net"), (None, 64500, 15169, 13335),
                                                       (None, 0.5, 2.0, 80.0), (None, "geoip", "name", "ix")):
            hop = {"ttl": 1, "ip": "198.51.100.7", "geo": g, "name": name, "asn": asn, "rtt": rtt}
            if src:
                hop["geo_src"] = src
            with self.subTest(hop=hop):
                self.assertTrue(pewpath.place(dict(hop, home=TORONTO))["how"])
                pewpath.place_path([hop], home=TORONTO)
                pewpath.place_path([hop, dict(hop, ttl=2)], home=None)


class MicrosoftBackboneTest(unittest.TestCase):
    """Halifax, an unnamed-by-GeoIP Cork, London: the Microsoft headquarters fix must not place a backbone router."""
    HOME = [-79.38, 43.65]

    @staticmethod
    def hop(ttl, name, rtt, ip, geo=None):
        return {"ttl": ttl, "name": name, "ip": ip, "asn": 8075, "rtt": rtt, "geo": geo or {}}

    def path(self, cork_name):
        redmond = {"lat": 47.67, "lon": -122.12, "city": "Redmond", "cc": "US", "loc_src": "geoip"}
        hops = [self.hop(13, "be3.owr02.yhz30.ntwk.msn.net", 84.0, "203.0.113.1"),
                self.hop(14, cork_name, 83.7, "203.0.113.2", redmond),
                self.hop(17, "be7.owr02.lon24.ntwk.msn.net", 85.0, "203.0.113.3")]
        return pewpath.place_path(hops, home=self.HOME)["hops"]

    def test_the_site_code_places_the_hop_in_cork(self):
        v = self.path("be2.ibr01.ork30.ntwk.msn.net")[1]["place"]["value"]
        self.assertEqual((v["via"], v["city"], v["cc"]), ("name", "Cork", "IE"))

    def test_an_unknown_site_code_is_never_the_geoip_headquarters(self):
        v = self.path("be2.ibr01.zzz30.ntwk.msn.net")[1]["place"]["value"]
        self.assertNotEqual(v.get("city"), "Redmond")
        self.assertIsNone(v["at"])


class HeadquartersFallbackTest(unittest.TestCase):
    """GeoIP often answers a big provider's registration city for any of its addresses: that is no evidence."""
    REDMOND = {"lat": 47.67, "lon": -122.12, "city": "Redmond", "cc": "US", "loc_src": "geoip"}
    TORONTO = [-79.38, 43.65]

    def place(self, geo=None, name=None, asn=8075, **more):
        return pewpath.place(dict({"asn": asn, "name": name, "ip": "203.0.113.7", "geo": geo or self.REDMOND}, **more))

    def test_a_headquarters_fix_is_dropped_for_each_provider(self):
        for asn, city, lat, lon in ((8075, "Redmond", 47.67, -122.12), (15169, "Mountain View", 37.39, -122.08),
                                    (32934, "Menlo Park", 37.45, -122.18), (16509, "Seattle", 47.61, -122.33),
                                    (16276, "Roubaix", 50.69, 3.17)):
            f = self.place({"lat": lat, "lon": lon, "city": city, "cc": "XX", "loc_src": "geoip"}, asn=asn)
            self.assertIsNone(f["value"]["at"], city)
            self.assertEqual(f["value"]["rejected"]["city"], city)
            self.assertEqual(f["confidence"], "low")

    def test_the_route_stands_in_for_the_dropped_fix(self):
        f = self.place(route=[-63.58, 44.65])
        self.assertEqual((f["value"]["via"], f["value"]["at"], f["confidence"]), ("traceroute", [-63.58, 44.65], "low"))

    def test_other_networks_and_other_cities_are_left_alone(self):
        self.assertIsNotNone(self.place(asn=64500)["value"]["at"])   # not a listed provider
        paris = {"lat": 48.85, "lon": 2.35, "city": "Paris", "cc": "FR", "loc_src": "geoip"}
        self.assertIsNotNone(self.place(paris)["value"]["at"])
        self.assertIsNotNone(self.place(dict(self.REDMOND, loc_src="cloud"))["value"]["at"])   # a published range stands

    def test_a_name_that_agrees_keeps_it(self):
        sea = {"lat": 47.61, "lon": -122.33, "city": "Seattle", "cc": "US", "loc_src": "geoip"}
        f = self.place(sea, name="be1.rwa01.sea24.ntwk.msn.net")
        self.assertEqual(f["value"]["via"], "name")

    def test_a_fast_reply_from_nearby_keeps_it_and_a_far_one_does_not(self):
        near = self.place(home=[-122.3, 47.6], rtt=3.0)
        self.assertEqual(near["value"]["via"], "geoip")
        far = self.place(home=self.TORONTO, rtt=3.0)
        self.assertIsNone(far["value"]["at"])

    def test_the_path_geometry_still_applies(self):
        hops = [{"ttl": 1, "name": "be3.owr02.yhz30.ntwk.msn.net", "ip": "203.0.113.1", "asn": 8075, "rtt": 84.0, "geo": {}},
                {"ttl": 2, "name": "", "ip": "203.0.113.2", "asn": 8075, "rtt": 83.7, "geo": dict(self.REDMOND)},
                {"ttl": 3, "name": "be7.owr02.lon24.ntwk.msn.net", "ip": "203.0.113.3", "asn": 8075, "rtt": 85.0, "geo": {}}]
        mid = pewpath.place_path(hops, home=self.TORONTO)["hops"][1]["place"]["value"]
        self.assertNotEqual(mid.get("city"), "Redmond")
        self.assertIsNone(mid["at"])   # unplaced, as a Kansas guess is: the path drawing joins its neighbours

    def test_describe_ip_drops_it_too(self):
        d = pewpath.describe_ip("203.0.113.7", asn=8075, geo=dict(self.REDMOND))
        self.assertNotIn("place", d)
