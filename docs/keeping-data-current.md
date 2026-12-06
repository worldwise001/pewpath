# Keeping data current

pewpath does no I/O and keeps no state. It never fetches, stores or refreshes anything. You do that, then pass the result in. This page covers what to fetch, how often, and a pattern that stays gentle with free APIs. [pewpew-map](https://github.com/worldwise001/pewpew-map) is the worked example.

## What each function wants

| pewpath | Data it wants | Where to get it | How often it changes | If it is stale |
| --- | --- | --- | --- | --- |
| `load(extra_paths)`, `from_hostname`, `refine_hop_geo` | Hint files: the packaged `hints.json` plus your own JSON ([hints](hints.md)) | Ships with pewpath; yours are files you keep | Packaged rules change with pewpath releases; yours when you edit | Missing or old rules mean fewer names recognised. Nothing breaks. Upgrade pewpath for new rules. |
| `annotate_shared_ixs(hops, ix_names)` | `ix_names(asn)`: exchange names per ASN | PeeringDB `netixlan` (`asn`, `name`), [API docs](https://docs.peeringdb.com/api_specs/) | Weeks | Wrong or missing guesses. It is only a hint. |
| `datasets.from_peeringdb(fac_rows, netfac_rows, ix_rows=None, ixfac_rows=None)` | Facility rows (`fac`) and which networks are present in them (`netfac`); `ix` and `ixfac` for exchange names | PeeringDB `fac`, `netfac`, `ix`, `ixfac` | Weeks to months | A missing or closed site. A facility is where a network is present, not where an IP is. |
| `datasets.exchanges_from_peeringdb(ix_rows, ixlan_rows, ixpfx_rows, netixlan_rows)` | Exchanges, their peering LAN prefixes and member ports | PeeringDB `ix`, `ixlan`, `ixpfx`, `netixlan` | Weeks | A new or renumbered exchange is not recognised, so its ports look like plain addresses. |
| `datasets.from_cloud_ranges(provider, payload)` | A provider's published IP ranges | AWS, Google Cloud, Oracle JSON; DigitalOcean and Linode geofeeds (URLs in `pewpath/cloud.py`) | Daily to weekly | New ranges are missed, and moved ones point at the old region. |
| `datasets.from_tor_exit_list`, `from_onionoo`, `from_mullvad_relays`, `from_cidr_list(...)` | Tor exit and relay lists, VPN/proxy ranges, blocklists (bulk downloads only) | Tor Project bulk exit list, Onionoo, Mullvad's public relay list, VPN range and FireHOL netset files (check each list's licence) | Hours (Tor, Mullvad) to days | A recycled address is wrongly tagged. Replace the whole set on each refresh and drop a list that has not refreshed within a few times its TTL. |
| `datasets.networks_from_peeringdb(net_rows)` | `info_type` per ASN | PeeringDB `net` | Months | A slightly old self-declared type. |
| `describe_ip(ip, ..., data=Bundle(...))` | The datasets above, plus your own `asn`, `as_name`, reverse DNS and GeoIP per address | All of the above | As each dataset | Facts it cannot support are absent; stale ones lower accuracy but never raise confidence. |
| `refine_hop_geo`, `placed_path`, `corroborate_geo` (each hop's `geo`) | Your own GeoIP lookup per hop: `lat`, `lon`, `radius`, `cc`, optionally `asn` and `geo_votes` | MaxMind GeoLite2 or another database, [MaxMind docs](https://dev.maxmind.com/geoip/geolite2-free-geolocation-data) | Databases update about weekly | Resold IPv4 space makes old fixes wrong. pewpath treats GeoIP as a hint (`geo_conf`). |
| `drop_impossible_geo`, `placed_path` (each hop's `rtt`) | Round-trip time in ms from your traceroute | Measured per trace | Every trace | Nothing to refresh. Use a fresh trace. |

Hop `name` and `asn` come from your own reverse DNS and IP-to-ASN lookups. Those results are per address and cached by the usual DNS or whois rules.

## The pattern

- Keep a **fetched-at timestamp per source**. Store it next to the data.
- **Refresh when it is older than 7 days.** Check at startup and from a timer. A check that finds nothing due costs nothing.
- **Fast-changing lists need a shorter TTL and an expiry.** Tor and VPN addresses are recycled, so refresh them every few hours, replace the old set on success, and stop using a list that has failed to refresh for about three times its TTL.
- **Keep serving the stale copy if a refresh fails** (for slow data). Never drop data because the network was down. Show its age to the user.
- **Store the raw payload**, not only the built object. After a pewpath upgrade, rebuild the dataset from the stored rows without refetching.
- **Be gentle with free APIs.** Fetch bulk lists, never single addresses: a per-IP query (a DNS blocklist, a reputation API) tells a third party every address you look at. Space requests out (a couple of seconds), fetch one source at a time, send a `User-Agent` that names you, and ask for only the fields you need.
- **Back off on failure.** Double the wait after each error (minutes up to hours) and honour `Retry-After` on a 429. Never retry in a tight loop.
- Add a random delay at startup so many restarts do not hit the service together.

## A minimal refresher

Standard library plus pewpath. It stores raw PeeringDB rows in SQLite, refreshes when they are older than a week, keeps the old copy on failure, and rebuilds the dataset from what is stored. Run it at startup and again from whatever timer you have.

```python
import json
import sqlite3
import time
import urllib.request

import pewpath

WEEK = 7 * 86400
UA = "my-app (+https://example.org/contact)"
db = sqlite3.connect("sources.sqlite")
db.execute("CREATE TABLE IF NOT EXISTS source (key TEXT PRIMARY KEY, fetched REAL, value TEXT)")


def stored(key):
    """(raw payload, fetched-at) or (None, None). Old rows are kept: stale data beats none."""
    row = db.execute("SELECT value, fetched FROM source WHERE key = ?", (key,)).fetchone()
    return (json.loads(row[0]), row[1]) if row else (None, None)


def due(key, ttl=WEEK, now=None):
    _, fetched = stored(key)
    return fetched is None or (now or time.time()) - fetched > ttl


def get_json(url):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.load(r)


def fetch_facilities(asns=(16509, 13335)):
    base = "https://www.peeringdb.com/api/"
    netfac = get_json(base + "netfac?fields=local_asn,fac_id&local_asn__in=" + ",".join(map(str, asns)))["data"]
    time.sleep(2)  # space requests out
    ids = ",".join(str(i) for i in sorted({r["fac_id"] for r in netfac}))
    fac = get_json(base + f"fac?fields=id,name,city,country,latitude,longitude&id__in={ids}")["data"]
    return {"netfac": netfac, "fac": fac}


def refresh(key, fetch):
    """Store a new raw payload. On any failure keep the old one and report False."""
    try:
        raw = fetch()
    except Exception as e:
        print(f"{key}: refresh failed, keeping the old copy ({e})")
        return False
    db.execute("INSERT OR REPLACE INTO source VALUES (?, ?, ?)", (key, time.time(), json.dumps(raw)))
    db.commit()
    return True


def facilities():
    """Rebuild the dataset from the stored raw rows; works offline and after a pewpath upgrade."""
    raw, _ = stored("facilities")
    return pewpath.datasets.from_peeringdb(raw["fac"], raw["netfac"]) if raw else None


if due("facilities"):          # at startup, then e.g. once a day from a timer: cheap when nothing is due
    refresh("facilities", fetch_facilities)
fac = facilities()
if fac:
    print(len(fac), "facilities;", len(fac.near(50.11, 8.68, km=100, asn=16509)), "AWS sites near Frankfurt")
```

This sketch has no backoff state. In a long-running process, remember the failure count and the next try time per source (see below).

## How pewpew-map does it

- [`pewpew/refresh.py`](https://github.com/worldwise001/pewpew-map/blob/main/pewpew/refresh.py): one scheduler thread for all sources. A source is a name, a `fetch` that returns raw rows, a `build` that turns them into the object the app uses, and a TTL (7 days by default). It fetches one source per tick, backs off exponentially after errors, keeps serving the stale copy, and stores raw payloads with their fetched-at time in SQLite.
- [`pewpew/providers.py`](https://github.com/worldwise001/pewpew-map/blob/main/pewpew/providers.py): PeeringDB `netfac` and `fac` for large provider networks, built with `pewpath.datasets.from_peeringdb`.
- [`pewpew/infra.py`](https://github.com/worldwise001/pewpew-map/blob/main/pewpew/infra.py): submarine cables, exchanges and facilities for the map overlay.
- `GET /api/info` returns a `sources` list. Each entry has `name`, `fetched_at`, `age`, `stale`, `ok`, `error`, `fails` and `next_due`, so a user can see how old each dataset is and whether the last refresh worked.
