# API reference

## Top-level functions

| Name | What it does |
| --- | --- |
| `from_hostname(name, expect_cc=None, hints=None)` | Place and matching rule for one hostname, or `(None, None)`. |
| `city_lookup(city, cc=None)` | Look up a city in the built-in gazetteer. |
| `refine_hop_geo(hop, hints=None)` | Update one hop's `geo`, `geo_src` and `geo_conf` in place. |
| `set_geo_conf(hop, hints=None)` | Set `geo_conf`: `"high"`, or `"low"` for plain GeoIP of a router. |
| `drop_impossible_geo(hops, slack_km=100)` | Unplace hops that the round-trip times rule out. |
| `placed_path(hops, hints=None)` | Refine every hop, drop impossible ones, then return the map points. |
| `annotate_shared_ixs(hops, ix_names)` | Set `ix_guess` at network boundaries. |
| `load(extra_paths)` | Build a read-only `Hints` from the packaged file plus yours. |
| `Hints` | The hints object that `load` returns. |

## Submodules

- `pewpath.geohint.PLACES`: the gazetteer of cities.
- `pewpath.geohint.is_coarse(geo)`: true when a GeoIP fix only knows the country, or nothing.
- `pewpath.geohint.contradicts(geo, place)`: true when a GeoIP fix and a place are more than `km` (default 500) apart; `refine_hop_geo` uses 150.
- `pewpath.hints.default()`: the shared `Hints` built from the packaged file.

## State and side effects

- There are no mutable module globals. The gazetteer and `hints.json` are package data.
- Functions that take `hints=` default to one shared, read-only `Hints`, built once from the packaged file.
- A `Hints` is read-only once built, so two never affect each other and results don't depend on call order.
- The only things a call changes are the hop dicts you pass in.
- The only files read are the hints JSON files.

## Versioning

pewpath uses semantic versioning. The gazetteer and `hints.json` are data versioned with the library. Adding or fixing places and rules is a minor or patch release, so the result for a given hostname may change between releases.
