# Custom hints

How to add your own hostname rules and network facts on top of the ones pewpath ships.

## Write a hints file

Hints live in a JSON file. This one maps `site-7.example.net` to Toronto:

```json
{
  "hostname": [
    {"pattern": "^site-(\\d+)\\.example\\.net$", "map": {"7": "Toronto"}}
  ]
}
```

## Load it and pass it as `hints=`

Save the JSON above as `my-hints.json`, then:

```python
import pewpath

mine = pewpath.load(["my-hints.json"])   # packaged hints plus your file
print(mine.errors)                       # ()

place, how = pewpath.from_hostname("site-7.example.net", hints=mine)
print(place["city"])                     # Toronto
```

The same `hints=mine` argument works on:

- `pewpath.refine_hop_geo(hop, hints=mine)`
- `pewpath.place_host(geo, asn, hints=mine)`
- `pewpath.placed_path(hops, hints=mine)`
- `pewpath.set_geo_conf(hop, hints=mine)`
- `pewpath.describe_ip(ip, hints=mine)`

`load` returns a new, read-only `Hints` object and changes nothing global. Calls without `hints=` keep using the packaged file.

## Check for errors

Nothing raises on a bad file, so look at `mine.errors` after loading:

- A file or entry that can't be parsed is recorded in `mine.errors`.
- A path that doesn't exist is skipped silently and is not recorded.

## File format

Every section is optional. Most files only need `hostname`.

### `hostname`

A list of rules. Each has a `pattern` (a regular expression, matched case-insensitively) and one way to turn a match into a place:

- `"map": {...}` maps capture group 1 to a city name.
- `"iata": 1` treats that capture group as an airport code.
- `"city"` and `"cc"` give one fixed place for every match.

An optional `"note"` names the rule. `from_hostname` reports a match as `hint: ` followed by the note up to its first colon, so start the note with a short name and put any example after the colon. A rule without a note is reported by its pattern, a note with no colon is reported whole, and the text is cut at 80 characters. A note of `"Apple edge: uschi6-vip-..."` is reported as `hint: Apple edge`.

When a `map` has no entry for the captured code, the rule is skipped and the next rule is tried. A `map` rule for a network's own city codes can therefore sit before an `iata` rule for the codes that are airports.

### `asn`

Facts about a network, keyed by AS number:

- `{"36183": {"kind": "edge"}}` marks a CDN or edge network. It appears in `Hints.edge_asns`.
- `"kind": "anycast"` works the same way and appears in `Hints.anycast_asns`.
- `"own_datacenter": true` marks a network large enough to run its own datacenters (AWS, Google, Microsoft, Meta, GitHub, Cloudflare, Akamai, OVHcloud). It appears in `Hints.own_datacenter_asns` and combines with `kind`.
  - Hosts of such a network answer from inside those datacenters, so the last traceroute hop we can place is only the best hop before the host. `place_host` uses it, at low confidence, when GeoIP gives nothing finer than a country.
- Adding `city` and `cc` pins the ASN to one place. It appears in `Hints.asn_places`.

### `prefix`

Maps an address range to a place:

- `{"203.0.113.0/24": {"city": "Toronto", "cc": "CA"}}`, or `lat` and `lon` with an optional `label`.
- The library parses these into `Hints.prefixes`, a list of `(cidr, place, label)`.
- `describe_ip` uses the longest matching prefix as the address's place. The hop functions (`refine_hop_geo`, `placed_path`) do not match prefixes; for hops, matching is up to you.
- The packaged file leaves this section empty.

### `provider`, `mobile` and `ptr`

These feed `describe_ip`. The packaged file fills them in, and your files can add to all of them.

| Section and key | Content | Appears as |
| --- | --- | --- |
| `provider.asn` | Origin ASN to provider name. Sibling ASNs of one company share a name. | `Hints.provider_asns` |
| `provider.cloud` | Cloud-range key (`"aws"`) to provider name. | `Hints.provider_clouds` |
| `provider.hostname` | Regex rules on reverse DNS: `{"pattern", "provider"}`. | `Hints.provider_hosts` |
| `provider.name` | Regex rules on the registry AS name: `{"pattern", "provider"}`. | `Hints.provider_names` |
| `provider.kind` | Provider name to `hosting`, `transit` or `vpn`. | `Hints.provider_kinds` |
| `mobile.asn` | List of mobile carrier ASNs. | `Hints.mobile_asns` |
| `mobile.name` | Regexes on the AS name of mobile carriers. | `Hints.mobile_names` |
| `ptr` | Reverse-DNS regexes under `residential`, `mobile` and `octets`. | `Hints.ptr` |

## Precedence

`load` merges the packaged `pewpath/hints.json` with your files in the order given.

- Where two files place the same ASN, the later one wins.
- Hostname rules are tried in file order, packaged rules first, and the first match that gives a place is used. Your rule can't override a packaged one.
