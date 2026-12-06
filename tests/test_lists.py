import dataclasses
import unittest

import pewpath
from pewpath import datasets, hints, iplist

TOR = "# exits\n192.0.2.10\n192.0.2.11\n\n198.51.100.7 # trailing\nnot an ip\n2001:db8::5\n"
ONIONOO = {"relays": [{"nickname": "a", "or_addresses": ["192.0.2.20:9001", "[2001:db8::20]:9001"]},
                      {"nickname": "b", "or_addresses": ["192.0.2.10:443"], "exit_addresses": ["192.0.2.10"]}, {"nickname": "c"}]}
MULLVAD = {"countries": [{"cities": [{"relays": [{"ipv4_addr_in": "203.0.113.5", "ipv6_addr_in": "2001:db8:5::1"}, {"hostname": "x"}]}]}]}
LEVEL2 = "# firehol_level2\n; comment\n198.51.100.0/28\n198.51.100.8/29\n203.0.113.64/26\n"
LEVEL1 = "198.51.100.5/32\n"
NOW = 1_000_000.0


def bundle(**kw):
    parts = dict(lists=[datasets.from_tor_exit_list(TOR, NOW - 7200), datasets.from_onionoo(ONIONOO, NOW - 3600),
                        datasets.from_mullvad_relays(MULLVAD, NOW - 600),
                        datasets.from_cidr_list("vpn", "Example VPN", ["203.0.113.128/25"], fetched_at=NOW),
                        datasets.from_cidr_list("blocklist", "FireHOL level 2", LEVEL2, level=2, fetched_at=NOW - 86400),
                        datasets.from_cidr_list("blocklist", "FireHOL level 1", LEVEL1, level=1, fetched_at=NOW)])
    parts.update(kw)
    return datasets.Bundle(**parts)


class IPSetTest(unittest.TestCase):
    def test_ranges_merge_and_lookup(self):
        s = iplist.IPSet(iplist.parse_lines(LEVEL2.splitlines()))
        self.assertEqual(len(s), 2)   # .0/28 and .8/29 are adjacent: merged
        for ip in ("198.51.100.0", "198.51.100.15", "198.51.100.12", "203.0.113.100"):
            self.assertIn(ip, s)
        for ip in ("198.51.100.16", "198.51.99.255", "203.0.113.63", "203.0.113.128", "2001:db8::1", "junk"):
            self.assertNotIn(ip, s)

    def test_v6_and_junk(self):
        s = iplist.IPSet(iplist.parse_lines(["2001:db8::/32", "x", "# c", "", "192.0.2.1"]))
        self.assertIn("2001:db8:ffff::1", s)
        self.assertNotIn("2001:db9::1", s)
        self.assertIn("192.0.2.1", s)

    def test_immutable_and_bounded(self):
        s = iplist.IPSet()
        with self.assertRaises(AttributeError):
            s._s4 = ()
        with self.assertRaises(ValueError):
            datasets.from_cidr_list("vpn", "x", [f"10.0.{i * 2}.0/24" for i in range(10)], max_entries=5)
        with self.assertRaises(ValueError):
            datasets.from_cidr_list("nope", "x", [])

    def test_large_list_is_compact(self):
        s = iplist.IPSet(iplist.parse_lines(f"{(i >> 16) % 200 + 1}.{(i >> 8) & 255}.{i & 255}.0/24" for i in range(0, 200_000, 2)))
        self.assertGreater(len(s), 50_000)
        self.assertIn("1.0.0.1", s)


