import unittest

from pewpath import hops as pewpath


def hop(ttl, asn=None, **kw):
    return dict(ttl=ttl, ip=f"192.0.2.{ttl}", asn=asn, **kw)


class SharedExchangesTest(unittest.TestCase):
    NAMES = {1: {"DE-CIX Frankfurt", "AMS-IX", "LINX"}, 2: {"AMS-IX", "DE-CIX Frankfurt"}, 3: set()}

    def guess(self, hops):
        return [h.get("ix_guess") for h in pewpath.annotate_shared_ixs(hops, lambda a: self.NAMES[a])]

    def test_exchanges_both_networks_are_members_of(self):
        self.assertEqual(self.guess([hop(1, 1), hop(2, 1), hop(3, 2), hop(4, 3)]),
                         [None, None, ["AMS-IX", "DE-CIX Frankfurt"], None])   # AS3 is a member of none

    def test_a_hop_on_the_exchange_lan_already_says_where(self):
        self.assertEqual(self.guess([hop(1, 1), hop(2, ix={"name": "AMS-IX"}), hop(3, 2)]), [None, None, None])

    def test_an_earlier_exchange_hop_does_not_carry_over(self):
        hops = [hop(1, 1), hop(2, ix={"name": "LINX"}), hop(3, 2), hop(4, 1), hop(5, 2)]
        self.assertEqual(self.guess(hops)[4], ["AMS-IX", "DE-CIX Frankfurt"])


class KansasTest(unittest.TestCase):
    def hop(self, **kw):
        return dict({"ttl": 5, "ip": "198.51.100.9", "name": None, "asn": 16509,
                     "geo": {"lat": 39.10, "lon": -94.58, "radius": 20, "city": "Kansas City", "cc": "US"}}, **kw)

    def test_a_big_providers_router_is_not_placed_on_kansas_city(self):
        h = pewpath.refine_hop_geo(self.hop())
        self.assertIsNone(h["geo"])
        self.assertEqual((h["geo_src"], h["geo_rejected"]["city"]), ("kansas", "Kansas City"))

    def test_a_saved_trace_is_checked_too(self):
        h = pewpath.set_geo_conf(self.hop(geo_src="geoip"))
        self.assertEqual((h["geo"], h["geo_src"]), (None, "kansas"))

    def test_other_networks_and_named_routers_keep_their_place(self):
        self.assertIsNotNone(pewpath.refine_hop_geo(self.hop(asn=64500))["geo"])
        h = pewpath.refine_hop_geo(self.hop(name="ae1.mci1.example.net"))   # a name that says Kansas City
        self.assertIsNotNone(h["geo"])


