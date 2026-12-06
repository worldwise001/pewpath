"""What must hold for any evidence: one address gets one answer, whichever call or run produced it.

A sweep over combinations of record, network, name, exchange, round trip and home. Each combination is checked as a
host (`place`), as a one-hop trace (`place_path`), and as that trace placed a second time from its own output.
"""
import copy
import itertools
import unittest

import pewpath

TORONTO = [-79.38, 43.65]
PARIS = {"lat": 48.85, "lon": 2.35, "radius": 20, "cc": "FR", "city": "Paris"}
RECORDS = {
    "none": None,
    "city": PARIS,
    "country": {"lat": 37.75, "lon": -97.82, "radius": 1000, "cc": "US"},
    "kansas": {"lat": 39.10, "lon": -94.58, "radius": 50, "cc": "US", "city": "Kansas City"},
    "0,0": {"lat": 0.0, "lon": 0.0, "radius": 5},
    "near": {"lat": 43.65, "lon": -79.38, "radius": 20, "cc": "CA", "city": "Toronto"},
    "by name": dict(PARIS, loc_src="hostname", loc_how="IATA code"),
    "cloud": dict(PARIS, loc_src="cloud"),
    "hint": dict(PARIS, loc_src="hint"),
    "registry": dict(PARIS, loc_src="registry"),
    "anycast": dict(PARIS, anycast="cloudflare"),
}
ASNS = (None, 64500, 16509, 13335, 20940, 393220, 6939)   # none, plain, big provider, anycast, edge, single site, HE
NAMES = (None, "be2.mci01.example.com", "ae1.par1.example.net", "ae1.yto20.example.net", "ae1.syd1.example.net",
         "hundredgige0-0-0-7.core3.tor2.he.net")
IXS = (None, {"name": "DE-CIX Frankfurt", "city": "Frankfurt", "country": "DE"})
RTTS = (None, 2.0, 120.0)
HOMES = (None, TORONTO)
REJECTED = ("kansas", "null", "rtt")


class OneAnswerTest(unittest.TestCase):
    def test_every_combination(self):
        for key, asn, name, ix, rtt, home in itertools.product(RECORDS, ASNS, NAMES, IXS, RTTS, HOMES):
            with self.subTest(record=key, asn=asn, name=name, ix=bool(ix), rtt=rtt, home=bool(home)):
                as_host = pewpath.place(dict(geo=copy.deepcopy(RECORDS[key]), asn=asn, name=name, ix=ix, rtt=rtt, home=home))
                saved = dict(ttl=3, ip="192.0.2.3", geo=copy.deepcopy(RECORDS[key]), asn=asn, name=name, rtt=rtt)
                if ix:
                    saved["ix"] = ix
                out = pewpath.place_path([saved], home=home)
                hop, v = out["hops"][0], out["hops"][0]["place"]["value"]
                self.assertEqual(hop["place"], as_host, "a host and a hop with the same evidence")
                points = (out["path"] or {}).get("path") or []
                self.assertEqual(points, [] if v["at"] is None else [[round(x, 3) for x in v["at"]]], "the fact and the path")
                self.assertNotEqual(v["via"], "hostname")
                if v["via"] == "name":
                    self.assertTrue(v["rule"])
                    self.assertTrue(hop.get("geo_src") not in (None, "geoip", *REJECTED) or hop["geo"].get("loc_src") == "hostname")
                if v["via"] == "ix":
                    self.assertEqual(hop.get("geo_src"), "ix")
                if v["at"] is not None:
                    self.assertNotIn(hop.get("geo_src"), REJECTED, "a placed hop is not marked rejected")
                again = pewpath.place_path([hop], home=home)["hops"][0]["place"]["value"]
                self.assertEqual((again["via"], again["at"], again["city"]), (v["via"], v["at"], v["city"]), "a second run")


if __name__ == "__main__":
    unittest.main()
