# pewpath

[![CI](https://github.com/worldwise001/pewpath/actions/workflows/ci.yml/badge.svg)](https://github.com/worldwise001/pewpath/actions/workflows/ci.yml)
[![Semgrep](https://github.com/worldwise001/pewpath/actions/workflows/semgrep.yml/badge.svg)](https://github.com/worldwise001/pewpath/actions/workflows/semgrep.yml)
[![PyPI](https://img.shields.io/pypi/v/pewpath)](https://pypi.org/project/pewpath/)
[![Python](https://img.shields.io/pypi/pyversions/pewpath)](https://pypi.org/project/pewpath/)
[![License: MIT](https://img.shields.io/github/license/worldwise001/pewpath)](https://github.com/worldwise001/pewpath/blob/main/LICENSE)

Infer where a traceroute path goes, from the router hostnames along it. Pure Python, standard library only, and it never touches the network.

Router names usually say where the router is (`ae1.fra1.example.net` is probably Frankfurt). pewpath reads those names, places hops that GeoIP only knows to the country, and turns the located hops into points you can draw on a map. GeoIP of a router is treated as a weak hint (it is often the owner's registered address): each placed hop carries `geo_conf`, `"low"` for plain GeoIP, `"medium"` when several GeoIP databases agree, `"high"` when a name, exchange or hint chose the place. Registered locations are expected to be stale for resold IPv4 space.

> [!WARNING]
> **Experimental, and written almost entirely by an AI (Claude) under human direction.** It has unit tests, but it hasn't had a careful human review. Its answers are inferences from hostnames and hints, not ground truth, so treat every placement as a guess. Read the code before relying on it for anything you care about.

## Install

```sh
uv add pewpath        # in a uv project
pip install pewpath   # or with pip
```

Requires Python 3.10 or later.

## Use it

Place one hostname:

```python
import pewpath

place, how = pewpath.from_hostname("core2.fmt2.he.net")
print(place)   # {'city': 'Fremont', 'cc': 'US', 'lat': 37.55, 'lon': -121.99}
```

Place a whole trace. You run the traceroute and the GeoIP lookup; pass the hops in as dicts:

```python
hops = [
    {"ttl": 1, "ip": "192.0.2.1", "name": "gw.example.net", "asn": 64500},
    {"ttl": 2, "ip": "198.51.100.1", "name": "ae1.fra1.example.net", "asn": 64501},
]

print(pewpath.placed_path(hops)["path"])   # [[8.68, 50.11]], one [lon, lat] per place
```

Hops with nothing to go on are left out.

Build a reference dataset from rows you fetched (no I/O inside pewpath):

```python
fac = pewpath.datasets.from_peeringdb(fac_rows, netfac_rows)   # PeeringDB `fac` and `netfac` rows
fac.by_asn(16509)                                              # where AWS is present
fac.near(50.11, 8.68, km=100)                                  # near Frankfurt, nearest first
```

Say what one address probably is (provider, cloud region, exchange, place, candidate datacenters), each fact with a confidence and its evidence:

```python
facts = pewpath.describe_ip("198.51.100.5", asn=16509, as_name="AMAZON-02", data=data)
facts["provider"]["value"]   # 'Amazon Web Services'
```

## Docs

- [Usage guide](https://github.com/worldwise001/pewpath/blob/main/docs/usage.md): hop format, results, guessing the exchange between two networks.
- [Custom hints](https://github.com/worldwise001/pewpath/blob/main/docs/hints.md): add your own hostname rules and network facts.
- [API reference](https://github.com/worldwise001/pewpath/blob/main/docs/api.md): every function, state and side effects, versioning.
- [Keeping data current](https://github.com/worldwise001/pewpath/blob/main/docs/keeping-data-current.md): what to fetch for each function, how often, and a refresher pattern.

## License

MIT.
