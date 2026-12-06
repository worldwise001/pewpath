import dataclasses
import unittest

import pewpath
from pewpath import cloud, datasets, hints

FAC = [
    {"id": 1, "name": "Frankfurt DC", "city": "Frankfurt", "country": "DE", "latitude": 50.1, "longitude": 8.7},
    {"id": 2, "name": "Offenbach DC", "city": "Offenbach", "country": "DE", "latitude": 50.1, "longitude": 8.8},
    {"id": 3, "name": "Ashburn DC", "city": "Ashburn", "country": "US", "latitude": 39.04, "longitude": -77.49},
    {"id": 4, "name": "Other DC", "city": "Tokyo", "country": "JP", "latitude": 35.68, "longitude": 139.69},
]
NETFAC = [{"local_asn": a, "fac_id": f} for a in (27357, 19994) for f in (1, 2, 3)] + [{"local_asn": 64500, "fac_id": 4}]
IX = [{"id": 10, "name": "Example-IX", "city": "Frankfurt", "country": "DE"}, {"id": 11, "name": "Other-IX", "city": "Tokyo", "country": "JP"}]
IXLAN = [{"id": 100, "ix_id": 10}, {"id": 101, "ix_id": 11}]
IXPFX = [{"ixlan_id": 100, "prefix": "192.0.2.0/25"}, {"ixlan_id": 100, "prefix": "2001:db8:1::/64"}, {"ixlan_id": 999, "prefix": "203.0.113.0/24"},
         {"ixlan_id": 101, "prefix": "bad"}]
NETIXLAN = [{"asn": 64500, "ix_id": 10, "ipaddr4": "192.0.2.5", "ipaddr6": None}, {"asn": 64501, "ix_id": 10, "ipaddr4": "192.0.2.6"},
            {"asn": 64500, "ix_id": 11}, {"asn": 64502, "ix_id": 11}]
AWS = {"prefixes": [{"ip_prefix": "198.51.100.0/24", "service": "EC2", "region": "eu-central-1"},
                    {"ip_prefix": "198.51.100.128/25", "service": "S3", "region": "us-east-1"},
                    {"ip_prefix": "203.0.113.0/24", "service": "CLOUDFRONT", "region": "GLOBAL"},
                    {"ip_prefix": "10.0.0.0/8", "service": "AMAZON", "region": "eu-west-1"}]}


def bundle(**kw):
    parts = dict(facilities=datasets.from_peeringdb(FAC, NETFAC), exchanges=datasets.exchanges_from_peeringdb(IX, IXLAN, IXPFX, NETIXLAN),
                 cloud=datasets.from_cloud_ranges("aws", AWS))
    parts.update(kw)
    return datasets.Bundle(**parts)


