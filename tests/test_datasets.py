import dataclasses
import unittest

from pewpath import datasets

FAC = [
    {"id": 1, "name": "Zeta DC", "city": "Ashburn", "country": "US", "latitude": 39.04321, "longitude": -77.48765, "net_count": 300},
    {"id": 2, "name": "Alpha DC", "city": "Frankfurt", "country": "DE", "latitude": 50.1, "longitude": 8.7},
    {"id": 3, "name": "Offshore", "latitude": None, "longitude": None},
    {"id": 4, "name": "Bad", "latitude": 95, "longitude": 0},
    {"id": 5, "name": "Nearby", "city": "Offenbach", "country": "DE", "latitude": 50.1, "longitude": 8.8},
    "junk", {"name": "no id", "latitude": 1, "longitude": 1},
]
NETFAC = [{"local_asn": 16509, "fac_id": 1}, {"local_asn": 16509, "fac_id": 2}, {"local_asn": 16509, "fac_id": 2},
          {"local_asn": 13335, "fac_id": 2}, {"local_asn": 13335, "fac_id": 3}, {"local_asn": 13335, "fac_id": 99}, None]


class FromPeeringDBTest(unittest.TestCase):
    def setUp(self):
        self.f = datasets.from_peeringdb(FAC, NETFAC, [{"id": 10, "name": "DE-CIX"}], [{"ix_id": 10, "fac_id": 2}, {"ix_id": 11, "fac_id": 2}])

    def test_build(self):
        self.assertEqual([x.name for x in self.f], ["Alpha DC", "Nearby", "Zeta DC"])  # bad rows skipped, sorted
        self.assertEqual(len(self.f), 3)
        z = self.f.by_asn(16509)[1]
        self.assertEqual((z.lat, z.lon, z.nets, z.url), (39.043, -77.488, 300, "https://www.peeringdb.com/fac/1"))
        self.assertEqual(self.f.by_asn("AS13335")[0].ixs, ("DE-CIX",))
        self.assertEqual(self.f.by_asn(13335)[0].asns, frozenset({16509, 13335}))
        self.assertEqual(self.f.asns(), (13335, 16509))
        self.assertEqual(self.f.by_asn("nonsense"), ())
        self.assertEqual(self.f.by_asn(1), ())

    def test_near(self):
        self.assertEqual([x.name for x in self.f.near(50.11, 8.68, 100)], ["Alpha DC", "Nearby"])  # nearest first
        self.assertEqual([x.name for x in self.f.near(50.11, 8.68, 100, asn=16509)], ["Alpha DC"])
        self.assertEqual(self.f.near(0, 0, 100), ())

    def test_immutable(self):
        with self.assertRaises(dataclasses.FrozenInstanceError):
            self.f.schema = 2
        with self.assertRaises(dataclasses.FrozenInstanceError):
            self.f.facilities[0].name = "x"
        with self.assertRaises(TypeError):
            self.f._by_asn[1] = ()
        self.assertEqual(self.f.schema, datasets.SCHEMA)

    def test_pure_and_empty(self):
        a = datasets.from_peeringdb(FAC, NETFAC)
        self.assertEqual(a.facilities, datasets.from_peeringdb(list(reversed(FAC)), NETFAC).facilities)
        e = datasets.from_peeringdb(None, None)
        self.assertEqual((len(e), e.asns(), e.near(1, 1, 5)), (0, (), ()))
        self.assertEqual(a.by_asn(16509)[0].ixs, ())


if __name__ == "__main__":
    unittest.main()
