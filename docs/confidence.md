# How pewpath judges a placement

Background: why pewpath treats GeoIP as a hint, what each confidence level means, and what round-trip times can prove. To use these in code, see the [usage guide](usage.md).

## Confidence levels (`geo_conf`)

For a router, GeoIP often returns the owner's registered address (a backbone router named `tor2` "in Florida"), or data that has gone stale. pewpath treats it as a weak hint and marks every placed hop with `geo_conf`:

| Level | When |
| --- | --- |
| `"high"` | Something other than plain GeoIP chose the place (a router name, an exchange, a cloud range or one of your hints), or the router's name puts it where GeoIP does. |
| `"medium"` | Plain GeoIP that something else supports (see below). |
| `"low"` | Plain GeoIP of a router address with nothing to confirm it. |

A caller that draws the path should show `"low"` hops less firmly than `"high"` ones, and say so.

## Getting from low to medium

There are two ways a plain GeoIP fix becomes `"medium"`:

- **Several databases agree.** Look the address up in more than one GeoIP database and put one `{lat, lon}` per database in `geo["geo_votes"]`. If they agree within 300 km, the hop is `"medium"`. Databases often copy the same registry data, so this is weaker than a name.
- **A hop of the same network is near.** `pewpath.corroborate_geo(hops)`, which `placed_path` calls, raises a `"low"` hop to `"medium"` when a `"medium"` or `"high"` hop of the same ASN is within 300 km.

Two things keep a hop at `"low"` even with votes:

- The databases are spread over more than 300 km.
- The hop's `asn` differs from `geo["asn"]` (the ASN the database implies). The block was probably resold.

## Rules pewpath follows

- A name that stands on its own (numbered site code, CLLI, city word) beats a GeoIP fix more than 150 km away, unless the fix comes from a cloud range or a hint.
- pewpath never infers one address's location from a neighbour or from its covering prefix. IPv4 space has been split up and resold, so a registered or GeoIP location often belongs to a previous owner, and neighbouring addresses can be different networks in different places.
- GeoIP databases drop a block they cannot place on Kansas City or the middle of the US. pewpath unplaces a big provider's router that sits there on GeoIP alone, because the provider's routers are not all in Kansas.
- `corroborate_geo` only raises confidence. It never moves or places a hop.
- Round-trip times can still unplace a hop at any confidence level (see below).
- pewpath cannot tell which hop is the traced destination. Decide in your code how to treat it.

## Limits of the round-trip check

`placed_path` and `drop_impossible_geo` drop placements that the speed of light rules out ([how to use them](usage.md#round-trip-time-checks)).

- With a single vantage point, round-trip times only bound distance. They reject placements and never create one.
- The traced destination's own reply is one of the hops, so its round-trip time already bounds how far it is from the first public hops.
- pewpath does not tighten the speed-of-light bound for hops it cannot rule out. On real traces, transatlantic and Sydney paths come within about 70% of that bound, so a stricter stretch factor would drop correct hops.
