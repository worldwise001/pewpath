# Facts from `describe_ip`

Reference for what `describe_ip` returns. Each fact is `{value, confidence, how}` and is absent without evidence. For a walk-through with examples, see [Describe an address](describe-ip.md).

## Evidence and confidence

| Fact | Evidence | Confidence |
| --- | --- | --- |
| `network` | The `asn` and `as_name` you pass. | high (your data) |
| `provider` | Published ranges, then the origin ASN, then `as_name`, then reverse DNS patterns. | high for ranges and ASN, medium for names; lower when sources disagree |
| `cloud` | Published ranges: provider, service, region. A CDN range has no place. | high |
| `exchange` | The address is in a peering LAN prefix (exact). With only `asn` and `prev_asn`: the exchanges both belong to. | high / low |
| `anonymizer` | Lists you pass in: Tor exit or relay, VPN or proxy list. A hosting provider alone gives `kind: hosting`. | high (Tor) / medium (VPN, proxy) / low (hosting) |
| `reputation` | The blocklists that list the address, most severe first. | medium |
| `network_type` | See [network type](#network-type). | varies |
| `place` | Router name, exchange, cloud region, your hints or GeoIP, with the [`geo_conf`](confidence.md#confidence-levels-geo_conf) rules. | as `geo_conf`; country-only GeoIP gives just `cc` |

Notes on reading them:

- `provider` uses the origin ASN table in `hints.json`, which is public data. Sibling ASNs such as AWS 16509 and 14618 are one provider.
- `anonymizer` with `kind: hosting` reads "datacenter address". It says nothing about VPN use.
- `reputation` means "listed", not "malicious". Blocklists have false positives, shared addresses and stale entries.
- `datacenter`: presence in a facility does not prove an address is there, so this is a candidate list, nearest first, omitted when neither a place nor a round-trip bound narrows it. Networks marked `own_datacenter` get none.

## Shape of each `value`

| Fact | `value` |
| --- | --- |
| `network` | `{asn, name}`, each present only if you passed it |
| `provider` | the provider name, a string |
| `cloud` | `{provider, service, region, cdn, provider_name}`; empty keys are omitted |
| `exchange` | `{name, city, cc, member_asn}` for an exact match: the address is a member network's router port on that exchange's peering LAN, and `member_asn` is the network PeeringDB lists for the address (`None` when it lists none). A list of exchange names for a guess |
| `anonymizer` | `{kind, name}`; `name` is omitted for Tor |
| `reputation` | a list of `{name, level, kind}` |
| `network_type` | `residential`, `mobile`, `datacenter` or `other`; the fact also has a `detail` key |
| `datacenter` | a list of up to 10 `{name, city, cc, lat, lon, url, km}` |
| `place` | `{city, cc, lat, lon, radius}`, or `{cc}` |

## Network type

`network_type` is the headline fact. The first rule that matches wins; with no match the fact is absent.

| Evidence | `value` | `detail` | Confidence |
| --- | --- | --- | --- |
| On a Tor, VPN or proxy list | `datacenter` | `anonymizer` | high (Tor), medium (others) |
| In a published cloud or CDN range | `datacenter` | `cloud` or `cdn` | high |
| Provider is flagged as hosting in the provider table | `datacenter` | `hosting` | medium |
| Mobile carrier ASN or AS name, or mobile-style reverse DNS | `mobile` | `mobile carrier` | medium |
| PeeringDB `info_type` is Content | `datacenter` | `content network` | low |
| Consumer-style reverse DNS (dynamic, dhcp, dsl, cable) | `residential` | `access` | medium |
| PeeringDB `info_type` is Cable/DSL/ISP | `residential` | `residential or business access` | low |
| Another PeeringDB `info_type` (Enterprise, Educational/Research, NSP, ...) | `other` | `business`, `education`, `backbone`, ... | low |
| Provider is flagged as transit | `other` | `backbone` | low |
| Reverse DNS embeds the address, and the network is not a known provider, CDN, edge, anycast or own-datacenter network | `residential` | `residential or business access` | low |

What follows from that order:

- A Tor exit or VPN in an access ISP is `datacenter`, not a home connection.
- Mobile and residential need reverse-DNS or carrier evidence for medium.
- Mobile never rises above medium, because mobile addresses are shared and rotate.
- An access ISP's ASN alone stays low, because those networks carry both home and business lines.