class HopPlacementTest(unittest.TestCase):
    def test_exchange_hop_is_placed_at_the_exchange_not_its_owners_hq(self):
        h = pewpath.refine_hop_geo(hop(5, 64500, geo={"lat": 37.75, "lon": -97.8, "radius": 1000, "cc": "US"},
                                         ix={"name": "DE-CIX Frankfurt", "city": "Frankfurt", "country": "DE"}))
        self.assertEqual((h["geo"]["city"], h["geo"]["cc"], h["geo_src"]), ("Frankfurt", "DE", "ix"))

    def test_a_precise_fix_on_an_exchange_hop_is_kept(self):
        h = pewpath.refine_hop_geo(hop(5, geo={"lat": 50.1, "lon": 8.7, "radius": 10, "city": "Frankfurt am Main"},
                                         ix={"name": "DE-CIX Frankfurt", "city": "Frankfurt", "country": "DE"}))
        self.assertEqual(h["geo_src"], "geoip")

    def test_a_strong_name_beats_a_precise_but_wrong_geoip_fix(self):
        name = "hundredgige0-0-0-7.core3.tor2.he.net"
        lauderdale = {"lat": 26.139, "lon": -80.121, "radius": 5, "cc": "US", "city": "Fort Lauderdale"}
        h = pewpath.refine_hop_geo(hop(9, name=name, geo=dict(lauderdale)))
        self.assertEqual((h["geo"]["city"], h["geo"]["cc"]), ("Toronto", "CA"))
        # agreeing, trusted-source and weak-name cases leave GeoIP alone
        near = {"lat": 43.7, "lon": -79.4, "radius": 5, "cc": "CA", "city": "North York"}
        self.assertEqual(pewpath.refine_hop_geo(hop(9, name=name, geo=dict(near)))["geo_src"], "geoip")
        self.assertEqual(pewpath.refine_hop_geo(hop(9, name=name, geo=dict(lauderdale, loc_src="hint")))["geo_src"], "geoip")
        weak = pewpath.refine_hop_geo(hop(9, name="chi-bb2.example.net", geo=dict(lauderdale)))
        self.assertEqual(weak["geo"]["city"], "Fort Lauderdale")

    def test_a_name_beats_a_fix_in_the_next_town_but_not_a_neighbouring_suburb(self):
        lanark = {"lat": 42.1, "lon": -89.95, "radius": 5, "cc": "US", "city": "Lanark"}   # 180 km from Chicago
        self.assertEqual(pewpath.refine_hop_geo(hop(4, name="core1.chicago.example.net", geo=dict(lanark)))["geo"]["city"], "Chicago")
        oak = {"lat": 37.80, "lon": -122.27, "radius": 5, "cc": "US", "city": "Oakland"}     # 60 km from San Jose
        h = pewpath.refine_hop_geo(hop(4, name="core1.sjc1.example.net", geo=dict(oak)))
        self.assertEqual((h["geo"]["city"], h["geo_src"]), ("Oakland", "geoip"))

    def test_he_site_codes(self):
        h = pewpath.refine_hop_geo(hop(3, name="100ge0-36.core1.ash1.he.net", geo={"cc": "US", "radius": 1000,
                                                                                    "lat": 37.75, "lon": -97.8}))
        self.assertEqual(h["geo"]["city"], "Ashburn")

    def test_explicit_hints_are_used_and_do_not_leak(self):
        import json
        import os
        import tempfile

        from pewpath import hints
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "x.json")
            with open(p, "w") as fh:
                json.dump({"hostname": [{"pattern": "^zz-(\\d+)\\.", "map": {"7": "Toronto"}}]}, fh)
            mine = hints.load([p])
        coarse = {"cc": "DE", "radius": 1000, "lat": 51.0, "lon": 9.0}
        self.assertEqual(pewpath.refine_hop_geo(hop(1, name="zz-7.example.net", geo=dict(coarse)), mine)["geo"]["city"], "Toronto")
        self.assertEqual(pewpath.refine_hop_geo(hop(1, name="zz-7.example.net", geo=dict(coarse)))["geo_src"], "geoip")
        r = pewpath.placed_path([hop(1, name="zz-7.example.net", geo=dict(coarse))], mine)
        self.assertEqual(r["hops"][0][0]["city"], "Toronto")

    def test_path_counts_the_hops_after_the_last_placed_one(self):
        far = {"lat": 37.75, "lon": -97.8, "radius": 1000, "cc": "US"}      # a centroid: skipped
        ams = {"lat": 52.37, "lon": 4.9, "radius": 20, "city": "Amsterdam", "cc": "NL"}
        r = pewpath.placed_path([hop(1, geo=far), hop(2, geo=ams), hop(3, geo=ams), hop(4), hop(5, geo=far)])
        self.assertEqual((r["tail"], len(r["path"]), [x["ttl"] for x in r["hops"][0]]), (2, 1, [2, 3]))
        self.assertIsNone(pewpath.placed_path([hop(1, geo=far)]))


