# Usage guide

How to place one hostname or a whole trace, read the result, and judge how far to trust it.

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

Hop 2 came in with a country-level GeoIP fix. Its name contains `fra1`, so it is placed in Frankfurt. The other two hops have nothing to go on and are left out.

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

`placed_path` returns `None` when no hop can be placed. Otherwise the result has three keys:

- `path`: one `[lon, lat]` point per place, in order. Consecutive hops in the same place share a point.
- `hops`: for each point, a list of summaries of the hops located there (`ttl`, `ip`, `name`, `rtt`, `asn`, `as_name`, `city`, `cc`, `geo_src`, `geo_conf`, `ix`).
- `tail`: how many hops follow the last placed one. A small number means the target is close to that point.

### What is written back to your hops

`placed_path` also updates the hop dicts you passed in:

| Key | Value |
| --- | --- |
| `geo` | The placement, replaced when a name or exchange gave a better one. |
| `geo_src` | What chose the place: `"geoip"`, `"hostname"`, `"IATA code"`, `"CLLI code"`, `"hint: ..."`, `"ix"`, or `"rtt"` when round-trip times rejected it. |
| `geo_conf` | How far to trust the place: `"high"`, `"medium"` or `"low"` (next section). |
| `geo_rejected` | The old `geo` of a hop that round-trip times ruled out. |

To do this for one hop without building a path, call `pewpath.refine_hop_geo(hop)`.

## How far to trust a placement (`geo_conf`)

For a router, GeoIP often returns the owner's registered address (a backbone router named `tor2` "in Florida"), or data that has gone stale. pewpath treats it as a weak hint and marks every placed hop with `geo_conf`:

| Level | When |
| --- | --- |
| `"high"` | Something other than plain GeoIP chose the place (a router name, an exchange, a cloud range or one of your hints), or the router's name puts it where GeoIP does. |
| `"medium"` | Plain GeoIP that something else supports (see below). |
| `"low"` | Plain GeoIP of a router address with nothing to confirm it. |

A caller that draws the path should show `"low"` hops less firmly than `"high"` ones, and say so.

### Getting from low to medium

There are two ways a plain GeoIP fix becomes `"medium"`:

- **Several databases agree.** Look the address up in more than one GeoIP database and put one `{lat, lon}` per database in `geo["geo_votes"]`. If they agree within 300 km, the hop is `"medium"`. Databases often copy the same registry data, so this is weaker than a name.
- **A hop of the same network is near.** `pewpath.corroborate_geo(hops)`, which `placed_path` calls, raises a `"low"` hop to `"medium"` when a `"medium"` or `"high"` hop of the same ASN is within 300 km.

Two things keep a hop at `"low"` even with votes:

- The databases are spread over more than 300 km.
- The hop's `asn` differs from `geo["asn"]` (the ASN the database implies). The block was probably resold.

### Rules pewpath follows

- A name that stands on its own (numbered site code, CLLI, city word) beats a GeoIP fix more than 150 km away, unless the fix comes from a cloud range or a hint.
- pewpath never infers one address's location from a neighbour or from its covering prefix. IPv4 space has been split up and resold, so a registered or GeoIP location often belongs to a previous owner, and neighbouring addresses can be different networks in different places.
- `corroborate_geo` only raises confidence. It never moves or places a hop.
- Round-trip times can still unplace a hop at any confidence level (next section).
- pewpath cannot tell which hop is the traced destination. Decide in your code how to treat it.

To set `geo_conf` on one hop, call `pewpath.set_geo_conf(hop)`.

## Round-trip time checks

Give each hop an `rtt` in milliseconds and `placed_path` drops placements that the speed of light rules out. `pewpath.drop_impossible_geo(hops)` does only that check.

- A hop whose placement its neighbours' times rule out loses its `geo`. Example: a 22 ms reply placed in Jakarta when its neighbours are in Toronto.
- The old value is kept as `geo_rejected`, and `geo_src` becomes `"rtt"`.
- Hops without an `rtt`, and country-level placements, are left alone.

### If you know where the trace was run from

Pass `origin=(lat, lon)` to `placed_path` or `drop_impossible_geo`. Each reply is then also checked on its own: it came from at most `rtt / 2 * 200` km away, so a 5 ms hop is not in London.

### Limits of the check

- With a single vantage point, round-trip times only bound distance. They reject placements and never create one.
- The traced destination's own reply is one of the hops, so its round-trip time already bounds how far it is from the first public hops.
- pewpath does not tighten the speed-of-light bound for hops it cannot rule out. On real traces, transatlantic and Sydney paths come within about 70% of that bound, so a stricter stretch factor would drop correct hops.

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