class DatasetsTest(unittest.TestCase):
    def test_exchanges(self):
        ex = bundle().exchanges
        self.assertEqual([e.name for e in ex], ["Example-IX", "Other-IX"])
        self.assertEqual(ex.at("192.0.2.77").name, "Example-IX")   # longest-prefix, inside the /25
        self.assertIsNone(ex.at("192.0.2.130"))                    # outside the /25
        self.assertIsNone(ex.at("203.0.113.5"))                    # its ixlan is unknown: not guessed
        self.assertEqual(ex.at("2001:db8:1::9").name, "Example-IX")
        self.assertIsNone(ex.at("not an ip"))
        self.assertEqual(ex.port_asn("192.0.2.5"), 64500)
        self.assertIsNone(ex.port_asn("192.0.2.77"))
        self.assertEqual(ex.members("Example-IX"), frozenset({64500, 64501}))
        self.assertEqual(ex.members(11), frozenset({64500, 64502}))
        self.assertEqual(ex.members("nope"), frozenset())
        self.assertEqual(ex.names_of_asn("AS64500"), {"Example-IX", "Other-IX"})
        self.assertEqual(ex.get("Example-IX").prefixes, ("192.0.2.0/25", "2001:db8:1::/64"))
        with self.assertRaises(dataclasses.FrozenInstanceError):
            ex.schema = 9
        with self.assertRaises(TypeError):
            ex._ports["x"] = 1

    def test_exchanges_empty_and_junk(self):
        ex = datasets.exchanges_from_peeringdb(None, None, None)
        self.assertEqual((len(ex), ex.at("192.0.2.200"), ex.names_of_asn(1)), (0, None, set()))
        datasets.exchanges_from_peeringdb(["x", {}], [None], [{"ixlan_id": 1}], [{"asn": "x"}])

    def test_cloud_ranges(self):
        c = bundle().cloud[0]
        self.assertEqual(c.lookup("198.51.100.5")["region"], "eu-central-1")
        self.assertEqual(c.lookup("198.51.100.200")["region"], "us-east-1")   # longest prefix wins
        self.assertEqual(c.lookup("198.51.100.5")["place"]["city"], "Frankfurt")
        self.assertIsNone(c.lookup("203.0.113.9")["place"])
        self.assertEqual(c.lookup("203.0.113.9")["cdn"], "cloudfront")
        self.assertIsNone(c.lookup("192.0.2.200"))
        self.assertIsNone(c.lookup("zzz"))
        self.assertEqual(len(c), 3)   # the AMAZON superset rows are skipped
        with self.assertRaises(ValueError):
            datasets.from_cloud_ranges("nope", {})
        self.assertEqual(len(datasets.from_cloud_ranges("aws", ["wrong shape"])), 0)
        gf = datasets.from_cloud_ranges("digitalocean", "# c\n192.0.2.0/24,DE,DE-HE,Frankfurt,\n")
        self.assertEqual(gf.lookup("192.0.2.9")["place"]["city"], "Frankfurt")

    def test_bundle_accepts_one_or_many(self):
        c = datasets.from_cloud_ranges("aws", AWS)
        self.assertEqual(datasets.Bundle(cloud=c).cloud, (c,))
        self.assertEqual(datasets.Bundle().cloud, ())


class ProviderHintsTest(unittest.TestCase):
    def test_shipped_table(self):
        h = hints.default()
        self.assertEqual({h.provider_asns[a] for a in (16509, 14618)}, {"Amazon Web Services"})   # siblings collapse
        self.assertEqual(h.provider_clouds["gcp"], "Google Cloud")
        self.assertEqual(h.errors, ())
        self.assertTrue(h.provider_hosts and h.provider_names)
        for rx, _ in (*h.provider_hosts, *h.provider_names):
            self.assertIsNotNone(rx)
        with self.assertRaises(TypeError):
            h.provider_asns[1] = "x"

    def test_extra_file_rules_merge(self):
        h = hints.Hints()
        h.merge({"provider": {"asn": {"AS64500": "Example Hosting", "x": "bad"}, "cloud": {"aws": "AWS"},
                              "hostname": [{"pattern": "\\.example\\.net$", "provider": "Example Hosting"}, {"pattern": "("}],
                              "name": [{"pattern": "^EXAMPLE"}]}})
        self.assertEqual(h.provider_asns, {64500: "Example Hosting"})
        self.assertEqual(len(h.provider_hosts), 1)
        self.assertEqual(len(h.errors), 3)


