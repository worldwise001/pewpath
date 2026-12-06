# Describe an address

`describe_ip` says what one address probably is, from the evidence you pass.

It does no I/O. Every fact it returns has a confidence and the evidence behind it, and a fact with no evidence is left out; pewpath never fills one in.

## Start with what you already know

With only an ASN and its registry name, the packaged hints already name the provider:

```python
import pewpath

facts = pewpath.describe_ip("198.51.100.5", asn=16509, as_name="AMAZON-02")
print(sorted(facts))                    # ['anonymizer', 'network', 'network_type', 'provider']
print(facts["provider"]["value"])       # Amazon Web Services
print(facts["provider"]["confidence"])  # high
print(facts["provider"]["how"])         # ["AS16509 is Amazon Web Services's network", 'registry name AMAZON-02']
```

Every fact has the same shape:

- `value`: the answer.
- `confidence`: `"high"`, `"medium"` or `"low"`.
- `how`: a list of short evidence strings.

An address that does not parse returns `{}`.

## Add reference datasets

More facts need data that you fetch and pass in as a `datasets.Bundle`. The rows below are tiny stand-ins for PeeringDB rows and the AWS range file:

```python
import pewpath
from pewpath import datasets

fac_rows = [{"id": 1, "name": "Frankfurt DC", "city": "Frankfurt", "country": "DE", "latitude": 50.1, "longitude": 8.7}]
netfac_rows = [{"local_asn": 16509, "fac_id": 1}]
ip_ranges = {"prefixes": [{"ip_prefix": "198.51.100.0/24", "service": "EC2", "region": "eu-central-1"}]}

data = datasets.Bundle(
    facilities=datasets.from_peeringdb(fac_rows, netfac_rows),
    cloud=datasets.from_cloud_ranges("aws", ip_ranges),
)

facts = pewpath.describe_ip("198.51.100.5", asn=16509, as_name="AMAZON-02", data=data)
print(facts["cloud"]["value"]["region"])                               # eu-central-1
print(facts["place"]["value"]["city"], facts["place"]["confidence"])   # Frankfurt high
print([c["name"] for c in facts["datacenter"]["value"]])               # ['Frankfurt DC']
```

Each part of the bundle is optional:

| Bundle part | Built with | Used for |
| --- | --- | --- |
| `facilities` | `datasets.from_peeringdb` | `datacenter` |
| `exchanges` | `datasets.exchanges_from_peeringdb` | `exchange`, `place` |
| `cloud` | `datasets.from_cloud_ranges` (one, or a tuple of several) | `cloud`, `provider`, `place`, `network_type` |
| `lists` | `datasets.from_cidr_list` and the Tor and Mullvad builders | `anonymizer`, `reputation`, `network_type` |
| `networks` | `datasets.networks_from_peeringdb` | `network_type` |

Where to get each source and how often to refresh it: [Keeping data current](keeping-data-current.md). Builder signatures: [API reference](api.md#datasets).

## Other evidence you can pass

All arguments after `ip` are keyword-only and optional.

| Argument | What to pass |
| --- | --- |
| `asn`, `as_name` | Origin ASN and the registry's name for it (`"AMAZON-02"`). |
| `name` | Reverse DNS name. |
| `geo` | Your GeoIP fix: `lat`, `lon`, `radius`, `cc`, `city`, and optionally `geo_votes` and `asn`. Treated as a weak hint. |
| `rtt`, `origin` | Round-trip time in ms and the `(lat, lon)` it was measured from. Both are needed. They bound distance and never place an address. |
| `prev_asn` | The network before this one on a path. Lets two ASNs suggest a shared exchange. |
| `hints` | A `Hints` from `pewpath.load` ([Custom hints](hints.md)). Default: the packaged one. |
| `now` | Epoch seconds. With `fetched_at` on a list, puts "fetched 2h ago" in a fact's `how`. |

## The facts

| Fact | Evidence | Confidence |
| --- | --- | --- |
| `network` | The `asn` and `as_name` you pass. | high (your data) |
| `provider` | Published ranges, then the origin ASN, then `as_name`, then reverse DNS patterns. | high for ranges and ASN, medium for names; lower when sources disagree |
| `cloud` | Published ranges: provider, service, region. A CDN range has no place. | high |
| `exchange` | The address is in a peering LAN prefix (exact). With only `asn` and `prev_asn`: the exchanges both belong to. | high / low |
| `anonymizer` | Lists you pass in: Tor exit or relay, VPN or proxy list. A hosting provider alone gives `kind: hosting`. | high (Tor) / medium (VPN, proxy) / low (hosting) |
| `reputation` | The blocklists that list the address, most severe first. | medium |
| `network_type` | See [network type](#network-type). | varies |
| `place` | Router name, exchange, cloud region, your hints or GeoIP, with the [`geo_conf`](usage.md#how-far-to-trust-a-placement-geo_conf) rules. | as `geo_conf`; country-only GeoIP gives just `cc` |
| `datacenter` | PeeringDB facilities of the provider's ASNs, near the place and within the round-trip bound. | medium at best; low with more than three or a weak GeoIP hint |

Notes on reading them:

- `provider`: the origin ASN table is public data in `hints.json`. Sibling ASNs such as AWS 16509 and 14618 are one provider.
- `anonymizer`: the `hosting` case is worded "datacenter address". It says nothing about VPN use.
- `reputation`: it means "listed", not "malicious". Blocklists have false positives, shared addresses and stale entries.
- `datacenter`: presence in a facility does not prove an address is there, so this is a candidate list, nearest first. It is omitted when neither a place nor a round-trip bound narrows it.

### Shape of each `value`

| Fact | `value` |
| --- | --- |
| `network` | `{asn, name}`, each present only if you passed it |
| `provider` | the provider name, a string |
| `cloud` | `{provider, service, region, cdn, provider_name}`; empty keys are omitted |
| `exchange` | `{name, city, cc}` for an exact match; a list of exchange names for a guess |
| `anonymizer` | `{kind, name}`; `name` is omitted for Tor |
| `reputation` | a list of `{name, level, kind}` |
| `network_type` | `residential`, `mobile`, `datacenter` or `other`; the fact also has a `detail` key |
| `place` | `{city, cc, lat, lon, radius}`, or `{cc}` |
| `datacenter` | a list of up to 10 `{name, city, cc, lat, lon, url, km}` |

### Network type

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
| Reverse DNS embeds the address | `residential` | `residential or business access` | low |

What follows from that order:

- A Tor exit or VPN in an access ISP is `datacenter`, not a home connection.
- Mobile and residential need reverse-DNS or carrier evidence for medium.
- Mobile is capped at medium, because mobile addresses are shared and rotate.
- An access ISP's ASN alone stays low, because those networks carry both home and business lines.

## Limits to keep in mind

- GeoIP is a weak hint. It is often stale, and IPv4 space is resold.
- A round-trip time only bounds distance from where it was measured. It needs `origin` and never places an address by itself.
- Stale datasets lower accuracy but never raise confidence.