class ImpossibleGeoTest(unittest.TestCase):
    TOR = {"lat": 43.65, "lon": -79.38, "radius": 20, "city": "Toronto", "cc": "CA"}
    CHI = {"lat": 41.88, "lon": -87.63, "radius": 20, "city": "Chicago", "cc": "US"}
    JKT = {"lat": -6.21, "lon": 106.84, "radius": 20, "city": "Jakarta", "cc": "ID"}

    def test_a_hop_the_round_trip_times_rule_out_is_unplaced(self):
        # a 22 ms reply cannot come from Jakarta when a 7 ms hop on the same path is in Toronto
        hops = [hop(1, rtt=1.0, geo=dict(self.TOR)), hop(8, rtt=7.0, geo=dict(self.TOR)), hop(9, rtt=22.0, geo=dict(self.JKT)),
                hop(10, rtt=24.0, geo=dict(self.CHI))]
        pewpath.drop_impossible_geo(hops)
        self.assertEqual([h.get("geo_src") for h in hops], [None, None, "rtt", None])
        self.assertIsNone(hops[2]["geo"])
        self.assertEqual(hops[2]["geo_rejected"]["city"], "Jakarta")

    def test_a_two_hop_tie_unplaces_the_slower_reply(self):
        hops = [hop(1, rtt=22.0, geo=dict(self.JKT)), hop(2, rtt=7.0, geo=dict(self.TOR))]
        pewpath.drop_impossible_geo(hops)
        self.assertEqual([h.get("geo_src") for h in hops], ["rtt", None])

    def test_a_tie_keeps_the_placement_a_name_chose(self):
        # Columbus came from a router name, Jakarta from GeoIP alone, and the Jakarta reply is the faster one
        hops = [hop(1, rtt=20.0, geo=dict(self.JKT), geo_src="geoip"), hop(2, rtt=87.0, geo=dict(self.CHI), geo_src="hostname")]
        pewpath.drop_impossible_geo(hops)
        self.assertEqual([h.get("geo_src") for h in hops], ["rtt", "hostname"])

    def test_a_tie_keeps_a_trusted_source_even_without_a_geo_src(self):
        hops = [hop(1, rtt=20.0, geo=dict(self.JKT)), hop(2, rtt=87.0, geo=dict(self.CHI, loc_src="cloud"))]
        pewpath.drop_impossible_geo(hops)
        self.assertEqual([h.get("geo_src") for h in hops], ["rtt", None])

    def test_country_centroids_and_anycast_claim_nothing(self):
        centroid = {"lat": 37.75, "lon": -97.8, "radius": 1000, "cc": "US"}
        hops = [hop(1, rtt=1.0, geo=dict(self.TOR)), hop(2, rtt=1.0, geo=centroid), hop(3, rtt=1.0, geo=dict(self.JKT, anycast=True))]
        pewpath.drop_impossible_geo(hops)
        self.assertEqual([h.get("geo_src") for h in hops], [None] * 3)

    def test_a_plausible_path_is_untouched(self):
        hops = [hop(1, rtt=1.0, geo=dict(self.TOR)), hop(2, rtt=15.0, geo=dict(self.CHI)), hop(3, rtt=180.0, geo=dict(self.JKT))]
        self.assertEqual(pewpath.drop_impossible_geo([dict(h) for h in hops]), hops)

    def test_hops_without_rtt_or_placement_are_left_alone(self):
        hops = [hop(1, rtt=1.0, geo=dict(self.TOR)), hop(2, geo=dict(self.JKT)), hop(3, rtt=2.0), hop(4, rtt=0.0, geo=dict(self.JKT))]
        pewpath.drop_impossible_geo(hops)
        self.assertEqual([h.get("geo_src") for h in hops], [None] * 4)

    def test_placed_path_skips_a_rejected_hop(self):
        hops = [hop(1, rtt=1.0, geo=dict(self.TOR)), hop(2, rtt=7.0, geo=dict(self.TOR)), hop(3, rtt=22.0, geo=dict(self.JKT))]
        pewpath.drop_impossible_geo(hops)
        r = pewpath.placed_path(hops)
        self.assertEqual([h["ttl"] for h in r["hops"][0]], [1, 2])


class OriginBoundTest(unittest.TestCase):
    SF = (37.77, -122.42)
    LON = {"lat": 51.5, "lon": -0.13, "radius": 20, "city": "London", "cc": "GB"}
    SEA = {"lat": 47.6, "lon": -122.3, "radius": 20, "city": "Seattle", "cc": "US"}

    def test_a_reply_cannot_come_from_further_than_light_allows_from_the_origin(self):
        hops = [hop(1, rtt=5.0, geo=dict(self.LON)), hop(2, rtt=100.0, geo=dict(self.SEA))]
        pewpath.drop_impossible_geo(hops)                      # a slow neighbour makes the pair possible
        self.assertEqual([h.get("geo_src") for h in hops], [None, None])
        pewpath.drop_impossible_geo(hops, origin=self.SF)
        self.assertEqual([h.get("geo_src") for h in hops], ["rtt", None])
        self.assertEqual(hops[0]["geo_rejected"]["city"], "London")

    def test_a_plausible_but_stretched_path_is_kept(self):
        # Seattle at 18 ms is 1100 km away of 1800 allowed; only the physical bound rejects, never a stretch factor
        hops = [hop(1, rtt=11.0, geo=dict(self.SEA))]
        pewpath.drop_impossible_geo(hops, origin=self.SF)
        self.assertIsNone(hops[0].get("geo_src"))

    def test_placed_path_passes_origin_on(self):
        hops = [hop(1, rtt=5.0, geo=dict(self.LON)), hop(2, rtt=100.0, geo=dict(self.SEA))]
        r = pewpath.placed_path(hops, origin=self.SF)
        self.assertEqual([x[0]["city"] for x in r["hops"]], ["Seattle"])


