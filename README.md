# pewpath

Infer where a traceroute path goes. Pure Python, standard library only, no network and no I/O.

It works from three kinds of evidence: router hostnames (airport codes, CLLI codes, city names, vendor naming
schemes), internet exchange (IXP) data you supply, and location hints for networks. Given a list of hops it can
place a hop when GeoIP only knows the country, name the exchanges two neighbouring networks share, and turn the
located hops into map points.

```python
import pewpath

pewpath.load()  # shipped hostname rules and ASN hints; pass extra JSON paths to add your own

place, how = pewpath.from_hostname("core2.fmt2.he.net")
print(place["city"], how)             # Fremont, with the rule that matched

hops = [
    {"ttl": 1, "ip": "192.0.2.1", "name": "gw.example.net", "asn": 64500},
    {"ttl": 2, "ip": "198.51.100.1", "name": "ae1.fra1.example.net", "asn": 64501,
     "geo": {"lat": 51.0, "lon": 9.0, "radius": 1000, "cc": "DE"}},
    {"ttl": 3, "ip": "203.0.113.1", "name": "", "asn": 64501},
]
pewpath.annotate_shared_ixs(hops, lambda asn: {"Example-IX"} if asn in (64500, 64501) else set())
print(pewpath.placed_path(hops))      # {"path": [[lon, lat]], "hops": [[...]], "tail": 1}
```

`refine_hop_geo(hop)` updates a hop's `geo` and `geo_src` in place; `placed_path` calls it for every hop.

## Public API

- `refine_hop_geo`, `annotate_shared_ixs`, `placed_path` (`pewpath.hops`): rules over a hop list.
- `from_hostname`, `city_lookup` (`pewpath.geohint`, with `is_coarse`, `contradicts`, the `PLACES` gazetteer): hostname and city lookup.
- `load`, `Hints` (`pewpath.hints`): load the hints.

## Hints

`pewpath/hints.json` ships general, public facts only. `load(extra_paths)` merges it with your files (later wins) and
installs the hostname rules so `from_hostname` consults them first. Sections, all optional:

- `asn`: `{"36183": {"kind": "edge"}}` marks a CDN/edge network (`Hints.edge_asns`, also `anycast`); adding `city`/`cc` pins an ASN to one place (`Hints.asn_places`).
- `hostname`: `{"pattern": regex, "map": {...}}` maps capture group 1 to a city, `{"pattern": regex, "iata": 1}` treats it as an airport code, or give `city`/`cc`.
- `prefix`: `{"203.0.113.0/24": {"city": "Toronto", "cc": "CA"}}` (or `lat`/`lon`, `label`). The library only parses these into `Hints.prefixes`, a list of `(cidr, place, label)`; matching addresses is up to the caller. The shipped file keeps it empty.

## Versioning

Semantic versioning. The gazetteer (`PLACES`) and `hints.json` are data versioned with the library: adding or
fixing places and rules is a minor or patch release, and results for a given hostname may change between releases.

MIT licensed.