class BuilderTest(unittest.TestCase):
    def test_builders(self):
        tor = datasets.from_tor_exit_list(TOR.splitlines(), NOW)
        self.assertEqual((tor.kind, tor.fetched_at), ("tor-exit", NOW))
        self.assertIn("2001:db8::5", tor)
        self.assertNotIn("192.0.2.12", tor)
        relays = datasets.from_onionoo(ONIONOO)
        self.assertIn("192.0.2.20", relays)
        self.assertIn("2001:db8::20", relays)
        self.assertEqual(datasets.from_onionoo(None).ips.__len__(), 0)
        mv = datasets.from_mullvad_relays(MULLVAD)
        self.assertEqual((mv.kind, mv.name), ("vpn", "Mullvad"))
        self.assertIn("203.0.113.5", mv)
        with self.assertRaises(dataclasses.FrozenInstanceError):
            mv.name = "x"

    def test_reputation_most_severe_first(self):
        rep = datasets.Reputation(bundle().lists)
        self.assertEqual([li.level for li in rep.at("198.51.100.5")], [1, 2])
        self.assertEqual(rep.at("192.0.2.10"), ())
        self.assertEqual(rep.at("junk"), ())

    def test_anonymizers_strongest_first(self):
        an = datasets.Anonymizers(bundle().lists)
        self.assertEqual([li.kind for li in an.at("192.0.2.10")], ["tor-exit", "tor-relay"])
        self.assertEqual([li.name for li in an.at("203.0.113.5")], ["Mullvad"])

    def test_age(self):
        got = (iplist.age(NOW - 120, NOW), iplist.age(NOW - 7200, NOW), iplist.age(NOW - 3 * 86400, NOW), iplist.age(None, NOW))
        self.assertEqual(got, ("2m", "2h", "3d", ""))

    def test_networks(self):
        n = datasets.networks_from_peeringdb([{"asn": 64500, "name": "Example ISP", "info_type": "Cable/DSL/ISP"}, {"asn": "x"}, "junk"])
        self.assertEqual((len(n), n.get("AS64500").info_type, n.get(1)), (1, "Cable/DSL/ISP", None))


class FactsTest(unittest.TestCase):
    def test_tor_exit_is_high_and_says_how_old(self):
        d = pewpath.describe_ip("192.0.2.10", data=bundle(), now=NOW)
        self.assertEqual(d["anonymizer"]["value"], {"kind": "tor-exit"})
        self.assertEqual(d["anonymizer"]["confidence"], "high")
        self.assertIn("Tor exit list lists this address, fetched 2h ago", d["anonymizer"]["how"])
        self.assertEqual(d["network_type"]["value"], "datacenter")

    def test_relay_only(self):
        d = pewpath.describe_ip("192.0.2.20", data=bundle(), now=NOW)
        self.assertEqual((d["anonymizer"]["value"], d["anonymizer"]["confidence"]), ({"kind": "tor-relay"}, "high"))

    def test_vpn_is_medium_with_name(self):
        d = pewpath.describe_ip("203.0.113.200", data=bundle(), now=NOW)
        self.assertEqual((d["anonymizer"]["value"], d["anonymizer"]["confidence"]), ({"kind": "vpn", "name": "Example VPN"}, "medium"))
        self.assertEqual(d["network_type"]["detail"], "anonymizer")

    def test_hosting_asn_is_weak_and_worded_as_datacenter_address(self):
        d = pewpath.describe_ip("192.0.2.200", asn=24940, data=bundle())
        self.assertEqual((d["anonymizer"]["value"], d["anonymizer"]["confidence"]), ({"kind": "hosting"}, "low"))
        self.assertIn("datacenter address", d["anonymizer"]["how"][0])
        self.assertIn("nothing about", d["anonymizer"]["how"][1])
        self.assertEqual(d["network_type"]["value"], "datacenter")

    def test_reputation_is_listed_not_malicious(self):
        d = pewpath.describe_ip("198.51.100.5", data=bundle(), now=NOW)
        r = d["reputation"]
        self.assertEqual([x["level"] for x in r["value"]], [1, 2])
        self.assertEqual(r["confidence"], "medium")
        self.assertIn("on FireHOL level 2 (level 2), list fetched 24h ago", r["how"])
        self.assertIn("false positives", r["how"][-1])
        self.assertNotIn("reputation", pewpath.describe_ip("192.0.2.200", data=bundle()))

    def test_nothing_no_facts(self):
        d = pewpath.describe_ip("192.0.2.200", data=bundle())
        for k in ("anonymizer", "reputation", "network_type"):
            self.assertNotIn(k, d)


