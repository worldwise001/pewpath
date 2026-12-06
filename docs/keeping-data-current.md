# Keeping data current

A guide to refreshing the data you pass to pewpath, with a pattern that stays gentle with free APIs.

pewpath does no I/O and keeps no state. You fetch and store the data, then pass it in. [pewpew-map](https://github.com/worldwise001/pewpew-map) is the worked example.

What each function needs and how fast each source changes: [Data sources](data-sources.md).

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
