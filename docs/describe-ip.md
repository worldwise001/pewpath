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

## Read the facts

`describe_ip` can return nine facts: `network`, `provider`, `cloud`, `exchange`, `anonymizer`, `reputation`, `network_type`, `place` and `datacenter`. Start with `network_type`, the headline: `residential`, `mobile`, `datacenter` or `other`.

What evidence each fact needs, its confidence and the shape of its `value`: [Facts from `describe_ip`](facts.md).

## Limits to keep in mind

- GeoIP is a weak hint. It is often stale, and IPv4 space is resold.
- A round-trip time only bounds distance from where it was measured. It needs `origin` and never places an address by itself.
- Stale datasets lower accuracy but never raise confidence.
