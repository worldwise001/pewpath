# Custom hints

Put your own hostname rules and network facts in a JSON file:

```json
{
  "hostname": [
    {"pattern": "^site-(\\d+)\\.example\\.net$", "map": {"7": "Toronto"}}
  ]
}
```

Load it and pass the result as `hints=`:

```python
import pewpath

mine = pewpath.load(["my-hints.json"])   # packaged hints plus your file

pewpath.from_hostname("site-7.example.net", hints=mine)   # Toronto
pewpath.refine_hop_geo(hop, hints=mine)
pewpath.placed_path(hops, hints=mine)
```

`load` returns a new, read-only `Hints` object and changes nothing global. Calls without `hints=` keep using the packaged file.

A path that doesn't exist is skipped silently. A file or entry that can't be parsed is recorded in `mine.errors` instead of raising, so check it after loading.

## File format

All three sections are optional.

### `hostname`

A list of rules. Each has a `pattern` (a regular expression, matched case-insensitively) and one way to turn a match into a place:

- `"map": {...}` maps capture group 1 to a city name.
- `"iata": 1` treats that capture group as an airport code.
- `"city"` and `"cc"` give one fixed place for every match.

### `asn`

Facts about a network, keyed by AS number:

- `{"36183": {"kind": "edge"}}` marks a CDN or edge network. It appears in `Hints.edge_asns`. `"kind": "anycast"` works the same way and appears in `Hints.anycast_asns`.
- Adding `city` and `cc` pins the ASN to one place. It appears in `Hints.asn_places`.

### `prefix`

Maps an address range to a place:

- `{"203.0.113.0/24": {"city": "Toronto", "cc": "CA"}}`, or `lat` and `lon` with an optional `label`.
- The library only parses these into `Hints.prefixes`, a list of `(cidr, place, label)`. Matching addresses against them is up to you.
- The packaged file leaves this section empty.

## Precedence

`load` merges the packaged `pewpath/hints.json` with your files in the order given.

- Where two files place the same ASN, the later one wins.
- Hostname rules are tried in file order, packaged rules first, and the first match is used. Your rule can't override a packaged one.

The packaged file contains general, public facts only.
