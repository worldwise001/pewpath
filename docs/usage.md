# Usage guide

A guide to placing one hostname or a whole trace and reading the result.

To describe a single address instead of a path, see [Describe an address](describe-ip.md).

## Look up one hostname

`from_hostname` reads a router name and returns a place and the rule that matched. If the name gives nothing away, both are `None`.

```python
import pewpath

place, how = pewpath.from_hostname("core2.fmt2.he.net")
print(place)   # {'city': 'Fremont', 'cc': 'US', 'lat': 37.55, 'lon': -121.99}
print(how)     # hint: Hurricane Electric site code
```

When a hostname rule matches, as it does here, `how` is `hint: ` followed by the rule's `note` up to its first colon.

`from_hostname` recognises:

- airport codes (`fra1`, `lax1`), and four-letter ICAO airport codes (`kord`, `cyyz`, `egll`), which count only when the GeoIP country agrees. The airports are those of the cities in the built-in gazetteer, whose codes come from the OurAirports table (public domain, every airport with both an IATA and an ICAO code)
- CLLI codes, the city codes North American carriers use (`sttlwa01`)
- city names (`frankfurt`), and a city name with a device role glued on (`ashburnbk`, `londonbb`, `chicagocr`): the city must be a whole gazetteer name of five or more letters and the rest a known role such as `bk`, `bb`, `cr`, `gw` or `core`
- vendor naming schemes listed in the packaged `hints.json` (Hurricane Electric, AWS, Google, Akamai, GitHub, Tailscale, Apple, Arelion, Hetzner, CDN77, Microsoft's `ntwk.msn.net` backbone, Bell's border routers). The gazetteer also knows metro codes such as `ymq` (Montreal)

To add your own naming schemes, see [Custom hints](hints.md). In a rule's `note`, write a short rule name before any example, because the part before the colon is what `how` shows.

## Place a whole trace

A trace is a list of hop dicts. You run the traceroute and the lookups; pewpath only reads the dicts.

```python
import pewpath

hops = [
    {"ttl": 1, "ip": "192.0.2.1", "name": "gw.example.net", "asn": 64500},
    {"ttl": 2, "ip": "198.51.100.1", "name": "ae1.fra1.example.net", "asn": 64501,
     "geo": {"lat": 51.0, "lon": 9.0, "radius": 1000, "cc": "DE"}},
    {"ttl": 3, "ip": "203.0.113.1", "name": "", "asn": 64501},
]

result = pewpath.place_path(hops)
print(result["path"]["path"])   # [[8.68, 50.11]]
print(result["path"]["tail"])   # 1
for hop in result["hops"]:
    print(hop["ip"], hop["place"]["value"]["city"], hop["place"]["how"])
# 192.0.2.1 None ['no location data']
# 198.51.100.1 Frankfurt ['name: Frankfurt (IATA code)']
# 203.0.113.1 None ['no location data']
```

Hop 2 came in with a country-level GeoIP fix. Its name contains `fra1`, so pewpath places it in Frankfurt. The other two hops give pewpath nothing to go on, so it leaves them out. `place_path` does not change the hops you pass in.

### Hop keys you can pass

Every key is optional.

