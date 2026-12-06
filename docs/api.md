# API reference

Every public function and object, grouped by task. For worked examples, start with the [usage guide](usage.md).

## Hostnames and places

| Name | What it does |
| --- | --- |
| `from_hostname(name, expect_cc=None, hints=None)` | Place and matching rule for one hostname, or `(None, None)`. |
| `city_lookup(city, cc=None)` | Look up a city in the built-in gazetteer. |
| `places()` | The gazetteer as a list of `{city, cc, lat, lon}` dicts, most important cities first, so a map can label only the first few. |

## Placing any address

`place(evidence, hints=None)` and `place_path(hops, home=None, hints=None)`

One function for a remote host and for a router on a traceroute: both are an address plus what is known about it. Neither call changes what you pass in. The older calls below (`place_host`, `refine_hop_geo`, `placed_path`) still work and are what these two are built on.

`evidence` is a dict. Every key is optional.

| Key | What to pass |
| --- | --- |
| `geo` | The GeoIP or hint record: `lat`, `lon`, `radius` (km), `city`, `cc`, and optionally `loc_src`, `anycast`, `cdn`, `edge`, `geo_votes`, `asn`. |
| `asn` | Origin ASN of the address. |
| `name` | Its reverse-DNS name. |
| `ix` | `{name, city, country}` when the address is on an exchange's peering LAN. |
| `rtt` | A round trip to it in milliseconds. |
| `home` | `[lon, lat]` of the machine that measured `rtt`. Pass it only when it is real. |
| `route` | `[lon, lat]` of the best-placed hop before it on your own traceroute. |
| `pops`, `pop_asn` | The CDN PoPs that serve you, as for `place_host`. |

Evidence is used in this order, strongest first:

1. A hint or a published cloud range the record already carries (`geo["loc_src"]`).
2. The exchange whose peering LAN holds the address.
3. A site, airport or city code in its name.
4. The one site of a single-site network from the hints, when GeoIP has no city.
5. Anycast or a CDN edge: no place of its own, or the PoP that serves you when you pass it.
6. `route`, when the GeoIP answer is vague or ruled out.
7. GeoIP at city level. Confidence is `"low"` unless the name or several databases confirm it.
8. Unplaced.

`how` is written once, here, as short labels a panel can show as they are, not sentences. The first says what placed the address (`GeoIP: Paris ±20 km`, `name: Toronto (CLLI code)`, `country only (US)`); the rest say what was ruled out or assumed (`5 ms ping rules out GeoIP`).

Two checks apply throughout. A round trip too short for the distance removes a place, including one a name chose. A database's shrug is never a place: 0,0 and a country centroid for any network, Kansas City or mid-US for a big provider.

`place` returns one fact, `{value, confidence, how}`. `value` has these keys:

| Key | Meaning |
| --- | --- |
| `via` | What placed it: `"hint"`, `"cloud"`, `"ix"`, `"name"`, `"asn"`, `"pop"`, `"anycast"`, `"edge"`, `"traceroute"`, `"geoip"`, another `loc_src` the record carries, or `"unplaced"`. |
| `at` | `[lon, lat]` to draw it at, or `None`. |
| `city`, `cc` | Of that place when known. `cc` alone when only the country is known. |
| `pop` | The PoP dict when `via` is `"pop"`. |
| `anycast`, `edge` | The address has no single place (anycast), or is a CDN box near you (edge). |
| `unplaced` | Nothing supports a place: don't draw it. |
| `ping_bad` | A round trip ruled out the place the evidence pointed to. |
| `coarse` | A guess: unplaced, or placed only by registry address. |
| `approx` | `[lon, lat]` of the vague or rejected point, for a map that shows unplaced addresses on request. |
| `rejected` | The `geo` record that was thrown out, when one was. |
| `rule` | The name rule that matched when `via` is `"name"` (`"IATA code"`, `"CLLI code"`, `"hint: ..."`). |

