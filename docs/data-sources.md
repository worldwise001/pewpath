# Data sources

Reference for the data each pewpath function reads, how fast it changes and what a stale copy costs. pewpath does no I/O: you fetch and store the data, then pass it in. For a refresh pattern and a working script, see [Keeping data current](keeping-data-current.md).

The sections go from data you never fetch to data you fetch per trace.

## Hint files (nothing to fetch)

Used by `load`, `from_hostname` and `refine_hop_geo`.

- **Data:** the packaged `hints.json` plus your own JSON files ([Custom hints](hints.md)).
- **Changes:** packaged rules change with pewpath releases; yours when you edit them.
- **If stale:** pewpath recognises fewer names. Nothing breaks. Upgrade pewpath for new rules.

## Reference datasets (fetch and refresh)

| Builder in `pewpath.datasets` | Fetch | Changes |
| --- | --- | --- |
| `from_peeringdb` | PeeringDB `fac` and `netfac`; `ix` and `ixfac` for exchange names | Weeks to months |
| `exchanges_from_peeringdb` | PeeringDB `ix`, `ixlan`, `ixpfx`, `netixlan` | Weeks |
| `networks_from_peeringdb` | PeeringDB `net` (`info_type` per ASN) | Months |
| `from_cloud_ranges` | AWS, Google Cloud and Oracle JSON; DigitalOcean and Linode geofeeds | Daily to weekly |
| `from_tor_exit_list`, `from_onionoo` | Tor Project bulk exit list, Onionoo | Hours |
| `from_mullvad_relays` | Mullvad's public relay list | Hours |
| `from_cidr_list` | VPN range files, FireHOL netset files, other blocklists | Hours to days |

Notes on sources:

- PeeringDB: [API docs](https://docs.peeringdb.com/api_specs/).
- Cloud ranges: the URLs are at the top of `pewpath/cloud.py`.
- Lists: bulk downloads only. Check each list's licence.

`annotate_shared_ixs(hops, ix_names)` has no builder of its own. Its `ix_names(asn)` function needs exchange names per ASN, from PeeringDB `netixlan` (`asn`, `name`). That data changes over weeks.

What a stale copy costs:

| Dataset | If it is stale |
| --- | --- |
| Facilities | A missing or closed site. A facility is where a network is present, not where an IP is. |
| Exchanges | A new or renumbered exchange is not recognised, so its ports look like plain addresses. |
| Exchange names for `annotate_shared_ixs` | Wrong or missing guesses. It is only a hint. |
| Networks | A slightly old self-declared type. |
| Cloud ranges | pewpath misses new ranges, and moved ones point at the old region. |
| Tor, VPN, proxy and blocklists | A recycled address is wrongly tagged. Replace the whole set on each refresh and drop a list that has not refreshed within a few times its TTL. |

`describe_ip(ip, ..., data=Bundle(...))` uses all of the datasets above, plus your own `asn`, `as_name`, reverse DNS and GeoIP per address. Facts it cannot support are absent. Stale data lowers accuracy but never raises confidence.

## Per-trace inputs (your own lookups)

| Hop key | Used by | Source | Changes | If it is stale |
| --- | --- | --- | --- | --- |
| `geo` (`lat`, `lon`, `radius`, `cc`, optionally `asn` and `geo_votes`) | `refine_hop_geo`, `placed_path`, `corroborate_geo` | MaxMind GeoLite2 or another database ([MaxMind docs](https://dev.maxmind.com/geoip/geolite2-free-geolocation-data)) | Databases update about weekly | Resold IPv4 space makes old fixes wrong. pewpath treats GeoIP as a hint (`geo_conf`). |
| `rtt` (ms) | `drop_impossible_geo`, `placed_path` | Your traceroute | Every trace | Nothing to refresh. Use a fresh trace. |
| `name`, `asn` | all hop functions | Your reverse DNS and IP-to-ASN lookups | Per address | Cached by the usual DNS or whois rules. |
