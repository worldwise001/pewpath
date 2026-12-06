# Custom hints

A guide to adding your own hostname rules and network facts on top of the ones pewpath ships.

## Write a hints file

Hints live in a JSON file. This one maps `site-7.example.net` to Toronto:

```json
{
  "hostname": [
    {"pattern": "^site-(\\d+)\\.example\\.net$", "map": {"7": "Toronto"}}
  ]
}
```

## Load it and pass it as `hints=`

Save the JSON above as `my-hints.json`, then:

```python
import pewpath

mine = pewpath.load(["my-hints.json"])   # packaged hints plus your file
print(mine.errors)                       # ()

place, how = pewpath.from_hostname("site-7.example.net", hints=mine)
print(place["city"])                     # Toronto
```

The same `hints=mine` argument works on:

- `pewpath.refine_hop_geo(hop, hints=mine)`
- `pewpath.place_host(geo, asn, hints=mine)`
- `pewpath.placed_path(hops, hints=mine)`
- `pewpath.set_geo_conf(hop, hints=mine)`
- `pewpath.describe_ip(ip, hints=mine)`

`load` returns a new, read-only `Hints` object and changes nothing global. Calls without `hints=` keep using the packaged file.

## Check for errors

Nothing raises on a bad file, so look at `mine.errors` after loading:

- A file or entry that can't be parsed is recorded in `mine.errors`.
- A path that doesn't exist is skipped silently and is not recorded.

## Next

Every section a hints file can have, and which file wins when two disagree: [Hints file format](hints-format.md).
