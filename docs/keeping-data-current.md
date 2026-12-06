# Keeping data current

What to fetch for each pewpath function, how often to refresh it, and a refresh pattern that stays gentle with free APIs.

pewpath does no I/O and keeps no state. You fetch and store the data, then pass it in. [pewpew-map](https://github.com/worldwise001/pewpew-map) is the worked example.

## What each function wants

The tables go from data you never fetch to data you fetch per trace.

### Hint files (nothing to fetch)

Used by `load`, `from_hostname` and `refine_hop_geo`.

- **Data:** the packaged `hints.json` plus your own JSON files ([Custom hints](hints.md)).
- **Changes:** packaged rules change with pewpath releases; yours when you edit them.
- **If stale:** fewer names are recognised. Nothing breaks. Upgrade pewpath for new rules.

### Reference datasets (fetch and refresh)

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
- Cloud range URLs are listed at the top of `pewpath/cloud.py`.
- Lists: bulk downloads only. Check each list's licence.

`annotate_shared_ixs(hops, ix_names)` has no builder of its own. Its `ix_names(asn)` function needs exchange names per ASN, from PeeringDB `netixlan` (`asn`, `name`). That data changes over weeks.

What a stale copy costs:

| Dataset | If it is stale |
| --- | --- |
| Facilities | A missing or closed site. A facility is where a network is present, not where an IP is. |
| Exchanges | A new or renumbered exchange is not recognised, so its ports look like plain addresses. |
| Exchange names for `annotate_shared_ixs` | Wrong or missing guesses. It is only a hint. |
| Networks | A slightly old self-declared type. |
| Cloud ranges | New ranges are missed, and moved ones point at the old region. |
| Tor, VPN, proxy and blocklists | A recycled address is wrongly tagged. Replace the whole set on each refresh and drop a list that has not refreshed within a few times its TTL. |

`describe_ip(ip, ..., data=Bundle(...))` uses all of the datasets above, plus your own `asn`, `as_name`, reverse DNS and GeoIP per address. Facts it cannot support are absent. Stale data lowers accuracy but never raises confidence.

### Per-trace inputs (your own lookups)

| Hop key | Used by | Source | Changes | If it is stale |
| --- | --- | --- | --- | --- |
| `geo` (`lat`, `lon`, `radius`, `cc`, optionally `asn` and `geo_votes`) | `refine_hop_geo`, `placed_path`, `corroborate_geo` | MaxMind GeoLite2 or another database ([MaxMind docs](https://dev.maxmind.com/geoip/geolite2-free-geolocation-data)) | Databases update about weekly | Resold IPv4 space makes old fixes wrong. pewpath treats GeoIP as a hint (`geo_conf`). |
| `rtt` (ms) | `drop_impossible_geo`, `placed_path` | Your traceroute | Every trace | Nothing to refresh. Use a fresh trace. |
| `name`, `asn` | all hop functions | Your reverse DNS and IP-to-ASN lookups | Per address | Cached by the usual DNS or whois rules. |

## The refresh pattern

### When to refresh

- Keep a **fetched-at timestamp per source**. Store it next to the data.
- **Refresh when it is older than 7 days.** Check at startup and from a timer. A check that finds nothing due costs nothing.
- **Fast-changing lists need a shorter TTL and an expiry.** Tor and VPN addresses are recycled, so refresh them every few hours and replace the old set on success. Stop using a list that has failed to refresh for about three times its TTL.

### What to store

- **Store the raw payload**, not only the built object. After a pewpath upgrade, rebuild the dataset from the stored rows without refetching.
- **Keep serving the stale copy if a refresh fails** (for slow data). Never drop data because the network was down. Show its age to the user.

### How to fetch

- **Fetch bulk lists, never single addresses.** A per-IP query (a DNS blocklist, a reputation API) tells a third party every address you look at.
- **Be gentle with free APIs.**
  - Space requests out (a couple of seconds).
  - Fetch one source at a time.
  - Send a `User-Agent` that names you.
  - Ask for only the fields you need.
- **Back off on failure.** Double the wait after each error (minutes up to hours) and honour `Retry-After` on a 429. Never retry in a tight loop.
- **Add a random delay at startup** so many restarts do not hit the service together.

## A minimal refresher

This script uses the standard library plus pewpath. Run it at startup and again from whatever timer you have. It:

- stores raw PeeringDB rows in SQLite
- refreshes when they are older than a week
- keeps the old copy on failure
- rebuilds the dataset from what is stored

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
    ids = sorted({r["fac_id"] for r in netfac})
    fac = []
    for i in range(0, len(ids), 100):   # a longer id list makes the URL too long (HTTP 414)
        part = ",".join(map(str, ids[i:i + 100]))
        fac += get_json(base + f"fac?fields=id,name,city,country,latitude,longitude&id__in={part}")["data"]
        time.sleep(2)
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

This sketch has no backoff state. In a long-running process, remember the failure count and the next try time per source, as pewpew-map does (next section).

## How pewpew-map does it

[`pewpew/refresh.py`](https://github.com/worldwise001/pewpew-map/blob/main/pewpew/refresh.py) runs one scheduler thread for all sources.

- A source is a name, a `fetch` that returns raw rows, a `build` that turns them into the object the app uses, and a TTL (7 days by default).
- It fetches one source per tick.
- It backs off exponentially after errors and keeps serving the stale copy.
- It stores raw payloads with their fetched-at time in SQLite.

The sources themselves:

- [`pewpew/providers.py`](https://github.com/worldwise001/pewpew-map/blob/main/pewpew/providers.py): PeeringDB `netfac` and `fac` for large provider networks, built with `pewpath.datasets.from_peeringdb`.
- [`pewpew/infra.py`](https://github.com/worldwise001/pewpew-map/blob/main/pewpew/infra.py): submarine cables, exchanges and facilities for the map overlay.

`GET /api/info` returns a `sources` list, so a user can see how old each dataset is and whether the last refresh worked. Each entry has:

- `name`
- `fetched_at`
- `age`
- `stale`
- `ok`
- `error`
- `fails`
- `next_due`
