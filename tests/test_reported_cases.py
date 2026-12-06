"""Misplacements that were reported from real traffic, each as evidence in and expected place out.

These are the cases the placement code exists for, kept in one file so they can be run unchanged against any
rewrite of it. Only the three helpers below know the API (place and place_path, one function for hosts and hops).

A case says where an address must end up (a city, a given point, or nowhere). It does not say which rule got it there.
"""
import unittest

import pewpath

TORONTO = [-79.38, 43.65]   # [lon, lat]: the machine that ran the pings and traces
AMAZON, CLOUDFLARE, AKAMAI, OTHER = 16509, 13335, 20940, 64500

FORT_LAUDERDALE = {"lat": 26.139, "lon": -80.121, "radius": 5, "cc": "US", "city": "Fort Lauderdale"}
JAKARTA = {"lat": -6.21, "lon": 106.84, "radius": 20, "cc": "ID", "city": "Jakarta"}
AMSTERDAM = {"lat": 52.37, "lon": 4.90, "radius": 20, "cc": "NL", "city": "Amsterdam"}
KANSAS_CITY = {"lat": 39.10, "lon": -94.58, "radius": 20, "cc": "US", "city": "Kansas City"}
US_CENTROID = {"lat": 37.75, "lon": -97.82, "radius": 1000, "cc": "US"}
NULL_ISLAND = {"lat": 0.0, "lon": 0.0, "radius": 5}
TORONTO_GEO = {"lat": 43.65, "lon": -79.38, "radius": 20, "cc": "CA", "city": "Toronto"}
COLUMBUS = {"lat": 39.96, "lon": -83.00, "radius": 20, "cc": "US", "city": "Columbus"}


def host_at(geo, asn, **evidence):
    """[lon, lat] a remote host is drawn at, or None when it is not drawn at a place of its own."""
    return pewpath.place(dict(evidence, geo=dict(geo), asn=asn))["value"]["at"]


def hop_geo(geo, asn=None, name=None, **more):
    """{city, cc} a single router hop ends up at, or None when it is unplaced."""
    saved = dict(ttl=5, ip="192.0.2.5", asn=asn, name=name, geo=dict(geo), **more)
    v = pewpath.place_path([saved])["hops"][0]["place"]["value"]
    return None if v["at"] is None else {"city": v["city"], "cc": v["cc"]}


def path_cities(hops, origin=None):
    """City of each hop after the whole trace was checked; None for a hop that is not placed."""
    hops = [dict(h, ttl=n + 1, ip=f"192.0.2.{n + 1}") for n, h in enumerate(hops)]
    home = [origin[1], origin[0]] if origin else None
    return [h["place"]["value"]["city"] if h["place"]["value"]["at"] else None for h in pewpath.place_path(hops, home=home)["hops"]]


def near(a, b, km=50):
    return a is not None and pewpath.placement.distance_km(a, b) <= km


class RouterNameBeatsRegisteredAddressTest(unittest.TestCase):
    """A Hurricane Electric router named tor2 was drawn in Fort Lauderdale, its owner's registered address."""

    def test_router_named_for_toronto_is_in_toronto(self):
        g = hop_geo(FORT_LAUDERDALE, 6939, "hundredgige0-0-0-7.core3.tor2.he.net")
        self.assertEqual((g["city"], g["cc"]), ("Toronto", "CA"))

    def test_a_saved_hop_that_was_already_marked_geoip_is_placed_again(self):
        g = hop_geo(FORT_LAUDERDALE, 6939, "hundredgige0-0-0-7.core3.tor2.he.net", geo_src="geoip")
        self.assertEqual(g["city"], "Toronto")


class ReplyTimeBeatsGeoipTest(unittest.TestCase):
    """An Amazon block registered in Jakarta answered in 22 ms on a path through Toronto and Ohio."""

    def test_a_22_ms_hop_is_not_in_jakarta(self):
        cities = path_cities([{"rtt": 1.0, "geo": dict(TORONTO_GEO)}, {"rtt": 7.0, "geo": dict(TORONTO_GEO)},
                              {"rtt": 22.0, "asn": AMAZON, "geo": dict(JAKARTA)}, {"rtt": 24.0, "geo": dict(COLUMBUS)}])
        self.assertEqual(cities, ["Toronto", "Toronto", None, "Columbus"])

    def test_one_hop_alone_is_checked_against_where_the_trace_started(self):
        cities = path_cities([{"rtt": 22.0, "asn": AMAZON, "geo": dict(JAKARTA)}], origin=(TORONTO[1], TORONTO[0]))
        self.assertEqual(cities, [None])


