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
- `"hq": {"city": "Redmond", "cc": "US"}` (or `lat` and `lon`, and an optional `"radius_km"`, default 50) names where the network is registered. GeoIP databases often answer that city for any address of a big provider, so a plain GeoIP fix within the radius is not used: the hop gets `geo_src` `"hq"` with the fix in `geo_rejected`, and goes to `route` or stays unplaced. A router name that agrees, an exchange, a cloud range, a hint, or a reply under 15 ms measured within 300 km of the headquarters keeps it. The packaged file lists Microsoft, Google, Meta, Apple, Amazon, Cloudflare, GitHub, Akamai, Netflix, Hurricane Electric and OVHcloud.
- `hq` may also be a list of places, and a `sites` rule may carry one: Bell's rule lists Ottawa and Montreal, so a GeoIP fix at either is dropped for any address the rule covers, announced or not, and the rule's own cities decide.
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
- `"cities"`: the candidate places. Each is a city name from the built-in gazetteer, or `{"city", "cc", "lat", "lon"}` for one it does not know. A city stands for its metro area: add `"metro_km"` (default 40) to set how far from its centre the metro reaches.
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

A `sites` rule says that GeoIP is no guide for this network, such as a registry address or a head office. `place` and `place_path` apply it to every address it covers, and it outranks every GeoIP fix, even a trusted [weighted vote](api.md#geo_votes-entries). A name, an exchange, a hint or cloud range that placed the record, and the one site of a single-site network above (when GeoIP knows only the country) beat it. Then:

1. A candidate that a round trip from `home` cannot reach is dropped. The bound is strict: no slack and no fix radius, because a candidate is a known city.
2. A GeoIP fix (radius under 500 km) inside a candidate's metro agrees with that site, when the stretch rule in step 3 leaves that candidate open: the hop is put at the site, labelled with the metro's city, confidence `"medium"`.
3. With `home` and a reply time (for `place_path`, the least of the hop's own and every later hop's, because a slow reply is no distance): up to 12 ms from `home` a hop is in the home metro when that is a candidate and a firm previous hop (a name or an exchange, not another site-rule guess) has not left it. Slower, or once it has, only a farther site whose reply time is at least 1.5 times its straight-line fibre floor is allowed (Toronto to Montreal is 5 ms of floor, so 7.6 ms and up), and a hop is not put about 100 km or more nearer `home` than the previous placed hop, so the path steps outward without zigzagging.
4. A step through a middle metro to a farther site that a name or an exchange places is kept only when it is clear: two or more middle hops, each with a reply time over 15 ms, and the far site's own floor met. Otherwise the middle hops go straight to the far site when their reply time allows it, else stay where the stretch already was.
5. Of the rest, the one nearest the previous placed hop wins. `place_path` supplies that hop. For one address, `place` uses the `route` evidence. With neither, the nearest to `home` wins.
6. When no candidate is within ping range, or there is nothing to choose by (no previous hop and no `home`), pewpath does not fall back to the record's own address. With a previous hop the address is placed there, `via` `"traceroute"`, confidence `"low"`. With none it is unplaced.

A chosen site has `via` `"asn"`, confidence `"low"` (`"medium"` when a GeoIP fix lies inside the chosen candidate's metro area) and a `how` such as `Example Telecom: nearest of 3 sites to previous hop (Montreal)` (`to home` when `home` chose). When no site is chosen, `how` starts with `Example Telecom: no known site within ping range` (then `placed at best prior hop`) or `Example Telecom: no path to choose a site by` (then `country only: not drawn`). `place` reads the evidence key `ip` for `prefix` rules; `place_path` passes each hop's `ip`.

An address with no ASN (an unannounced block, such as some of Bell's ARIN blocks) gets the lowest trust: its GeoIP is where the block is registered, not where the router is, so its own fix never overrides or sharpens the choice. It follows the stretch (the metro the path is already in, else the home metro) and never moves the path farther out itself. The place has `confidence` `"low"`, `probable` true and `radius_km` set to the metro scale, and `how` reads `...: probable Toronto metro area (unannounced address), not a precise location`. Announced addresses (an ASN) keep the rules above.

A rule appears in `Hints.sites`, a tuple. `Hints.sites_for(asn, ip)` returns the first rule that covers an ASN or an address, or `None`. When two files list rules, the first match in file order wins, packaged rules first. The packaged file has one rule, for Bell Canada (AS577 and AS6539 and Bell's ARIN blocks), with only the interconnect cities that PeeringDB lists for those networks: Toronto (added because Bell router names carry Toronto site codes, though PeeringDB lists no Toronto facility), Montreal, Ashburn, Chicago, New York and Seattle.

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