class NetworkTypeTest(unittest.TestCase):
    NET = datasets.networks_from_peeringdb([{"asn": 64500, "info_type": "Cable/DSL/ISP"}, {"asn": 64501, "info_type": "Content"},
                                            {"asn": 64502, "info_type": "Enterprise"}, {"asn": 64503, "info_type": "NSP"},
                                            {"asn": 64504, "info_type": "Educational/Research"}])

    def nt(self, **kw):
        kw.setdefault("data", datasets.Bundle(networks=self.NET))
        return pewpath.describe_ip("192.0.2.200", **kw).get("network_type")

    def test_access_isp_alone_is_a_weak_residential_or_business(self):
        f = self.nt(asn=64500)
        self.assertEqual((f["value"], f["confidence"], f["detail"]), ("residential", "low", "residential or business access"))
        self.assertIn("both home and business", " ".join(f["how"]))

    def test_tailscale_relays_are_hosted_servers_whatever_the_host_network_says(self):
        # PeeringDB lists a hosting network as Cable/DSL/ISP; the name says whose server this is
        f = self.nt(asn=64500, name="derp1i.tailscale.com")
        self.assertEqual((f["value"], f["detail"]), ("datacenter", "hosting"))
        self.assertIn("Tailscale", " ".join(f["how"]))

    def test_ptr_raises_to_medium(self):
        for name in ("dyn-12.pool.example.net", "cust-5.dsl.example.net", "adsl-1.example.net", "dhcp-9.example.net"):
            f = self.nt(asn=64500, name=name)
            self.assertEqual((f["value"], f["confidence"]), ("residential", "medium"), name)
        self.assertEqual(self.nt(asn=64500, name="core1.example.net")["confidence"], "low")

    def test_mobile_capped_at_medium_and_shared(self):
        for kw in (dict(asn=6167), dict(asn=64500, name="lte-3.example.net"), dict(asn=64999, as_name="EXAMPLE MOBILE")):
            f = self.nt(**kw)
            self.assertEqual((f["value"], f["confidence"], f["detail"]), ("mobile", "medium", "mobile carrier"), kw)
            self.assertIn("shared and rotate", " ".join(f["how"]))

    def test_datacenter_evidence(self):
        self.assertEqual(self.nt(asn=64501)["value"], "datacenter")
        self.assertEqual(self.nt(asn=16509)["value"], "datacenter")   # provider table: hosting
        f = pewpath.describe_ip("192.0.2.10", asn=64500, name="dyn-1.pool.example.net", data=bundle(networks=self.NET))
        self.assertEqual(f["network_type"]["value"], "datacenter")   # a Tor exit in an access ISP is not a home connection
        self.assertIn("not a home connection", f["network_type"]["how"][0])

    def test_hosting_beats_consumer_looking_name(self):
        f = self.nt(asn=24940, name="dyn-1.pool.example.net")
        self.assertEqual(f["value"], "datacenter")

    def test_other_kinds_and_transit(self):
        self.assertEqual((self.nt(asn=64502)["value"], self.nt(asn=64502)["detail"]), ("other", "business"))
        self.assertEqual(self.nt(asn=64503)["detail"], "backbone")
        self.assertEqual(self.nt(asn=64504)["detail"], "education")
        self.assertEqual(self.nt(asn=6939)["detail"], "backbone")

    def test_octets_are_weak_and_not_for_cloud_names(self):
        f = self.nt(name="192-0-2-200.example.net")
        self.assertEqual((f["value"], f["confidence"]), ("residential", "low"))
        self.assertEqual(self.nt(name="ec2-192-0-2-200.compute-1.amazonaws.com")["value"], "datacenter")   # never a residential guess
        self.assertEqual(self.nt(name="ec2-192-0-2-200.compute-1.amazonaws.com", asn=16509)["value"], "datacenter")

    def test_unknown_is_absent(self):
        self.assertIsNone(self.nt())
        self.assertIsNone(self.nt(asn=64999))


class ProviderKindTest(unittest.TestCase):
    def test_hints(self):
        h = hints.default()
        self.assertEqual(h.provider_kinds["Hetzner"], "hosting")
        self.assertEqual(h.provider_kinds["Cogent"], "transit")
        self.assertIn(6167, h.mobile_asns)
        self.assertEqual(h.errors, ())
        self.assertTrue(all(h.ptr.values()))
        with self.assertRaises(TypeError):
            h.ptr["x"] = ()

    def test_extra_hints_merge(self):
        h = hints.Hints()
        h.merge({"provider": {"kind": {"Example VPN Co": "vpn"}}, "mobile": {"asn": [64999, "x"], "name": ["^EXMOBILE", "("]},
                 "ptr": {"mobile": ["^m\\d"]}})
        self.assertEqual(h.provider_kinds, {"Example VPN Co": "vpn"})
        self.assertEqual(h.mobile_asns, {64999})
        self.assertEqual(len(h.errors), 1)
        self.assertEqual(len(h.ptr["mobile"]), 1)


if __name__ == "__main__":
    unittest.main()