| Key | Meaning |
| --- | --- |
| `ttl`, `ip` | Position and address of the hop. |
| `name` | Reverse DNS name of the router. |
| `asn` | Origin AS number of the address. |
| `rtt` | Round-trip time in milliseconds. Needed for the [round-trip checks](#round-trip-time-checks). |
| `geo` | Your GeoIP fix: `lat`, `lon`, `radius` (km), `cc`, `city`. A fix without `city`, or with a radius of 500 km or more, counts as country-level. Add `geo_votes` to give several sources' fixes, each optionally with a `weight`: [the entries](api.md#geo_votes-entries). |
| `ix` | Set this when the address is on an exchange's peering LAN: a dict with the exchange's `name`, `city` and `country`. |

### The result

`place_path` returns a dict with two keys.

`hops` is a copy of your hops. Each copy gains:

| Key | Value |
| --- | --- |
| `place` | The placement fact: `{value, confidence, how}` (see [Place one address](#place-one-address)). |
| `geo` | The placement, replaced when a name or exchange gave a better one, or `None` when pewpath rejected it. |
| `geo_src` | What chose the place: `"geoip"`, `"IATA code"`, `"ICAO code"`, `"CLLI code"`, `"hint: ..."` or `"ix"`. When pewpath rejected the place instead: `"rtt"` (round-trip times rule it out), `"kansas"` (a big provider's router on GeoIP's Kansas City or mid-US default), `"hq"` (a big provider's router on GeoIP's headquarters city) or `"null"` (GeoIP answered 0,0). |
| `geo_conf` | How far to trust the place: `"high"`, `"medium"` or `"low"` (next section). |
| `geo_rejected` | The old `geo` of a hop whose place pewpath rejected. |
| `geo_notes` | Present only when one trusted, weighted vote made the confidence `"medium"`: short labels naming that source and any weaker source it outweighed. The same labels end the hop's `how`. See [Getting from low to medium](confidence.md#getting-from-low-to-medium). |

`path` is `None` when no hop could be placed. Otherwise it has three keys:

- `path`: one `[lon, lat]` point per place, in order. Consecutive hops in the same place share a point.
- `hops`: for each point, a list of summaries of the hops located there (`ttl`, `ip`, `name`, `rtt`, `asn`, `as_name`, `city`, `cc`, `geo_src`, `geo_conf`, `ix`, `how`).
- `tail`: how many hops follow the last placed one. A small number means the target is close to that point.

You can pass saved output back in. A hop that an earlier run rejected is judged again from its original record.

## Read the confidence

Every fact carries `confidence`, and every placed hop the same value as `geo_conf`:

- `"high"`: a router name, an exchange, a cloud range or one of your hints chose it.
- `"medium"`: plain GeoIP that something else supports.
- `"low"`: plain GeoIP with nothing to confirm it, or no place at all.

Draw `"low"` places less firmly than `"high"` ones, and say so.

Why GeoIP is only a hint, and the exact rules for each level: [How pewpath judges a placement](confidence.md).

## Round-trip time checks

Give each hop an `rtt` in milliseconds and `place_path` drops placements that the speed of light rules out.

- A hop whose placement its neighbours' times rule out loses its `geo`. Example: a 22 ms reply placed in Jakarta when its neighbours are in Toronto.
- pewpath keeps the old value as `geo_rejected` and sets `geo_src` to `"rtt"`.
- A plain GeoIP fix that follows a well-placed hop too closely in time is dropped the same way. A reply no slower than the hop before it cannot come from 9,500 km further on: a router named in Tokyo followed by a GeoIP "Tempe" 0 ms later has a stale fix. A name, hint, exchange or cloud range is never judged against its neighbour this way.
- It leaves hops without an `rtt`, and country-level placements, alone.

### If you know where the trace ran from

Pass `home=[lon, lat]` to `place_path`. Each reply is then also checked on its own: it came from at most `rtt / 2 * 200` km away, so a 5 ms hop is not in London. `place` does the same for one address when you give it `rtt` and `home`.

Round-trip times only reject placements; they never create one. What the check can and cannot do: [Limits of the round-trip check](confidence.md#limits-of-the-round-trip-check).

## Place one address

`place` says where one address belongs on a map: a remote host or a router, it makes no difference. Pass what you know as a dict. Here GeoIP knows only the country and the network is AWS, so the host goes to the best-placed hop of your traceroute to it, at low confidence:

```python
import pewpath

fact = pewpath.place({"geo": {"cc": "US"}, "asn": 16509, "route": [8.68, 50.11]})
print(fact["value"]["via"], fact["value"]["at"], fact["confidence"])   # traceroute [8.68, 50.11] low
print(fact["how"])   # ['last placed traceroute hop', 'provider network: best prior hop']
```

A name is evidence for a host as much as for a router:

```python
fact = pewpath.place({"geo": {"lat": 26.14, "lon": -80.12, "radius": 5, "city": "Fort Lauderdale", "cc": "US"},
                      "name": "hundredgige0-0-0-7.core3.tor2.he.net"})
print(fact["value"]["via"], fact["value"]["city"], fact["confidence"])   # name Toronto high
```

`how` is a list of short labels meant to be shown as they are. Every evidence and result key: [API reference](api.md#placing-an-address).

## Guess the exchange between two networks

`annotate_shared_ixs` looks at each point where the path crosses from one network (ASN) to another. If no hop there is already marked as being on an exchange (an `ix` key), it sets `ix_guess` on the first hop of the new network to the exchanges both networks belong to.

pewpath ships no exchange data. You pass a function that returns the set of exchange names for an ASN. This continues from the `hops` above:

```python
def ix_names(asn):
    return {"Example-IX"} if asn in (64500, 64501) else set()

pewpath.annotate_shared_ixs(hops, ix_names)
print(hops[1]["ix_guess"])   # ['Example-IX']
```

This is a hint only. The two networks may peer privately or at another exchange.

To build `ix_names` from PeeringDB data, see `exchanges_from_peeringdb` in the [API reference](api.md#exchanges).