class PingBeatsGeoipTest(unittest.TestCase):
    """An Akamai host was drawn in Europe while it answered pings from Toronto in under 5 ms."""

    def test_a_5_ms_host_is_not_drawn_in_europe(self):
        self.assertIsNone(host_at(AMSTERDAM, AKAMAI, rtt=4.6, home=TORONTO))

    def test_it_falls_back_to_where_our_own_traceroute_ended(self):
        self.assertEqual(host_at(AMSTERDAM, AKAMAI, rtt=4.6, home=TORONTO, route=TORONTO), TORONTO)

    def test_a_ping_that_fits_leaves_the_place_alone(self):
        self.assertTrue(near(host_at(AMSTERDAM, OTHER, rtt=95.0, home=TORONTO), [4.90, 52.37]))


class AnycastHasNoPlaceOfItsOwnTest(unittest.TestCase):
    """cloudflare.com was drawn in the middle of the ocean: an anycast address on a database's made-up point."""

    OCEAN = {"lat": 30.0, "lon": -40.0, "radius": 1000}
    POP = {"cloudflare": {"lat": 43.7, "lon": -79.4, "city": "Toronto"}}

    def test_anycast_is_never_drawn_on_its_geoip_point(self):
        self.assertIsNone(host_at(self.OCEAN, CLOUDFLARE))
        self.assertIsNone(host_at(dict(AMSTERDAM), CLOUDFLARE))   # a precise-looking fix is no better

    def test_anycast_is_drawn_at_the_pop_that_serves_you_when_known(self):
        at = host_at(self.OCEAN, CLOUDFLARE, pops=self.POP, pop_asn={CLOUDFLARE: "cloudflare"})
        self.assertEqual(at, [-79.4, 43.7])


class KansasGuessTest(unittest.TestCase):
    """Big providers' hosts and routers piled up on Kansas City and the middle of the US."""

    def test_a_big_providers_host_is_not_drawn_on_kansas_city_or_the_centroid(self):
        self.assertIsNone(host_at(KANSAS_CITY, AMAZON))
        self.assertIsNone(host_at(US_CENTROID, AMAZON))

    def test_it_is_drawn_at_the_best_hop_before_it_when_we_have_a_trace(self):
        self.assertEqual(host_at(KANSAS_CITY, AMAZON, route=TORONTO), TORONTO)

    def test_a_big_providers_router_is_not_drawn_on_kansas_city(self):
        self.assertIsNone(hop_geo(KANSAS_CITY, AMAZON))

    def test_a_country_centroid_is_never_a_place_for_any_network(self):
        self.assertIsNone(host_at(US_CENTROID, OTHER))
        self.assertEqual(path_cities([{"rtt": 9.0, "asn": OTHER, "geo": dict(US_CENTROID)}]), [None])


class NullIslandTest(unittest.TestCase):
    """0,0 is a database's "no answer", not a place in the Gulf of Guinea."""

    def test_a_host_is_never_drawn_at_0_0(self):
        self.assertIsNone(host_at(NULL_ISLAND, OTHER))

    def test_a_router_is_never_drawn_at_0_0(self):
        self.assertIsNone(hop_geo(NULL_ISLAND, OTHER))
        self.assertIsNone(pewpath.place_path([dict(ttl=1, ip="192.0.2.1", asn=OTHER, rtt=9.0, geo=dict(NULL_ISLAND))])["path"])


class SwitchNameIsNotACityTest(unittest.TestCase):
    """Akamai hops named r20b.tor02.tyo02 looked like Toronto: tor02 is a top-of-rack switch at the tyo02 site."""

    def test_the_site_label_places_the_router_in_tokyo(self):
        for name in ("lo1.r20b.tor02.tyo02.fab.netarch.akamai.com", "lo1.r01.stem01.tyo02.fab.netarch.akamai.com"):
            with self.subTest(name=name):
                self.assertEqual(hop_geo(US_CENTROID, AKAMAI, name)["city"], "Tokyo")

    def test_slow_replies_agree_with_tokyo_and_the_path_keeps_it(self):
        cities = path_cities([{"rtt": 2.0, "geo": dict(TORONTO_GEO)},
                              {"rtt": 235.0, "asn": AKAMAI, "name": "lo1.r20b.tor02.tyo02.fab.netarch.akamai.com", "geo": dict(US_CENTROID)}],
                             origin=(TORONTO[1], TORONTO[0]))
        self.assertEqual(cities, ["Toronto", "Tokyo"])


if __name__ == "__main__":
    unittest.main()
