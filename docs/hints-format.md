# Hints file format

Reference for the JSON hints files that `pewpath.load` reads, including the packaged `hints.json`. To write and load one, see [Custom hints](hints.md).

Every section is optional. Most files only need `hostname`.

## `hostname`

A list of rules. Each has a `pattern` (a regular expression, matched case-insensitively) and one way to turn a match into a place:

- `"map": {...}` maps capture group 1 to a city name.
- `"iata": 1` treats that capture group as an airport code.
- `"city"` and `"cc"` give one fixed place for every match.

An optional `"note"` names the rule. `from_hostname` reports a match as `hint: ` followed by the note up to its first colon, so start the note with a short name and put any example after the colon. A rule without a note is reported by its pattern, a note with no colon is reported whole, and the text is cut at 80 characters. A note of `"Apple edge: uschi6-vip-..."` is reported as `hint: Apple edge`.

When a `map` has no entry for the captured code, pewpath skips the rule and tries the next one. A `map` rule for a network's own city codes can therefore sit before an `iata` rule for the codes that are airports.

## `asn`

Facts about a network, keyed by AS number:

- `{"36183": {"kind": "edge"}}` marks a CDN or edge network. It appears in `Hints.edge_asns`.
- `"kind": "anycast"` works the same way and appears in `Hints.anycast_asns`.
- `{"city": "Nuremberg", "cc": "DE"}` (or `lat` and `lon`) pins a network to one place, used when GeoIP has no city for it. Add `"confidence": "low"` and a `"note"` when the pin is a best guess rather than the network's only site: the packaged file pins Hetzner (AS24940) to Nuremberg that way ("mostly datacenters in Germany"), and a GeoIP city for the address, such as Helsinki, still wins.
- `"own_datacenter": true` marks a network large enough to run its own datacenters. The packaged file marks AWS, Google, Microsoft, Meta, GitHub, Cloudflare, Akamai, OVHcloud, Apple, Netflix and Hurricane Electric. It appears in `Hints.own_datacenter_asns` and combines with `kind`.
  - A host of such a network answers from inside those datacenters, so the last traceroute hop pewpath can place is only the best hop before the host. `place` uses that hop, at low confidence, when GeoIP gives nothing finer than a country.
  - pewpath never leaves such a network's host or router on a [Kansas guess](api.md#paths).
- Adding `city` and `cc` pins the ASN to one place. It appears in `Hints.asn_places`.

## `prefix`

Maps an address range to a place:

- `{"203.0.113.0/24": {"city": "Toronto", "cc": "CA"}}`, or `lat` and `lon` with an optional `label`.
- The library parses these into `Hints.prefixes`, a list of `(cidr, place, label)`.
- `describe_ip` uses the longest matching prefix as the address's place. `place` and `place_path` do not match prefixes; put the result in the record's `loc_src` yourself.
- The packaged file leaves this section empty.

## `sites`

For a network that is in a few known cities but not which one an address is in. A list of rules:

- `"asn"`: a list of AS numbers (`64500` or `"AS64500"`).
- `"prefix"`: a list of address ranges.
- `"cities"`: the candidate places. Each is a city name from the built-in gazetteer, or `{"city", "cc", "lat", "lon"}` for one it does not know.
- `"note"`: `Label: details`. The label, the text before the first colon, is shown in `how`.

A rule needs `asn` or `prefix`, and `cities`. A bad entry is skipped and recorded in `Hints.errors`.

```json
{
  "sites": [
    {
      "note": "Example Telecom: sites in Ontario and Quebec, plus one remote office",
      "asn": [64500],
      "prefix": ["203.0.113.0/24"],
      "cities": ["Toronto", "Montreal", {"city": "Remote Office", "cc": "CA", "lat": 49.9, "lon": -97.1}]
    }
  ]
}
```

`place` and `place_path` use a rule only when nothing better placed the address: not when a name, an exchange, a hint, a cloud range or one trusted [weighted vote](api.md#geo_votes-entries) did, nor for a network that has a single site above. It does replace a plain GeoIP fix. Then:

1. A candidate that a round trip from `home` cannot reach (the usual speed-of-light check) is dropped.
2. Of the rest, the one nearest the previous placed hop wins. `place_path` supplies that hop. For one address, `place` uses the `route` evidence. With neither, the nearest to `home` wins.
3. With no `home` and no previous hop there is nothing to choose by, and no feasible candidate means no choice either. In both cases the rule changes nothing and the address is judged as if the rule were absent.

The result has `via` `"asn"`, confidence `"low"` and a `how` such as `Example Telecom: nearest of 3 sites to previous hop (Montreal)` (`to home` when `home` chose). `place` also reads the evidence key `ip` here, for `prefix` rules; `place_path` passes each hop's `ip`.

A rule appears in `Hints.sites`, a tuple. `Hints.sites_for(asn, ip)` returns the first rule that covers an ASN or an address, or `None`. When two files list rules, the first match in file order wins, packaged rules first.

## `provider`, `mobile` and `ptr`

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
- pewpath tries hostname rules in file order, packaged rules first, and uses the first match that gives a place. Your rule can't override a packaged one.
