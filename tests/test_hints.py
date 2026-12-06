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
                           ("vl211.chi-cs1-core-1.cdn77.com", "Chicago"), ("vl221.chi-cs1-dist-2.cdn77.com", "Chicago")):
            self.assertEqual(geohint.from_hostname(name)[0]["city"], city)
        self.assertIsNone(geohint.from_hostname("17-253-144-10-ntp.aaplimg.com")[0])   # an address, not a site
        edge = pewpath.place({"asn": 714, "name": "usnyc3-ntp-004.aaplimg.com"})   # an edge network, placed by its name
        self.assertEqual((edge["value"]["via"], edge["value"]["city"], edge["value"]["edge"]), ("name", "New York", False))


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
