import unittest

import pewpath
from pewpath import geohint
from pewpath.geohint import city_lookup, from_hostname, is_coarse


class HostnameTest(unittest.TestCase):
    def city(self, name, cc=None):
        p, _ = from_hostname(name, cc)
        return p and p["city"]

    def test_airport_codes(self):
        self.assertEqual(self.city("po4.yto20-0100-0002-01sw.ntwk.msn.net"), "Toronto")
        self.assertEqual(self.city("be40.br03.nyc06.as3491.net"), "New York")
        self.assertEqual(self.city("ae1025.pr04.lga1.tfbnw.net"), "New York")

    def test_clli_and_words(self):
        self.assertEqual(self.city("ae-1.r20.sttlwa01.us.bb.gin.ntt.net"), "Seattle")
        self.assertEqual(from_hostname("akamai_bx08-toroonxnzb9.net.example.net")[1], "CLLI code")
        self.assertEqual(self.city("if-bundle-8-2.qcore2.av2-amsterdam.as6453.net"), "Amsterdam")

    def test_city_glued_to_a_device_role(self):
        self.assertEqual(self.city("pccw_bx1-ashburnbk"), "Ashburn")
        self.assertEqual(self.city("core1.londonbb.example.net"), "London")
        self.assertEqual(self.city("cr1-chicagocr.example.net"), "Chicago")
        self.assertIsNone(self.city("parisian.example.net"))     # not a city plus a role
        self.assertIsNone(self.city("dallasx.example.net"))
        for word in ("hamburger", "berliner", "londoner", "frankfurter", "detroiter"):
            self.assertIsNone(self.city(f"{word}.example.net"), word)   # words, not a city plus a role

    def test_bare_codes_need_country(self):
        # "chi-bb2" alone is too weak; with a matching country it's accepted
        self.assertIsNone(self.city("chi-bb2-link.ip.example.net"))
        self.assertEqual(self.city("chi-bb2-link.ip.example.net", "US"), "Chicago")
        self.assertIsNone(self.city("chi-bb2-link.ip.example.net", "SE"))
        # Akamai's "icn" is a network name, not Seoul; the numbered "for01" wins
        self.assertEqual(self.city("ae5.r01.for01.icn.netarch.akamai.com"), "Fortaleza")
        # numbered short city codes are site codes and stand alone (Hurricane Electric's Toronto)
        self.assertEqual(self.city("port-channel1.core2.tor1.he.net"), "Toronto")
        self.assertIsNone(self.city("tor.example.net"))

    def test_hurricane_electric_site_codes(self):
        # HE names its sites with its own codes (ash = Ashburn, fmt = Fremont) next to airport codes
        self.assertEqual(self.city("100ge0-36.core1.ash1.he.net"), "Ashburn")
        self.assertEqual(self.city("core2.fmt2.he.net"), "Fremont")
        # HE site codes win even when GeoIP says US (their space is registered there)
        for host, city in (("100ge0-32.core1.snt1.he.net", "Santa Clara"), ("be3.core1.tor1.he.net", "Toronto"),
                           ("be2.core4.chi1.he.net", "Chicago"), ("be9.core1.sjc1.he.net", "San Jose")):
            self.assertEqual(geohint.from_hostname(host, "US")[0]["city"], city)
        self.assertEqual(self.city("core1.fra1.he.net"), "Frankfurt")
        self.assertIsNone(self.city("ash1.example.net"))

    def test_github_load_balancer_airport_follows_the_dashed_address(self):
        place, how = from_hostname("lb-140-82-113-4-iad.github.com")
        self.assertEqual((place["city"], how), ("Ashburn", "hint: GitHub load balancers"))
        self.assertEqual(from_hostname("lb-140-82-112-3-sea.github.com")[0]["city"], "Seattle")
        self.assertIsNone(from_hostname("lb-1-2-3-4-xyz.github.com")[0])   # not an airport
        geo = {"lat": 37.77, "lon": -122.42, "radius": 300, "city": "San Francisco", "cc": "US", "loc_src": "registry"}
        fact = pewpath.place({"geo": geo, "asn": 36459, "name": "lb-140-82-113-4-iad.github.com"})
        self.assertEqual((fact["value"]["via"], fact["value"]["city"]), ("name", "Ashburn"))   # the registry's San Francisco loses

    def test_akamai_fabric_site_is_the_label_before_fab(self):
        # tor02 is a top-of-rack switch in the tyo02 site, not Toronto
        self.assertEqual(self.city("lo1.r20b.tor02.tyo02.fab.netarch.akamai.com"), "Tokyo")
        self.assertEqual(self.city("lo1.r01.stem01.tyo02.fab.netarch.akamai.com"), "Tokyo")
        self.assertEqual(self.city("ae12.r02.border.yto01.sdn.netarch.akamai.com"), "Toronto")   # other Akamai names are unchanged

    def test_registrable_domain_ignored_and_misc(self):
        self.assertIsNone(self.city("www.paris.com"))   # the domain itself says nothing about location
        self.assertEqual(from_hostname(""), (None, None))
        self.assertEqual(from_hostname(None), (None, None))

    def test_city_lookup_and_coarse(self):
        self.assertEqual(city_lookup("San Francisco")["cc"], "US")
        self.assertEqual(city_lookup("st. louis", "US")["city"], "St. Louis")
        self.assertIsNone(city_lookup("Toronto", "US"))
        self.assertTrue(is_coarse(None))
        self.assertTrue(is_coarse({"lat": 37.7, "lon": -97.8, "radius": 1000, "city": ""}))
        self.assertFalse(is_coarse({"lat": 43.6, "lon": -79.4, "radius": 20, "city": "Toronto"}))

    def test_gazetteer_sane(self):
        for name, cc, lat, lon, *_ in geohint.PLACES:
            self.assertTrue(-90 <= lat <= 90 and -180 <= lon <= 180, name)
            self.assertEqual(len(cc), 2, name)


