"""Published cloud and CDN IP ranges -> provider, service, region and the metro the region is in. Pure: no I/O.

You fetch the provider's list; `parse_*` read it and `CloudRanges` answers longest-prefix lookups. The lists:

  aws           https://ip-ranges.amazonaws.com/ip-ranges.json     (region; CLOUDFRONT is a CDN edge, not a place)
  gcp           https://www.gstatic.com/ipranges/cloud.json        (scope = region)
  oracle        https://docs.oracle.com/en-us/iaas/tools/public_ip_ranges.json
  digitalocean  https://digitalocean.com/geo/google.csv            (RFC 8805 geofeed: city per prefix)
  linode        https://geoip.linode.com/                          (RFC 8805 geofeed)

A region is authoritative for where a VM is; only CDN ranges are "the PoP nearest you". Build with
`pewpath.datasets.from_cloud_ranges(provider, payload)`.
"""
import csv
import io
import ipaddress
from types import MappingProxyType

from . import geohint

# region -> (city, cc, lat, lon): the metro the region's data centres are in
AWS_REGIONS = {
    "us-east-1": ("Ashburn", "US", 39.04, -77.49), "us-east-2": ("Columbus", "US", 39.96, -83.00),
    "us-west-1": ("San Jose", "US", 37.34, -121.89), "us-west-2": ("Boardman", "US", 45.84, -119.70),
    "us-gov-east-1": ("Columbus", "US", 39.96, -83.00), "us-gov-west-1": ("Oregon", "US", 45.60, -121.20),
    "ca-central-1": ("Montreal", "CA", 45.50, -73.57), "ca-west-1": ("Calgary", "CA", 51.05, -114.07),
    "mx-central-1": ("Queretaro", "MX", 20.59, -100.39), "sa-east-1": ("Sao Paulo", "BR", -23.55, -46.63),
    "eu-west-1": ("Dublin", "IE", 53.35, -6.26), "eu-west-2": ("London", "GB", 51.51, -0.13),
    "eu-west-3": ("Paris", "FR", 48.86, 2.35), "eu-central-1": ("Frankfurt", "DE", 50.11, 8.68),
    "eu-central-2": ("Zurich", "CH", 47.37, 8.54), "eu-north-1": ("Stockholm", "SE", 59.33, 18.07),
    "eu-south-1": ("Milan", "IT", 45.46, 9.19), "eu-south-2": ("Zaragoza", "ES", 41.65, -0.88),
    "il-central-1": ("Tel Aviv", "IL", 32.09, 34.78), "me-south-1": ("Bahrain", "BH", 26.07, 50.56),
    "me-central-1": ("Dubai", "AE", 25.20, 55.27), "af-south-1": ("Cape Town", "ZA", -33.92, 18.42),
    "ap-east-1": ("Hong Kong", "HK", 22.32, 114.17), "ap-south-1": ("Mumbai", "IN", 19.08, 72.88),
    "ap-south-2": ("Hyderabad", "IN", 17.39, 78.49), "ap-northeast-1": ("Tokyo", "JP", 35.68, 139.69),
    "ap-northeast-2": ("Seoul", "KR", 37.57, 126.98), "ap-northeast-3": ("Osaka", "JP", 34.69, 135.50),
    "ap-southeast-1": ("Singapore", "SG", 1.35, 103.82), "ap-southeast-2": ("Sydney", "AU", -33.87, 151.21),
    "ap-southeast-3": ("Jakarta", "ID", -6.21, 106.85), "ap-southeast-4": ("Melbourne", "AU", -37.81, 144.96),
    "ap-southeast-5": ("Kuala Lumpur", "MY", 3.14, 101.69), "ap-southeast-7": ("Bangkok", "TH", 13.76, 100.50),
    "cn-north-1": ("Beijing", "CN", 39.90, 116.41), "cn-northwest-1": ("Ningxia", "CN", 38.47, 106.26),
}
GCP_REGIONS = {
    "us-central1": ("Council Bluffs", "US", 41.26, -95.86), "us-east1": ("Moncks Corner", "US", 33.20, -80.01),
    "us-east4": ("Ashburn", "US", 39.04, -77.49), "us-east5": ("Columbus", "US", 39.96, -83.00),
    "us-south1": ("Dallas", "US", 32.78, -96.80), "us-west1": ("The Dalles", "US", 45.59, -121.18),
    "us-west2": ("Los Angeles", "US", 34.05, -118.24), "us-west3": ("Salt Lake City", "US", 40.76, -111.89),
    "us-west4": ("Las Vegas", "US", 36.17, -115.14), "northamerica-northeast1": ("Montreal", "CA", 45.50, -73.57),
    "northamerica-northeast2": ("Toronto", "CA", 43.65, -79.38), "northamerica-south1": ("Queretaro", "MX", 20.59, -100.39),
    "southamerica-east1": ("Sao Paulo", "BR", -23.55, -46.63), "southamerica-west1": ("Santiago", "CL", -33.45, -70.67),
    "europe-west1": ("St. Ghislain", "BE", 50.45, 3.82), "europe-west2": ("London", "GB", 51.51, -0.13),
    "europe-west3": ("Frankfurt", "DE", 50.11, 8.68), "europe-west4": ("Eemshaven", "NL", 53.44, 6.83),
    "europe-west6": ("Zurich", "CH", 47.37, 8.54), "europe-west8": ("Milan", "IT", 45.46, 9.19),
    "europe-west9": ("Paris", "FR", 48.86, 2.35), "europe-west10": ("Berlin", "DE", 52.52, 13.40),
    "europe-west12": ("Turin", "IT", 45.07, 7.69), "europe-north1": ("Hamina", "FI", 60.57, 27.20),
    "europe-north2": ("Stockholm", "SE", 59.33, 18.07), "europe-central2": ("Warsaw", "PL", 52.23, 21.01),
    "europe-southwest1": ("Madrid", "ES", 40.42, -3.70), "me-west1": ("Tel Aviv", "IL", 32.09, 34.78),
    "me-central1": ("Doha", "QA", 25.29, 51.53), "me-central2": ("Dammam", "SA", 26.42, 50.09),
    "africa-south1": ("Johannesburg", "ZA", -26.20, 28.05), "asia-east1": ("Changhua", "TW", 24.05, 120.52),
    "asia-east2": ("Hong Kong", "HK", 22.32, 114.17), "asia-northeast1": ("Tokyo", "JP", 35.68, 139.69),
    "asia-northeast2": ("Osaka", "JP", 34.69, 135.50), "asia-northeast3": ("Seoul", "KR", 37.57, 126.98),
    "asia-south1": ("Mumbai", "IN", 19.08, 72.88), "asia-south2": ("Delhi", "IN", 28.61, 77.21),
    "asia-southeast1": ("Singapore", "SG", 1.35, 103.82), "asia-southeast2": ("Jakarta", "ID", -6.21, 106.85),
    "australia-southeast1": ("Sydney", "AU", -33.87, 151.21), "australia-southeast2": ("Melbourne", "AU", -37.81, 144.96),
}