`place_path` returns `{"hops": [...], "path": ...}`. Each hop is a copy of yours with `place` (its fact) plus `geo`, `geo_src` and `geo_conf` as the hop functions set them. `path` is what `placed_path` returns, or `None`; each hop summary in it also carries the fact's `how`. Each hop is placed exactly as `place` would place a host with the same evidence. Then the checks that need the rest of the path run: reply times between hops, and a same-network neighbour raising a low confidence. A hop that an earlier run rejected is judged again from its original record.

One difference from `placed_path`: a router of an anycast network that only GeoIP places is not a point on the path, because `place` gives such an address no place of its own. A name or an exchange still places it.

## Hops and paths

These take the hop dicts described in the [usage guide](usage.md#place-a-whole-trace), change them in place and return them.

| Name | What it does |
| --- | --- |
| `placed_path(hops, hints=None, origin=None)` | Refine every hop, drop impossible ones, corroborate, then return the map points (or `None`). |
| `refine_hop_geo(hop, hints=None)` | Update one hop's `geo`, `geo_src` and `geo_conf`. |
| `set_geo_conf(hop, hints=None)` | Set `geo_conf`: `"high"`, `"medium"` (GeoIP databases agree) or `"low"` (plain GeoIP of a router). Unplaces a big provider's router that GeoIP put on a Kansas guess. |
| `corroborate_geo(hops, km=300)` | Raise a `"low"` hop to `"medium"` when a better-placed hop of the same ASN is near. |
| `drop_impossible_geo(hops, slack_km=100, origin=None)` | Unplace hops that the round-trip times rule out. With `origin=(lat, lon)`, also check each hop on its own. |
| `annotate_shared_ixs(hops, ix_names)` | Set `ix_guess` at network boundaries. |

## Placing a host

`place_host(geo, asn=None, *, pops=None, pop_asn=None, route=None, rtt=None, home=None, hints=None)`

Works out where one remote host sits on a map, and how sure that is. It uses only what you pass in. It fetches nothing and draws nothing.

Pass what you already know about the host:

| Argument | What to pass |
| --- | --- |
| `geo` | Its GeoIP or hint record, a dict that may carry `lat`, `lon`, `radius` (km), `loc_src`, `anycast`, `cdn` and `edge`. |
| `asn` | Its origin ASN. |
| `pops`, `pop_asn` | The CDN PoPs that serve you: `pops` is `{provider: {lat, lon, ...}}` and `pop_asn` is `{asn: provider}`. |
| `route` | The last placed hop of a traceroute to it, as `[lon, lat]`. |
| `rtt` | A ping time in milliseconds. With `home`, it can rule out the GeoIP position. It also checks a network listed as an edge network by ASN: a round trip over 40 ms is too slow for a nearby PoP, so the host is not called an edge. |
| `home` | Your own location as `[lon, lat]`. Pass it only when it is real. |

It returns one fact, `{value, confidence, how}`. `confidence` is `"high"` when a cloud range, hint or hostname placed it, `"low"` when it is unplaced, anycast, edge, registry-placed or placed by traceroute, and `"medium"` otherwise. `how` is a list of strings. `value` is a dict with these keys:

| Key | Meaning |
| --- | --- |
| `via` | What placed it: `"pop"`, `"anycast"`, `"traceroute"`, `"edge"`, the record's own `loc_src` (`cloud`, `hint`, `hostname`, `asn`, `registry`) or `"geoip"`. |
| `at` | `[lon, lat]` when a position is known, else `None`. |
| `pop` | The PoP dict when `via` is `"pop"`. |
| `anycast`, `edge` | The address has no single place (anycast), or is a CDN box near you (edge). |
| `unplaced` | Nothing better than "somewhere in this country": don't draw it on a centroid. |
| `ping_bad` | A ping time from `home` rules out a plain GeoIP position. The host is then `unplaced`, or placed by `route` when you pass one. |
| `coarse` | A guess: unplaced, or placed only by registry address. |

`place_host` falls back to `route` when both of these hold:

- The GeoIP record is vague: it has no `lat`, its `radius` is 500 km or more, or it is a Kansas guess (below).
- Nothing better placed the host: not anycast, a CDN, a located `loc_src` or a matching PoP.

A host of a network marked `own_datacenter` in the [hints](hints-format.md#asn) answers from inside that network's datacenters, so the placed hop is only the nearest one before it. `place_host` still uses it, at low confidence, and `how` says so.

**Kansas guesses.** GeoIP databases drop a block they cannot place on Kansas City or the middle of the US. For a big provider (an `own_datacenter` network or one in the provider ASN table), `place_host` treats such a fix as vague. The hop functions do the same: `set_geo_conf`, `refine_hop_geo` and `placed_path` unplace such a router, keep the old fix as `geo_rejected` and set `geo_src` to `"kansas"`. A fix that a name, an exchange, a cloud range or a hint chose is kept.

**0,0.** A GeoIP fix within half a degree of 0,0 is a database's "no answer", for any network. `place_host` treats it as vague, and the hop functions unplace it with `geo_src` `"null"`.

`ping_rules_out(home, ll, rtt, radius=0, slack=100)` is the check behind `ping_bad`. It is true when a round trip from `home` is too short to reach `ll` at light-in-fibre speed. `home` and `ll` are `[lon, lat]`, `rtt` is in milliseconds, `radius` is the error radius of `ll` in km and `slack` is extra km allowed on top.

## Addresses

`describe_ip(ip, *, asn=None, geo=None, name=None, rtt=None, data=None, hints=None, as_name=None, prev_asn=None, origin=None, now=None)`

Returns what one address probably is, as a dict of facts. Each fact is `{value, confidence, how}` and is absent without evidence. The possible facts:

- `network`
- `provider`
- `cloud`
- `exchange`
- `anonymizer`
- `reputation`
- `network_type`
- `place`

Arguments: [Describe an address](describe-ip.md). Evidence, confidence and `value` shape of each fact: [Facts from `describe_ip`](facts.md).

## Hints

| Name | What it does |
| --- | --- |
| `load(extra=())` | Build a read-only `Hints` from the packaged file plus the paths you list. |
| `Hints` | The hints object that `load` returns. |
| `pewpath.hints.default()` | The shared `Hints` built from the packaged file. |

Loading your own file: [Custom hints](hints.md). File format and the `Hints` attributes: [Hints file format](hints-format.md).

## Datasets

`pewpath.datasets` builds immutable reference datasets from rows you fetched. The builders do no I/O. Keep the raw rows and rebuild after upgrading pewpath.

| Builder | Input | Returns |
| --- | --- | --- |
| `from_peeringdb(fac_rows, netfac_rows, ix_rows=None, ixfac_rows=None)` | PeeringDB `fac` and `netfac` rows, plus `ix` and `ixfac` for exchange names | `Facilities` |
| `exchanges_from_peeringdb(ix_rows, ixlan_rows, ixpfx_rows, netixlan_rows=None)` | PeeringDB `ix`, `ixlan`, `ixpfx` and `netixlan` rows | `Exchanges` |
| `from_cloud_ranges(provider, payload)` | A provider's published range list | `pewpath.cloud.CloudRanges` |
| `networks_from_peeringdb(net_rows)` | PeeringDB `net` rows | `Networks` |
| `from_cidr_list(kind, name, lines, level=None, fetched_at=None, max_entries=1_000_000)` | Published text of IPs or CIDRs | `iplist.AddressList` |
| `from_tor_exit_list(lines, fetched_at=None)` | The Tor Project bulk exit list | `AddressList`, kind `tor-exit` |
| `from_onionoo(relays_json, fetched_at=None)` | Onionoo `details` output | `AddressList`, kind `tor-relay` |
| `from_mullvad_relays(relays_json, fetched_at=None)` | Mullvad's public relay list | `AddressList`, kind `vpn`, named "Mullvad" |

What to fetch for each, and how often: [Data sources](data-sources.md).

### Facilities

A facility is where a network is present, not where one IP is.

| `Facilities` member | Returns |
| --- | --- |
| `by_asn(asn)` | Facilities where the ASN is present. |
| `near(lat, lon, km, asn=None)` | Facilities within `km` of a point, nearest first. |
| `asns()` | Every ASN with at least one facility. |
| `schema`, `source` | Dataset schema version and source name. |

Each `Facility` has:

- `id`
- `name`
- `city`
- `cc`
- `lat`
- `lon`
- `nets`
- `asns`
- `ixs`
- `url`

### Exchanges

| `Exchanges` member | Returns |
| --- | --- |
| `at(ip)` | The exchange whose peering LAN holds the address (longest prefix), or `None`. |
| `port_asn(ip)` | The ASN PeeringDB lists for exactly that address. |
| `members(ix)` | The ASNs with a port at the exchange. |
| `of_asn(asn)` | The exchanges of a network. |
| `names_of_asn(asn)` | The same, as a set of names. This is what `annotate_shared_ixs` wants. |

The builder skips a prefix whose `ixlan` is unknown. It never guesses.

### Cloud ranges

`provider` selects the parser and the payload type:

| `provider` | `payload` |
| --- | --- |
| `"aws"`, `"gcp"`, `"oracle"` | parsed JSON |
| `"digitalocean"`, `"linode"` | RFC 8805 geofeed text |

`CloudRanges.lookup(ip)` returns a dict for the longest matching prefix, or `None`. Its keys:

- `provider`
- `service`
- `region`
- `cdn`
- `place` (CDN ranges have no place)
- `prefix`

### Networks

`Networks.get(asn)` returns a `Network`, or `None`. Its `info_type` is PeeringDB's self-declared type (Cable/DSL/ISP, Content, NSP, Enterprise, Educational/Research, ...).

### Address lists

`from_cidr_list` reads bare IPs or CIDRs, v4 and v6, with `#` and `;` comments.

`kind` is one of:

- `"tor-exit"`
- `"tor-relay"`
- `"vpn"`
- `"proxy"`
- `"blocklist"` (give `level`; 1 = fewest false positives)

Behaviour:

- More than `max_entries` ranges raises `ValueError` rather than keeping part of a list.
- The builder merges ranges and stores them compactly. A lookup is a binary search.
- `from_onionoo` takes the OR addresses of all running relays.

Two wrappers look an address up across several lists:

- `datasets.Anonymizers(lists).at(ip)` returns the matching lists, ordered exit, relay, vpn, proxy.
- `datasets.Reputation(lists).at(ip)` returns the matching blocklists, most severe (lowest level) first.

Being listed is not proof of anything: blocklists have false positives, shared addresses and stale entries.

### Bundle

`datasets.Bundle(facilities=None, exchanges=None, cloud=(), lists=(), networks=None)` holds the datasets that `describe_ip(data=...)` can use.

- `facilities` is carried for your own use. `describe_ip` does not read it.

- `cloud` is one `CloudRanges` or a tuple.
- `lists` carries address lists, and `networks` a `Networks`.
- `fetched_at` on a list plus `now=` on `describe_ip` puts "fetched 2h ago" in a fact's `how`.
- Expiry is yours: drop a list that is too old before building the bundle.

## `pewpath.geohint` helpers

- `pewpath.geohint.PLACES`: the gazetteer of cities.
- `pewpath.geohint.is_coarse(geo)`: true when a GeoIP fix only knows the country, or nothing.
- `pewpath.geohint.contradicts(geo, place, km=500)`: true when a GeoIP fix and a place are more than `km` apart. `refine_hop_geo` uses 150.
- `pewpath.geohint.is_kansas_guess(geo)`: true when a GeoIP fix sits on Kansas City or the middle of the US, where databases put blocks they cannot place.

## State and side effects

- There are no mutable module globals. The gazetteer and `hints.json` are package data.
- Functions that take `hints=` default to one shared, read-only `Hints`, built once from the packaged file.
- A `Hints` is read-only once built, so two never affect each other and results don't depend on call order.
- The only things a call changes are the hop dicts you pass in.
- The only files read are the hints JSON files.

## Versioning

pewpath uses semantic versioning. The gazetteer and `hints.json` are data versioned with the library. Adding or fixing places and rules is a minor or patch release, so the result for a given hostname may change between releases.
