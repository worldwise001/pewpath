import json
import os
import tempfile
import unittest

from pewpath import geohint, hints


class HintsTest(unittest.TestCase):
    def tearDown(self):
        geohint.RULES = None

    def test_shipped_file_is_generic_and_valid(self):
        h = hints.Hints().load([hints.DEFAULT_FILES[0]])
        self.assertEqual(h.errors, [])
        self.assertTrue(h.rules and h.edge_asns)
        self.assertEqual(h.prefixes, [])   # shipped hints never pin specific addresses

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
        self.assertEqual(geohint.from_hostname("site-fra2.example.net")[0]["city"], "Frankfurt")
        self.assertEqual(geohint.from_hostname("derp21b.tailscale.com")[0]["city"], "Toronto")
        self.assertEqual([(c, p["lat"], lbl) for c, p, lbl in h.prefixes], [("203.0.113.0/24", 1.5, "my vps")])

    def test_shipped_rules(self):
        hints.load()
        for name, city in (("derp15c.tailscale.com", "Johannesburg"), ("uschi6-vip-xdc-fx-104.aaplimg.com", "Chicago"),
                           ("ec2-3-14-210-135.us-east-2.compute.amazonaws.com", "Columbus")):
            self.assertEqual(geohint.from_hostname(name)[0]["city"], city)


if __name__ == "__main__":
    unittest.main()
