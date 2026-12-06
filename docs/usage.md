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

- airport codes (`fra1`, `lax1`)
- CLLI codes, the city codes North American carriers use (`sttlwa01`)
- city names (`frankfurt`)
- vendor naming schemes listed in the packaged `hints.json` (Hurricane Electric, AWS, Tailscale, Apple)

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

result = pewpath.placed_path(hops)
print(result["path"])   # [[8.68, 50.11]]
print(result["tail"])   # 1
```

Hop 2 came in with a country-level GeoIP fix. Its name contains `fra1`, so pewpath places it in Frankfurt. The other two hops give pewpath nothing to go on, so it leaves them out.

### Hop keys you can pass

Every key is optional.

| Key | Meaning |
| --- | --- |
| `ttl`, `ip` | Position and address of the hop. |
| `name` | Reverse DNS name of the router. |
| `asn` | Origin AS number of the address. |
| `rtt` | Round-trip time in milliseconds. Needed for the [round-trip checks](#round-trip-time-checks). |
| `geo` | Your GeoIP fix: `lat`, `lon`, `radius` (km), `cc`, `city`. A fix without `city`, or with a radius of 500 km or more, counts as country-level. |
| `ix` | Set this when the address is on an exchange's peering LAN: a dict with the exchange's `name`, `city` and `country`. |

### The result

`placed_path` returns `None` when it can place no hop. Otherwise the result has three keys:

- `path`: one `[lon, lat]` point per place, in order. Consecutive hops in the same place share a point.
- `hops`: for each point, a list of summaries of the hops located there (`ttl`, `ip`, `name`, `rtt`, `asn`, `as_name`, `city`, `cc`, `geo_src`, `geo_conf`, `ix`).
- `tail`: how many hops follow the last placed one. A small number means the target is close to that point.

### What is written back to your hops

`placed_path` also updates the hop dicts you passed in:

| Key | Value |
| --- | --- |
| `geo` | The placement, replaced when a name or exchange gave a better one. |
| `geo_src` | What chose the place: `"geoip"`, `"hostname"`, `"IATA code"`, `"CLLI code"`, `"hint: ..."` or `"ix"`. When pewpath rejected the place instead: `"rtt"` (round-trip times rule it out) or `"kansas"` (a big provider's router on GeoIP's Kansas City or mid-US default) or `"null"` (GeoIP answered 0,0). |
| `geo_conf` | How far to trust the place: `"high"`, `"medium"` or `"low"` (next section). |
| `geo_rejected` | The old `geo` of a hop whose place pewpath rejected. |

To do this for one hop without building a path, call `pewpath.refine_hop_geo(hop)`.

## Read the confidence (`geo_conf`)

Every placed hop carries `geo_conf`, which says how far to trust the place:

- `"high"`: a router name, an exchange, a cloud range or one of your hints chose it.
- `"medium"`: plain GeoIP that something else supports.
- `"low"`: plain GeoIP of a router address with nothing to confirm it.

Draw `"low"` hops less firmly than `"high"` ones, and say so. To set `geo_conf` on one hop, call `pewpath.set_geo_conf(hop)`.

Why GeoIP is only a hint, and the exact rules for each level: [How pewpath judges a placement](confidence.md).

## Round-trip time checks

Give each hop an `rtt` in milliseconds and `placed_path` drops placements that the speed of light rules out. `pewpath.drop_impossible_geo(hops)` does only that check.

- A hop whose placement its neighbours' times rule out loses its `geo`. Example: a 22 ms reply placed in Jakarta when its neighbours are in Toronto.
- pewpath keeps the old value as `geo_rejected` and sets `geo_src` to `"rtt"`.
- It leaves hops without an `rtt`, and country-level placements, alone.

### If you know where the trace ran from

Pass `origin=(lat, lon)` to `placed_path` or `drop_impossible_geo`. Each reply is then also checked on its own: it came from at most `rtt / 2 * 200` km away, so a 5 ms hop is not in London.

Round-trip times only reject placements; they never create one. What the check can and cannot do: [Limits of the round-trip check](confidence.md#limits-of-the-round-trip-check).

## Place one host

`place_host` says where one remote host belongs on a map. Pass what you know: its GeoIP record, its ASN, and the last placed hop of a traceroute to it. Here GeoIP knows only the country and the network is AWS, so the host goes to the traceroute's last hop, at low confidence:

```python
import pewpath

fact = pewpath.place_host({"cc": "US"}, 16509, route=[8.68, 50.11])
print(fact["value"]["via"], fact["value"]["at"], fact["confidence"])   # traceroute [8.68, 50.11] low
print(fact["how"][0])   # last placed hop of our own traceroute
```

Every argument and result key: [API reference](api.md#placing-a-host).

## Place a host and a router the same way

`place` takes everything known about one address as a dict and returns the same kind of fact. It applies the router-name and exchange rules to hosts too, so a host and a hop with the same evidence get the same place. `place_path` does this for a whole trace and returns copies; it does not change your hops.

```python
fact = pewpath.place({"geo": {"lat": 26.14, "lon": -80.12, "radius": 5, "city": "Fort Lauderdale", "cc": "US"},
                      "name": "hundredgige0-0-0-7.core3.tor2.he.net"})
print(fact["value"]["via"], fact["value"]["city"], fact["confidence"])   # name Toronto high

result = pewpath.place_path(hops, home=[-79.38, 43.65])
for hop in result["hops"]:
    print(hop["ip"], hop["place"]["value"]["city"], hop["place"]["how"][0])
```

Every key: [API reference](api.md#placing-any-address).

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
