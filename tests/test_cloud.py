import unittest

from pewpath import cloud


class GcpTest(unittest.TestCase):
    def test_global_scope_is_an_edge_not_a_place(self):
        d = {"prefixes": [{"ipv4Prefix": "34.1.0.0/20", "scope": "global", "service": "Google Cloud"},
                          {"ipv4Prefix": "34.0.0.0/20", "scope": "europe-west3", "service": "Google Cloud"}]}
        by = {p: info for p, info in cloud.parse_gcp(d)}
        self.assertEqual((by["34.1.0.0/20"]["cdn"], by["34.1.0.0/20"]["place"]), ("google", None))
        self.assertIsNone(by["34.0.0.0/20"]["cdn"])
        self.assertEqual(by["34.0.0.0/20"]["place"]["city"], "Frankfurt")


if __name__ == "__main__":
    unittest.main()
