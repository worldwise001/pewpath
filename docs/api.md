# API reference

## Top-level functions

| Name | What it does |
| --- | --- |
| `from_hostname(name, expect_cc=None, hints=None)` | Place and matching rule for one hostname, or `(None, None)`. |
| `city_lookup(city, cc=None)` | Look up a city in the built-in gazetteer. |
| `refine_hop_geo(hop, hints=None)` | Update one hop's `geo`, `geo_src` and `geo_conf` in place. |
| `set_geo_conf(hop, hints=None)` | Set `geo_conf`: `"high"`, `"medium"` (GeoIP databases agree) or `"low"` (plain GeoIP of a router). |
| `corroborate_geo(hops, km=300)` | Raise a `"low"` hop to `"medium"` when a better-placed hop of the same ASN is near. |
| `drop_impossible_geo(hops, slack_km=100, origin=None)` | Unplace hops that the round-trip times rule out; with `origin=(lat, lon)` also each hop on its own. |
| `placed_path(hops, hints=None, origin=None)` | Refine every hop, drop impossible ones, corroborate, then return the map points. |
| `describe_ip(ip, *, asn, geo, name, rtt, data, hints, as_name, prev_asn, origin, now)` | What one address probably is: `network`, `provider`, `cloud`, `exchange`, `anonymizer`, `reputation`, `network_type`, `place`, `datacenter`, each `{value, confidence, how}`; absent without evidence. See [Describe an address](usage.md#describe-an-address). |
| `annotate_shared_ixs(hops, ix_names)` | Set `ix_guess` at network boundaries. |
| `load(extra_paths)` | Build a read-only `Hints` from the packaged file plus yours. |
| `Hints` | The hints object that `load` returns. |

## Submodules

- `pewpath.geohint.PLACES`: the gazetteer of cities.
- `pewpath.geohint.is_coarse(geo)`: true when a GeoIP fix only knows the country, or nothing.
- `pewpath.geohint.contradicts(geo, place)`: true when a GeoIP fix and a place are more than `km` (default 500) apart; `refine_hop_geo` uses 150.
- `pewpath.hints.default()`: the shared `Hints` built from the packaged file.
- `pewpath.datasets.from_peeringdb(fac_rows, netfac_rows, ix_rows=None, ixfac_rows=None)`: build an immutable `Facilities` from PeeringDB `fac` and `netfac` rows (plus `ix` and `ixfac` for exchange names). You fetch the rows; the builder does no I/O. `Facilities` has `by_asn(asn)`, `near(lat, lon, km, asn=None)` (nearest first), `asns()`, `schema` and `source`; each `Facility` has `id`, `name`, `city`, `cc`, `lat`, `lon`, `nets`, `asns`, `ixs` and `url`. A facility is where a network is present, not where one IP is. Keep the raw rows and rebuild after upgrading pewpath.
- `pewpath.datasets.exchanges_from_peeringdb(ix_rows, ixlan_rows, ixpfx_rows, netixlan_rows=None)`: an immutable `Exchanges` from PeeringDB `ix`, `ixlan`, `ixpfx` and `netixlan` rows. `at(ip)` is the exchange whose peering LAN holds the address (longest prefix), `port_asn(ip)` the ASN PeeringDB lists for exactly that address, `members(ix)` the ASNs with a port, `of_asn(asn)` and `names_of_asn(asn)` the exchanges of a network (the latter is what `annotate_shared_ixs` wants). A prefix whose `ixlan` is unknown is skipped, never guessed.
- `pewpath.datasets.from_cloud_ranges(provider, payload)`: a `pewpath.cloud.CloudRanges` from a published list: `provider` is `"aws"`, `"gcp"`, `"oracle"` (parsed JSON) or `"digitalocean"`, `"linode"` (RFC 8805 geofeed text). `lookup(ip)` returns provider, service, region, `cdn`, `place` and `prefix` for the longest matching prefix, or `None`. CDN ranges have no place.
- `pewpath.datasets.Bundle(facilities=None, exchanges=None, cloud=())`: the datasets `describe_ip(data=...)` can use; `cloud` is one `CloudRanges` or a tuple.
- `pewpath.datasets.from_cidr_list(kind, name, lines, level=None, fetched_at=None, max_entries=1_000_000)`: an `iplist.AddressList` from published text (bare IPs or CIDRs, v4 and v6, `#` and `;` comments). `kind` is `"tor-exit"`, `"tor-relay"`, `"vpn"`, `"proxy"` or `"blocklist"` (give `level`, 1 = fewest false positives). More than `max_entries` ranges raises `ValueError` rather than keeping part of a list. Ranges are merged and stored compactly, and a lookup is a binary search.
- `from_tor_exit_list(lines, fetched_at=None)`, `from_onionoo(relays_json, fetched_at=None)` (all running relays' OR addresses, `tor-relay`) and `from_mullvad_relays(relays_json, fetched_at=None)` (`vpn`, "Mullvad") build lists from the Tor Project bulk exit list, Onionoo `details` output and Mullvad's public relay list.
- `datasets.Reputation(lists).at(ip)` and `datasets.Anonymizers(lists).at(ip)` return the matching lists, most severe first (blocklists by level; anonymizers as exit, relay, vpn, proxy). Being listed is not proof of anything: blocklists have false positives, shared addresses and stale entries.
- `datasets.networks_from_peeringdb(net_rows)`: `Networks.get(asn)` gives PeeringDB's self-declared `info_type` (Cable/DSL/ISP, Content, NSP, Enterprise, Educational/Research, ...).
- `Bundle(..., lists=(), networks=None)` carries lists and networks to `describe_ip`. `fetched_at` on a list plus `now=` on `describe_ip` puts "fetched 2h ago" in a fact's `how`. Expiry is yours: drop a list that is too old before building the bundle.
- `Hints` also carries `provider_kinds` (provider name to `hosting`, `transit` or `vpn`), `mobile_asns` and `mobile_names` (mobile carriers), and `ptr` (reverse-DNS patterns for `residential`, `mobile` and `octets`), all from `hints.json` and extendable.
- `Hints` also carries a `provider` section of `hints.json`: `provider_asns` (origin ASN to provider name; sibling ASNs of one company share a name), `provider_clouds`, and regex rules for reverse DNS (`provider_hosts`) and the registry AS name (`provider_names`). Extra hint files can add to all of them.

## State and side effects

- There are no mutable module globals. The gazetteer and `hints.json` are package data.
- Functions that take `hints=` default to one shared, read-only `Hints`, built once from the packaged file.
- A `Hints` is read-only once built, so two never affect each other and results don't depend on call order.
- The only things a call changes are the hop dicts you pass in.
- The only files read are the hints JSON files.

What data each function wants, and how to keep it fresh: [Keeping data current](keeping-data-current.md).

## Versioning

pewpath uses semantic versioning. The gazetteer and `hints.json` are data versioned with the library. Adding or fixing places and rules is a minor or patch release, so the result for a given hostname may change between releases.
