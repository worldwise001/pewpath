# Usage guide

## Look up one hostname

`from_hostname` reads a router name and returns a place and the rule that matched. If the name gives nothing away, both are `None`.

```python
import pewpath

place, how = pewpath.from_hostname("core2.fmt2.he.net")
print(place)   # {'city': 'Fremont', 'cc': 'US', 'lat': 37.55, 'lon': -121.99}
print(how)     # hint: Hurricane Electric router names use their own site codes: ...
```

It recognises:

- airport codes (`fra1`, `lax1`)
- CLLI codes, the city codes North American carriers use (`sttlwa01`)
- city names (`frankfurt`)
- vendor naming schemes listed in the packaged `hints.json` (Hurricane Electric, AWS, Tailscale, Apple)

## Place a whole trace

A trace is a list of hop dicts. Each hop can carry `ttl`, `ip`, `name`, `asn`, and an optional `geo` dict from your GeoIP lookup (`lat`, `lon`, `radius`, `cc`).

```python
hops = [
    {"ttl": 1, "ip": "192.0.2.1", "name": "gw.example.net", "asn": 64500},
    {"ttl": 2, "ip": "198.51.100.1", "name": "ae1.fra1.example.net", "asn": 64501,
     "geo": {"lat": 51.0, "lon": 9.0, "radius": 1000, "cc": "DE"}},
    {"ttl": 3, "ip": "203.0.113.1", "name": "", "asn": 64501},
]

result = pewpath.placed_path(hops)
print(result["path"])   # [[8.68, 50.11]]
```

Hop 2 came in with a country-level GeoIP fix. Its name contains `fra1`, so it is placed in Frankfurt. The other two hops have nothing to go on and are left out.

The result has three keys:

- `path`: one `[lon, lat]` point per place, in order. Consecutive hops in the same place share a point.
- `hops`: for each point, the hops located there.
- `tail`: how many hops follow the last placed one. A small number means the target is close to that point.

`placed_path` returns `None` when no hop can be placed. It also writes what it found back into your hop dicts, as `geo` and `geo_src`. To do that for one hop without building a path, call `pewpath.refine_hop_geo(hop)`.

Hops need an `rtt` (milliseconds) for the speed-of-light check. A hop whose placement the round-trip times rule out, such as a 22 ms reply placed in Jakarta when its neighbours are in Toronto, loses its `geo` (kept as `geo_rejected`, with `geo_src` set to `"rtt"`). `pewpath.drop_impossible_geo(hops)` does only that check.

## GeoIP is a hint, not a fact

For a router, GeoIP often returns the owner's registered address (a backbone router named `tor2` "in Florida"), or data that has gone stale. pewpath treats it as a weak hint and marks every placed hop with `geo_conf`:

- `"high"`: something other than plain GeoIP chose the place (a router name, an exchange, a cloud range or one of your hints), or the router's name puts it where GeoIP does.
- `"medium"`: plain GeoIP, but you looked the address up in several GeoIP databases (put one `{lat, lon}` per database in `geo["geo_votes"]`) and they agree within 300 km. Databases often copy the same registry data, so this is weaker than a name. `pewpath.corroborate_geo(hops)` (which `placed_path` calls) also raises a `"low"` hop to `"medium"` when a `"medium"` or `"high"` hop of the same ASN is within 300 km.
- `"low"`: plain GeoIP of a router address with nothing to confirm it, or a spread of more than 300 km between your databases, or a hop whose ASN differs from `geo["asn"]` (the block was probably resold).

IPv4 space has been split up and resold, so a registered or GeoIP location often belongs to a previous owner, and neighbouring addresses can be different networks in different places. For that reason pewpath never infers one address's location from a neighbour or from its covering prefix; `corroborate_geo` only raises confidence, it never moves or places a hop.

A name that stands on its own (numbered site code, CLLI, city word) beats a GeoIP fix more than 150 km away, unless the fix comes from a cloud range or a hint. Round-trip times can still unplace a hop of either kind (above). `placed_path` carries `geo_conf` on each hop; `pewpath.set_geo_conf(hop)` sets it for one. A caller that draws the path should show `"low"` hops less firmly than `"high"` ones, and say so. The traced destination itself is a different case: pewpath cannot tell which hop it is, so decide that in your code.

If you know where the trace was run from, pass `origin=(lat, lon)` to `placed_path` or `drop_impossible_geo`. Each reply is then also checked on its own: it came from at most `rtt / 2 * 200` km away, so a 5 ms hop is not in London. With a single vantage point round-trip times only bound distance, so they reject placements and never create one. The traced destination's own reply is one of the hops, so its round-trip time already bounds how far it is from the first public hops.

