import unittest

import pewpath
from pewpath import placement

POPS = {"cloudflare": {"lat": 43.7, "lon": -79.4, "city": "Toronto"}}
US = {"lat": 37.7, "lon": -97.8, "radius": 1000, "cc": "US"}   # a country centroid


class PlaceHostTest(unittest.TestCase):
    def v(self, geo, asn=None, **kw):
        return placement.place_host(geo, asn, **kw)["value"]

    def test_anycast_uses_the_pop_that_serves_you(self):
        v = self.v(dict(US, anycast="cloudflare"), pops=POPS)
        self.assertEqual((v["via"], v["at"], v["unplaced"]), ("pop", [-79.4, 43.7], False))
        v = self.v(US, 13335, pops=POPS, pop_asn={13335: "cloudflare"})
        self.assertEqual(v["via"], "pop")
        v = self.v(US, 13335)   # anycast by ASN, PoP unknown
        self.assertEqual((v["via"], v["anycast"], v["at"], v["unplaced"]), ("anycast", True, None, False))

    def test_country_level_is_unplaced_unless_edge_or_routed(self):
        v = self.v(US, 64500)
        self.assertEqual((v["via"], v["unplaced"], v["coarse"]), ("geoip", True, True))
        v = self.v(US, 714)   # edge network
        self.assertEqual((v["via"], v["edge"], v["unplaced"]), ("edge", True, False))
        v = self.v(US, 64500, route=[2.3, 48.8])
        self.assertEqual((v["via"], v["at"], v["unplaced"]), ("traceroute", [2.3, 48.8], False))

    def test_edge_by_asn_is_refuted_by_a_slow_ping(self):
        f = placement.place_host(US, 714, rtt=15)
        self.assertTrue(f["value"]["edge"] and any("ping fits" in h for h in f["how"]))
        f = placement.place_host(US, 714, rtt=120)
        self.assertFalse(f["value"]["edge"])
        self.assertTrue(f["value"]["unplaced"])
        self.assertTrue(any("too slow" in h for h in f["how"]))
        self.assertEqual(placement.place_host(US, 714, rtt=120, route=[2.3, 48.8])["value"]["via"], "traceroute")

    def test_own_datacenter_networks_use_the_best_prior_hop(self):
        f = placement.place_host(US, 16509, route=[2.3, 48.8])
        self.assertEqual((f["value"]["via"], f["value"]["at"]), ("traceroute", [2.3, 48.8]))
        self.assertEqual(f["confidence"], "low")
        self.assertTrue(any("best prior hop" in h for h in f["how"]))
        self.assertTrue(placement.place_host(US, 16509)["value"]["unplaced"])   # no trace: still unplaced

    def test_placed_records_stand(self):
        v = self.v(dict(US, lat=50.1, lon=8.7, radius=50, loc_src="hostname"), 714)
        self.assertEqual((v["via"], v["at"], v["unplaced"], v["edge"]), ("hostname", [8.7, 50.1], False, False))
        self.assertTrue(self.v(dict(lat=1, lon=1, radius=300, loc_src="registry"))["coarse"])

    def test_ping_rules_out_a_geoip_position(self):
        geo = {"lat": 35.7, "lon": 139.7, "radius": 20, "city": "Tokyo"}
        f = placement.place_host(geo, 64500, rtt=10, home=[-79.4, 43.7])
        self.assertTrue(f["value"]["ping_bad"] and f["value"]["unplaced"])
        self.assertFalse(placement.place_host(geo, 64500, rtt=10)["value"]["ping_bad"])           # home unknown: no claim
        self.assertFalse(placement.place_host(geo, 64500, rtt=None, home=[-79.4, 43.7])["value"]["ping_bad"])

    def test_ping_ruled_out_falls_back_to_the_traceroute(self):
        geo = {"lat": 48.8, "lon": 2.3, "radius": 20, "city": "Paris"}
        f = placement.place_host(geo, 64500, rtt=5, home=[-79.4, 43.7], route=[-79.4, 43.7])
        self.assertEqual((f["value"]["via"], f["value"]["at"], f["value"]["unplaced"]), ("traceroute", [-79.4, 43.7], False))
        self.assertTrue(f["value"]["ping_bad"])

    def test_ping_rules_out_bounds(self):
        self.assertTrue(placement.ping_rules_out([0, 0], [45, 0], 20, 20))      # 5000 km in a 20 ms round trip
        self.assertFalse(placement.ping_rules_out([0, 0], [14, 0], 20, 20))     # ~1550 km: inside
        self.assertFalse(placement.ping_rules_out([0, 0], [45, 0], None, 20))
