"""pewpath: infer where a traceroute path goes, from router names, hints and exchange data (stdlib only, no I/O)."""
from . import datasets as datasets
from .describe import describe_ip
from .geohint import city_lookup, from_hostname, places
from .hints import Hints, load
from .hops import annotate_shared_ixs, corroborate_geo, drop_impossible_geo, placed_path, refine_hop_geo, set_geo_conf
from .place import place, place_path
from .placement import ping_rules_out, place_host

__version__ = "0.3.0"
__all__ = [
    "Hints",
    "__version__",
    "annotate_shared_ixs",
    "city_lookup",
    "corroborate_geo",
    "describe_ip",
    "drop_impossible_geo",
    "from_hostname",
    "load",
    "ping_rules_out",
    "place",
    "place_host",
    "place_path",
    "placed_path",
    "places",
    "refine_hop_geo",
    "set_geo_conf",
]