# data-centre towns that aren't in geohint's gazetteer (geofeed cities, Oracle region names)
EXTRA_CITIES = {
    "clifton": ("Clifton", "US", 40.86, -74.16), "northbergen": ("North Bergen", "US", 40.80, -74.01),
    "santaclara": ("Santa Clara", "US", 37.35, -121.96), "bangalore": ("Bangalore", "IN", 12.97, 77.59),
    "sandston": ("Sandston", "US", 37.52, -77.32), "douglasville": ("Douglasville", "US", 33.75, -84.75),
    "memphis": ("Memphis", "US", 35.15, -90.05), "cedarknolls": ("Cedar Knolls", "US", 40.82, -74.45),
    "fremont": ("Fremont", "US", 37.55, -121.99), "reno": ("Reno", "US", 39.53, -119.81),
    "richardson": ("Richardson", "US", 32.95, -96.73), "tukwila": ("Tukwila", "US", 47.47, -122.26),
    "casablanca": ("Casablanca", "MA", 33.57, -7.59), "batam": ("Batam", "ID", 1.13, 104.05),
    "chuncheon": ("Chuncheon", "KR", 37.88, 127.73), "hyderabad": ("Hyderabad", "IN", 17.39, 78.49),
    "kulai": ("Kulai", "MY", 1.66, 103.60), "jovanovac": ("Jovanovac", "RS", 44.02, 20.92),
    "jerusalem": ("Jerusalem", "IL", 31.77, 35.21), "abudhabi": ("Abu Dhabi", "AE", 24.45, 54.38),
    "jeddah": ("Jeddah", "SA", 21.49, 39.19), "riyadh": ("Riyadh", "SA", 24.71, 46.68),
    "monterrey": ("Monterrey", "MX", 25.69, -100.32), "valparaiso": ("Valparaiso", "CL", -33.05, -71.62),
    "vinhedo": ("Vinhedo", "BR", -23.03, -46.98), "cardiff": ("Cardiff", "GB", 51.48, -3.18),
    "abilene": ("Abilene", "US", 32.45, -99.73), "boardman": ("Boardman", "US", 45.84, -119.70),
    "desmoines": ("Des Moines", "US", 41.59, -93.62), "lenexa": ("Lenexa", "US", 38.95, -94.73),
    "quincy": ("Quincy", "US", 47.23, -119.85), "sanantonio": ("San Antonio", "US", 29.42, -98.49),
    "shawnee": ("Shawnee", "US", 39.04, -94.72), "taipei": ("Taipei", "TW", 25.03, 121.57),
    "auckland": ("Auckland", "NZ", -36.85, 174.76), "bangkok": ("Bangkok", "TH", 13.76, 100.50),
}
AWS_REGIONS.update({"ap-east-2": ("Taipei", "TW", 25.03, 121.57), "ap-southeast-6": ("Auckland", "NZ", -36.85, 174.76)})
GCP_REGIONS.update({"asia-southeast3": ("Bangkok", "TH", 13.76, 100.50)})


