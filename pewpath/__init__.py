"""pewpath: where an address or a traceroute hop is, how sure, and what it is (stdlib only, no I/O).

Placement is `place` (one address) and `place_path` (a traceroute). The modules behind them, `placement` and
`hops`, are internal: their functions are not part of the public API and may change in any release."""
from . import datasets as datasets
from .describe import describe_ip
from .geohint import city_lookup, from_hostname, places
from .hints import Hints, load
from .hops import annotate_shared_ixs
from .place import place, place_path

__version__ = "0.4.0"
__all__ = [
    "Hints",
    "__version__",
    "annotate_shared_ixs",
    "city_lookup",
    "describe_ip",
    "from_hostname",
    "load",
    "place",
    "place_path",
    "places",
]