pewpath does not tighten the speed-of-light bound for hops it cannot rule out. On real traces, genuine transatlantic and Sydney paths come within about 70% of that bound, so a stricter stretch factor would drop correct hops.

## Guess the exchange between two networks

`annotate_shared_ixs` looks at each point where the path crosses from one network (ASN) to another. If no hop there is already marked as being on an exchange (an `ix` key), it sets `ix_guess` on the first hop of the new network to the exchanges both networks belong to.

pewpath ships no exchange data. You pass a function that returns the set of exchange names for an ASN:

```python
def ix_names(asn):
    return {"Example-IX"} if asn in (64500, 64501) else set()

pewpath.annotate_shared_ixs(hops, ix_names)
print(hops[1]["ix_guess"])   # ['Example-IX']
```

This is a hint only. The two networks may peer privately or at another exchange.

## Describe an address

`describe_ip` says what one address probably is, from the evidence you pass. It does no I/O: you fetch the data (see [Keeping data current](keeping-data-current.md)) and build it with `pewpath.datasets`.

```python
import pewpath
from pewpath import datasets

data = datasets.Bundle(
    facilities=datasets.from_peeringdb(fac_rows, netfac_rows),
    exchanges=datasets.exchanges_from_peeringdb(ix_rows, ixlan_rows, ixpfx_rows, netixlan_rows),
    cloud=datasets.from_cloud_ranges("aws", ip_ranges_json),
)
facts = pewpath.describe_ip("198.51.100.5", asn=16509, as_name="AMAZON-02", geo=geoip_fix,
                            name=rdns, rtt=21.4, origin=(50.11, 8.68), data=data)
print(facts["provider"])   # {'value': 'Amazon Web Services', 'confidence': 'high', 'how': [...]}
```

Every fact is `{"value", "confidence", "how"}` with `confidence` `"high"`, `"medium"` or `"low"` and `how` a list of short evidence strings. A fact is missing when there is no evidence for it; pewpath never fills one in.

| Fact | From | Confidence |
| --- | --- | --- |
| `network` | the `asn` and `as_name` you pass | high (your data) |
| `provider` | published ranges, then the origin ASN (a public table in `hints.json`: sibling ASNs such as AWS 16509 and 14618 are one provider), then `as_name`, then reverse DNS patterns | high for ranges and ASN, medium for names; lower when sources disagree |
| `cloud` | published ranges: provider, service, region (a CDN range has no place) | high |
| `exchange` | the address is in a peering LAN prefix: exact. With only `asn` and `prev_asn`: exchanges both belong to | high / low |
| `anonymizer` | `{kind, name?}` from lists you pass in: Tor exit or relay (high), VPN or proxy list (medium). A hosting provider alone gives `kind: hosting` (low), worded "datacenter address": it says nothing about VPN use | high / medium / low |
| `reputation` | the blocklists that list the address, most severe first, each `{name, level, kind}`; "listed", not "malicious" (false positives, shared addresses, stale entries) | medium |
| `network_type` | `value` is `residential`, `mobile`, `datacenter`, `other` or `unknown` (absent), `detail` says more. Evidence: Tor/VPN lists and cloud ranges, the hosting flag in the provider table, mobile carrier ASNs and reverse DNS, PeeringDB `info_type`, consumer-style reverse DNS. An access ISP alone is `residential` at low confidence, "residential or business access". Mobile is capped at medium (shared, rotating addresses) | see rules |
| `place` | router name, exchange, cloud region, your hints or GeoIP, with the usual [`geo_conf`](#geoip-is-a-hint-not-a-fact) rules | as `geo_conf`; country-only GeoIP gives just `cc` |
| `datacenter` | a list of PeeringDB facilities of the provider's ASNs, nearest first, near the place and within the round-trip bound | medium at best; low with more than three or a weak GeoIP hint |

`network_type` is the headline: a Tor exit or VPN in an access ISP is `datacenter` (not a home connection), mobile and residential need reverse-DNS or carrier evidence for medium, and an access ISP's ASN alone stays low because those networks carry both home and business lines. `100.64.0.0/10` is shared address space (carrier-grade NAT), never a public address, so it is not a signal here.

Two limits to keep in mind. GeoIP is a weak hint: it is often stale, and IPv4 space is resold. A round-trip time only bounds distance from where it was measured, so it needs `origin` and never places an address by itself. Presence in a facility does not prove an address is there, so `datacenter` is a candidate list, and it is omitted when neither a place nor a round-trip bound narrows it.