if __name__ == "__main__":
    unittest.main()


class PlacesTest(unittest.TestCase):
    def test_places_lists_the_gazetteer(self):
        from pewpath import places
        ps = places()
        self.assertGreater(len(ps), 100)
        self.assertTrue({"city", "cc", "lat", "lon"} <= set(ps[0]))
        self.assertIn("Toronto", [p["city"] for p in ps])


class IcaoTest(unittest.TestCase):
    def test_four_letter_airport_codes_need_the_country_to_agree(self):
        place, how = from_hostname("kord-core1.example.net", "US")
        self.assertEqual((place["city"], how), ("Chicago", "ICAO code"))
        self.assertEqual(from_hostname("cyyz-edge.example.net", "CA")[0]["city"], "Toronto")
        self.assertEqual(from_hostname("kord-core1.example.net"), (None, None))   # four letters is often just a word
        self.assertEqual(from_hostname("kord.example.net", "DE"), (None, None))

    def test_airport_icao_from_the_table(self):
        for iata, icao in (("ord", "KORD"), ("yul", "CYUL"), ("lhr", "EGLL"), ("cdg", "LFPG"), ("fra", "EDDF"),
                           ("ams", "EHAM"), ("mad", "LEMD"), ("fco", "LIRF"), ("nrt", "RJAA"), ("hkg", "VHHH"),
                           ("sin", "WSSS"), ("syd", "YSSY"), ("anc", "PANC"), ("gru", "SBGR")):
            self.assertEqual(geohint.airport_icao(None, iata), icao)
        self.assertEqual(geohint.airport_icao("US", "pao"), "KPAO")   # no scheduled service, still an airport
        self.assertIsNone(geohint.airport_icao("US", "nyc"))   # a metro code, not an airport
        self.assertIsNone(geohint.airport_icao("CA", "zzz"))

    def test_world_icao_tokens_need_the_country_to_agree(self):
        place, how = from_hostname("egll-core1.example.net", "GB")
        self.assertEqual((place["city"], how), ("London", "ICAO code"))
        self.assertEqual(from_hostname("rjaa.example.net", "JP")[0]["city"], "Tokyo")
        self.assertEqual(from_hostname("vhhh-edge.example.net", "HK")[0]["city"], "Hong Kong")
        self.assertEqual(from_hostname("egll-core1.example.net"), (None, None))
        self.assertEqual(from_hostname("egll-core1.example.net", "FR"), (None, None))

    def test_places_carry_the_airport_codes(self):
        by = {p["city"]: p for p in geohint.places()}
        self.assertEqual((by["Chicago"]["iata"], by["Chicago"]["icao"]), ("ORD", "KORD"))
        self.assertEqual((by["London"]["iata"], by["London"]["icao"]), ("LHR", "EGLL"))