class GeoConfidenceTest(unittest.TestCase):
    NYC = {"lat": 40.7, "lon": -74.0, "radius": 5, "cc": "US", "city": "New York"}

    def conf(self, **kw):
        return pewpath.refine_hop_geo(hop(5, **kw)).get("geo_conf")

    def test_plain_geoip_of_a_router_is_low(self):
        self.assertEqual(self.conf(geo=dict(self.NYC)), "low")
        self.assertEqual(self.conf(name="ae1.core.example.net", geo=dict(self.NYC)), "low")

    def test_a_name_exchange_or_trusted_source_is_high(self):
        coarse = {"lat": 37.75, "lon": -97.8, "radius": 1000, "cc": "US"}
        self.assertEqual(self.conf(name="core1.yto20.example.net", geo=dict(coarse)), "high")
        self.assertEqual(self.conf(geo=dict(coarse), ix={"name": "NYIIX", "city": "New York", "country": "US"}), "high")
        self.assertEqual(self.conf(geo=dict(self.NYC, loc_src="cloud")), "high")

    def test_a_name_that_agrees_with_geoip_confirms_it(self):
        self.assertEqual(self.conf(name="core1.nyc2.example.net", geo=dict(self.NYC)), "high")
        # ...and one that overrides it is high too
        self.assertEqual(self.conf(name="core1.chicago.example.net", geo=dict(self.NYC)), "high")

    def test_no_placement_no_confidence(self):
        self.assertNotIn("geo_conf", pewpath.refine_hop_geo(hop(5)))
        hops = [hop(1, rtt=1.0, geo=dict(self.NYC)), hop(2, rtt=1.0, geo={"lat": -6.2, "lon": 106.8, "radius": 5, "city": "Jakarta"})]
        pewpath.drop_impossible_geo([pewpath.refine_hop_geo(h) for h in hops])
        self.assertTrue(all("geo_conf" not in h for h in hops if h["geo_src"] == "rtt"))

    def test_databases_that_agree_make_plain_geoip_medium_and_a_spread_keeps_it_low(self):
        near = [{"lat": 40.7, "lon": -74.0}, {"lat": 40.9, "lon": -73.8}]
        far = [{"lat": 40.7, "lon": -74.0}, {"lat": 51.5, "lon": -0.1}]
        self.assertEqual(self.conf(geo=dict(self.NYC, geo_votes=near)), "medium")
        self.assertEqual(self.conf(geo=dict(self.NYC, geo_votes=far)), "low")
        self.assertEqual(self.conf(geo=dict(self.NYC, geo_votes=near[:1])), "low")        # one database proves nothing
        self.assertEqual(self.conf(geo=dict(self.NYC, geo_votes=near, asn=64500), asn=64999), "low")   # resold block
        self.assertEqual(self.conf(geo=dict(self.NYC, geo_votes=near, asn=64500), asn=64500), "medium")
        # a name still outranks the vote
        self.assertEqual(self.conf(name="core1.nyc2.example.net", geo=dict(self.NYC, geo_votes=far)), "high")

    def test_a_same_network_neighbour_corroborates_but_does_not_lend_a_place(self):
        lax = {"lat": 34.05, "lon": -118.24, "radius": 5, "cc": "US", "city": "Los Angeles"}
        pas = {"lat": 34.15, "lon": -118.14, "radius": 5, "cc": "US", "city": "Pasadena"}
        hops = [hop(1, 64500, name="core1.lax1.example.net", geo=dict(lax)), hop(2, 64500, geo=dict(pas)),
                hop(3, 64501, geo=dict(pas)), hop(4, 64500, geo=dict(self.NYC))]
        for h in hops:
            pewpath.refine_hop_geo(h)
        pewpath.corroborate_geo(hops)
        self.assertEqual([h["geo_conf"] for h in hops], ["high", "medium", "low", "low"])   # other network, far away: unchanged
        self.assertEqual(hops[3]["geo"]["city"], "New York")
        self.assertEqual(pewpath.corroborate_geo([hop(1, geo=dict(pas))])[0].get("geo_conf"), None)

    def test_placed_path_reports_it(self):
        coarse = {"cc": "DE", "radius": 1000, "lat": 51, "lon": 9}
        r = pewpath.placed_path([hop(1, geo=dict(self.NYC)), hop(2, name="core1.fra1.example.net", geo=coarse)])
        self.assertEqual([x[0]["geo_conf"] for x in r["hops"]], ["low", "high"])


if __name__ == "__main__":
    unittest.main()