class DescribeTest(unittest.TestCase):
    def test_nothing_known_nothing_said(self):
        self.assertEqual(pewpath.describe_ip("192.0.2.200"), {})
        self.assertEqual(pewpath.describe_ip("nope", asn=1), {})
        self.assertEqual(pewpath.describe_ip("192.0.2.200", data=bundle()), {})

    def test_exchange_lan_is_exact(self):
        d = pewpath.describe_ip("192.0.2.5", asn=64500, data=bundle())
        self.assertEqual(d["exchange"]["value"], {"name": "Example-IX", "city": "Frankfurt", "cc": "DE", "member_asn": 64500})
        self.assertEqual(d["exchange"]["confidence"], "high")
        self.assertIn("AS64500", " ".join(d["exchange"]["how"]))
        self.assertEqual(d["place"]["value"]["city"], "Frankfurt")   # a port at the exchange is at the exchange
        self.assertEqual(d["place"]["confidence"], "high")
        self.assertEqual(d["network"]["value"], {"asn": 64500})

    def test_exchange_from_two_asns_is_a_weak_guess(self):
        d = pewpath.describe_ip("198.51.100.99", asn=64501, prev_asn=64500, data=bundle(cloud=()))
        self.assertEqual(d["exchange"]["value"], ["Example-IX"])
        self.assertEqual(d["exchange"]["confidence"], "low")
        self.assertNotIn("exchange", pewpath.describe_ip("198.51.100.99", asn=64502, prev_asn=64501, data=bundle(cloud=())))
        self.assertNotIn("exchange", pewpath.describe_ip("198.51.100.99", asn=64500, prev_asn=64500, data=bundle(cloud=())))

    def test_cloud_range_gives_provider_region_place_and_candidates(self):
        d = pewpath.describe_ip("198.51.100.5", asn=16509, as_name="AMAZON-02", data=bundle())
        self.assertEqual(d["cloud"]["value"]["region"], "eu-central-1")
        self.assertEqual(d["cloud"]["confidence"], "high")
        self.assertEqual((d["provider"]["value"], d["provider"]["confidence"]), ("Amazon Web Services", "high"))
        self.assertGreaterEqual(len(d["provider"]["how"]), 3)   # ranges, ASN and registry name all agree
        self.assertEqual(d["place"]["value"]["city"], "Frankfurt")
        self.assertEqual(d["place"]["confidence"], "high")
        self.assertNotIn("datacenter", d)   # AWS runs its own buildings: no PeeringDB facility guess
        rs = pewpath.describe_ip("192.0.2.200", asn=27357, rtt=2, origin=(50.1, 8.7), data=bundle(cloud=()))
        self.assertEqual([c["name"] for c in rs["datacenter"]["value"]], ["Frankfurt DC", "Offenbach DC"])   # a hosting provider: nearest first
        self.assertIn("not proof", rs["datacenter"]["how"][-1])

    def test_cdn_range_has_no_place(self):
        d = pewpath.describe_ip("203.0.113.9", asn=16509, data=bundle())
        self.assertEqual(d["cloud"]["value"]["cdn"], "cloudfront")
        self.assertNotIn("place", d)
        self.assertNotIn("datacenter", d)   # no place, no round trip: every facility is no information

    def test_provider_order_and_disagreement(self):
        d = pewpath.describe_ip("192.0.2.200", asn=64999, as_name="HETZNER-AS", name="x.compute.amazonaws.com")
        self.assertEqual(d["provider"]["value"], "Hetzner")   # registry name outranks reverse DNS
        self.assertEqual(d["provider"]["confidence"], "medium")
        self.assertIn("Amazon Web Services", d["provider"]["how"][-1])
        d = pewpath.describe_ip("192.0.2.200", name="ec2-198-51-100-1.compute-1.amazonaws.com")
        self.assertEqual((d["provider"]["value"], d["provider"]["confidence"]), ("Amazon Web Services", "medium"))
        d = pewpath.describe_ip("192.0.2.200", asn=6939)   # a transit carrier is a provider too; the ASN stays separate
        self.assertEqual((d["provider"]["value"], d["network"]["value"]), ("Hurricane Electric", {"asn": 6939}))
        self.assertNotIn("provider", pewpath.describe_ip("192.0.2.200", asn=64999, as_name="EXAMPLE-NET", name="a.example.net"))

    def test_geoip_alone_is_a_weak_hint(self):
        geo = {"lat": 50.1, "lon": 8.7, "radius": 20, "city": "Frankfurt", "cc": "DE"}
        d = pewpath.describe_ip("192.0.2.200", asn=27357, geo=geo, data=bundle(cloud=()))
        self.assertEqual(d["place"]["confidence"], "low")
        self.assertIn("hint", " ".join(d["place"]["how"]))
        dc = d["datacenter"]
        self.assertEqual(dc["confidence"], "low")   # weak hint: candidates, never a claim
        self.assertEqual([c["name"] for c in dc["value"]], ["Frankfurt DC", "Offenbach DC"])
        self.assertIn("weak", " ".join(dc["how"]))
        coarse = pewpath.describe_ip("192.0.2.200", asn=27357, geo={"lat": 51.0, "lon": 9.0, "radius": 1000, "cc": "DE"}, data=bundle(cloud=()))
        self.assertEqual(coarse["place"]["value"], {"cc": "DE"})
        self.assertNotIn("datacenter", coarse)

    def test_name_beats_distant_geoip_and_rtt_unplaces(self):
        geo = {"lat": 39.0, "lon": -77.5, "radius": 20, "city": "Ashburn", "cc": "US"}
        d = pewpath.describe_ip("192.0.2.200", name="ae1.fra1.example.net", geo=geo, asn=64999)
        self.assertEqual(d["place"]["value"]["city"], "Frankfurt")
        d = pewpath.describe_ip("192.0.2.200", geo=geo, rtt=5, origin=(50.1, 8.7))   # 5 ms cannot reach Virginia
        self.assertNotIn("place", d)

    def test_rtt_bound_filters_candidates(self):
        far = pewpath.describe_ip("192.0.2.200", asn=27357, rtt=2, origin=(39.0, -77.5), data=bundle(cloud=()))
        self.assertEqual([c["name"] for c in far["datacenter"]["value"]], ["Ashburn DC"])
        self.assertNotIn("datacenter", pewpath.describe_ip("192.0.2.200", asn=27357, rtt=2, origin=(0.0, 0.0), data=bundle(cloud=())))
        self.assertNotIn("datacenter", pewpath.describe_ip("192.0.2.200", asn=27357, rtt=2, data=bundle(cloud=())))   # no origin: no bound

    def test_sibling_asns_pool_facilities(self):
        d = pewpath.describe_ip("192.0.2.200", asn=19994, rtt=2, origin=(39.0, -77.5), data=bundle(cloud=()))
        self.assertIn("AS19994", " ".join(d["datacenter"]["how"]))
        self.assertIn("AS27357", " ".join(d["datacenter"]["how"]))

    def test_hint_prefix_and_custom_hints(self):
        h = hints.Hints()
        h.merge({"prefix": {"192.0.2.0/24": {"city": "Toronto", "cc": "CA", "label": "my vps"}}})
        d = pewpath.describe_ip("192.0.2.9", geo={"lat": 1.0, "lon": 1.0, "radius": 5, "city": "X", "cc": "ZZ"}, hints=h.freeze())
        self.assertEqual((d["place"]["value"]["city"], d["place"]["confidence"]), ("Toronto", "high"))

    def test_dict_data_and_ipv6(self):
        d = pewpath.describe_ip("2001:db8:1::9", data={"exchanges": bundle().exchanges})
        self.assertEqual(d["exchange"]["value"]["name"], "Example-IX")

    def test_does_not_mutate_inputs(self):
        geo = {"lat": 50.1, "lon": 8.7, "radius": 20, "city": "Frankfurt", "cc": "DE"}
        before = dict(geo)
        pewpath.describe_ip("192.0.2.200", geo=geo, name="ae1.fra1.example.net")
        self.assertEqual(geo, before)

    def test_a_name_with_the_address_in_it_is_not_residential_on_a_cdn_or_known_provider(self):
        name = "cdn-185-199-108-153.github.com"
        fastly = pewpath.describe_ip("185.199.108.153", asn=54113, as_name="FASTLY - Fastly, Inc., US", name=name)
        self.assertNotIn("network_type", fastly)
        aws = pewpath.describe_ip("198.51.100.5", asn=16509, name="ec2-198-51-100-5.compute.amazonaws.com")
        self.assertNotEqual((aws.get("network_type") or {}).get("value"), "residential")
        # a network with no known role still gets the weak guess
        home = pewpath.describe_ip("198.51.100.77", asn=64999, name="198-51-100-77.example-isp.net")
        self.assertEqual(home["network_type"]["value"], "residential")
        self.assertEqual(home["network_type"]["confidence"], "low")

    def test_cloud_module_tables_cover_known_regions(self):
        self.assertIn("eu-central-1", cloud.AWS_REGIONS)
        self.assertIn("europe-west3", cloud.GCP_REGIONS)


if __name__ == "__main__":
    unittest.main()