def _city(name, cc=None):
    key = (name or "").lower().replace(" ", "").replace(".", "")
    p = geohint.city_lookup(name, cc) if name else None
    if p:
        return dict(p)
    e = EXTRA_CITIES.get(key)
    if e and (not cc or e[1] == cc):
        return {"city": e[0], "cc": e[1], "lat": e[2], "lon": e[3]}
    return None


def _place(table, region):
    p = table.get(region)
    return {"city": p[0], "cc": p[1], "lat": p[2], "lon": p[3]} if p else None


def _oracle_place(region):
    # "us-ashburn-1", "eu-frankfurt-1", "ap-tokyo-1": the city is in the name
    for tok in region.split("-")[1:-1]:
        p = geohint.WORDS.get(tok)
        if p:
            return dict(p)
        p = _city(tok)
        if p:
            return p
    return None


def parse_aws(d):
    out = []
    for key, pk in (("prefixes", "ip_prefix"), ("ipv6_prefixes", "ipv6_prefix")):
        for p in d.get(key) or []:
            svc, region = p.get("service", ""), p.get("region", "")
            if svc == "AMAZON":
                continue  # superset entries; the specific service rows say more
            cdn = svc in ("CLOUDFRONT", "CLOUDFRONT_ORIGIN_FACING") and region == "GLOBAL"
            out.append((p.get(pk), {"provider": "aws", "service": svc, "region": region, "cdn": "cloudfront" if cdn else None,
                                    "place": None if cdn else _place(AWS_REGIONS, region)}))
    return out


def parse_gcp(d):
    out = []
    for p in d.get("prefixes") or []:
        scope = p.get("scope", "")
        out.append((p.get("ipv4Prefix") or p.get("ipv6Prefix"),
                    {"provider": "gcp", "service": p.get("service", "Google Cloud"), "region": scope,
                     # scope "global" is Google's global load balancers: one address, answered from the front end
                     # nearest the caller, so it has no single place (GeoIP files it under Kansas City)
                     "cdn": "google" if scope == "global" else None,
                     "place": _place(GCP_REGIONS, scope)}))
    return out


def parse_oracle(d):
    out = []
    for r in d.get("regions") or []:
        place = _oracle_place(r.get("region", ""))
        for c in r.get("cidrs") or []:
            out.append((c.get("cidr"), {"provider": "oracle", "service": ",".join(c.get("tags") or []),
                                        "region": r.get("region", ""), "cdn": None, "place": place}))
    return out


def parse_geofeed(text, provider):
    """RFC 8805: prefix,country,region,city,postal"""
    out = []
    for row in csv.reader(io.StringIO(text)):
        if not row or row[0].startswith("#") or len(row) < 4:
            continue
        prefix, cc, city = row[0].strip(), row[1].strip(), row[3].strip()
        out.append((prefix, {"provider": provider, "service": "", "region": city or cc, "cdn": None,
                             "place": _city(city, cc) if city else None}))
    return out


PARSERS = {
    "aws": parse_aws, "gcp": parse_gcp, "oracle": parse_oracle,
    "digitalocean": lambda text: parse_geofeed(text, "digitalocean"),
    "linode": lambda text: parse_geofeed(text, "linode"),
}


class CloudRanges:
    """Immutable longest-prefix table: lookup(ip) -> info dict (provider, service, region, cdn, place, prefix) or None."""

    def __init__(self, entries=()):
        tables = {4: {}, 6: {}}
        for prefix, info in entries:
            try:
                net = ipaddress.ip_network(prefix, strict=False)
            except (ValueError, TypeError):
                continue
            t = tables[net.version].setdefault(net.prefixlen, {})
            key = int(net.network_address)
            old = t.get(key)
            if old is None or (old.get("place") is None and info.get("place")):
                t[key] = dict(info, prefix=str(net))
        self._tables = MappingProxyType({v: MappingProxyType({n: MappingProxyType(t) for n, t in tt.items()}) for v, tt in tables.items()})
        self._lens = MappingProxyType({v: tuple(sorted(tt, reverse=True)) for v, tt in tables.items()})

    def __len__(self):
        return sum(len(t) for tt in self._tables.values() for t in tt.values())

    def lookup(self, ip):
        try:
            a = ipaddress.ip_address(ip)
        except ValueError:
            return None
        x, bits = int(a), a.max_prefixlen
        for plen in self._lens[a.version]:
            info = self._tables[a.version][plen].get(x >> (bits - plen) << (bits - plen))
            if info:
                return dict(info)
        return None
