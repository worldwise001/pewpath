# pewpath

[![CI](https://github.com/worldwise001/pewpath/actions/workflows/ci.yml/badge.svg)](https://github.com/worldwise001/pewpath/actions/workflows/ci.yml)
[![Semgrep](https://github.com/worldwise001/pewpath/actions/workflows/semgrep.yml/badge.svg)](https://github.com/worldwise001/pewpath/actions/workflows/semgrep.yml)
[![PyPI](https://img.shields.io/pypi/v/pewpath)](https://pypi.org/project/pewpath/)
[![License: MIT](https://img.shields.io/github/license/worldwise001/pewpath)](https://github.com/worldwise001/pewpath/blob/main/LICENSE)

Say where an IP address or a traceroute hop is, how sure that is, and what the address probably is. pewpath is pure Python, uses only the standard library and never touches the network.

Router names usually say where the router is: `ae1.fra1.example.net` is probably in Frankfurt. pewpath reads those names, places addresses and hops that GeoIP knows only to the country, and turns the placed hops of a trace into points you can draw on a map. It treats GeoIP of a router as a weak hint, so every placed hop carries a confidence level (`geo_conf`).

> [!WARNING]
> **Experimental, and written almost entirely by an AI (Claude) under human direction.** It has unit tests, but no human has reviewed it carefully. Its answers are inferences from hostnames and hints, not ground truth, so treat every placement as a guess. Read the code before you rely on it for anything you care about.

## Install

```sh
uv add pewpath        # in a uv project
pip install pewpath   # or with pip
```

Requires Python 3.10 or later.

## Quickstart

Place one hostname:

```python
import pewpath

place, how = pewpath.from_hostname("core2.fmt2.he.net")
print(place)   # {'city': 'Fremont', 'cc': 'US', 'lat': 37.55, 'lon': -121.99}
```

Place one address. Pass whatever you know about it; `place` returns one fact with a confidence and the evidence:

```python
import pewpath

fact = pewpath.place({"asn": 64501, "name": "ae1.fra1.example.net"})
print(fact["value"]["city"], fact["confidence"])   # Frankfurt high
```

Place a whole trace. You run the traceroute and the GeoIP lookup, then pass the hops in as dicts:

```python
import pewpath

hops = [
    {"ttl": 1, "ip": "192.0.2.1", "name": "gw.example.net", "asn": 64500},
    {"ttl": 2, "ip": "198.51.100.1", "name": "ae1.fra1.example.net", "asn": 64501},
]

result = pewpath.place_path(hops)
print(result["path"]["path"])   # [[8.68, 50.11]], one [lon, lat] per place
```

Hops with nothing to go on are left out.

Describe one address. Each fact comes with a confidence and its evidence:

```python
import pewpath

facts = pewpath.describe_ip("198.51.100.5", asn=16509, as_name="AMAZON-02")
print(facts["provider"]["value"], facts["provider"]["confidence"])   # Amazon Web Services high
```

`describe_ip` says more (cloud region, exchange, place) when you pass it reference data that you fetched, such as PeeringDB rows or a cloud provider's published ranges. pewpath builds those datasets but does not download them.

## Docs

Guides, to get something done:

- [Usage guide](https://github.com/worldwise001/pewpath/blob/main/docs/usage.md): place a hostname, a trace or one host, and read the result.
- [Describe an address](https://github.com/worldwise001/pewpath/blob/main/docs/describe-ip.md): say what one address probably is, with `describe_ip`.
- [Custom hints](https://github.com/worldwise001/pewpath/blob/main/docs/hints.md): add your own hostname rules and network facts.
- [Keeping data current](https://github.com/worldwise001/pewpath/blob/main/docs/keeping-data-current.md): a refresh pattern and a working script.

Reference, to look something up:

- [API reference](https://github.com/worldwise001/pewpath/blob/main/docs/api.md): every function, state and side effects, versioning.
- [Facts from `describe_ip`](https://github.com/worldwise001/pewpath/blob/main/docs/facts.md): evidence, confidence and shape of each fact.
- [Hints file format](https://github.com/worldwise001/pewpath/blob/main/docs/hints-format.md): every section of a hints file, and precedence.
- [Data sources](https://github.com/worldwise001/pewpath/blob/main/docs/data-sources.md): what each function reads and how fast it changes.

Background, to understand why:

- [How pewpath judges a placement](https://github.com/worldwise001/pewpath/blob/main/docs/confidence.md): why GeoIP is a hint, confidence levels, what round-trip times can prove.

## License

[MIT](https://github.com/worldwise001/pewpath/blob/main/LICENSE).

If this is useful, you can support the work on [Ko-fi](https://ko-fi.com/worldwise001).
