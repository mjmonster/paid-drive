"""Where an IP address is: province, city and carrier, from a file shipped with the app (app/ip2region, Apache-2.0 / MIT).

Looked up here and never asked of another company, so no buyer's address leaves the server. Worked out when an order is
shown, not when it is placed: a newer file also corrects older orders. To update it, replace the .xdb file.

The file: 256 bytes of header, then for each of the 65536 first two bytes of an address the (start, end) of its part of
the index; an index entry is first address, last address, length and position of "country|province|city|carrier|code".
"""
from functools import lru_cache
import ipaddress
import mmap
from pathlib import Path
import struct

FILE = Path(__file__).resolve().parent / "ip2region/ip2region_v4.xdb"
PRIVATE = "内网地址"   # on the live site this means the proxy does not pass the buyer's address on (FORWARDED_ALLOW_IPS)
_ENTRY = struct.Struct("<IIHI")


@lru_cache(maxsize=1)
def _data():
    with FILE.open("rb") as file:
        return mmap.mmap(file.fileno(), 0, access=mmap.ACCESS_READ)


def _find(address: int) -> str | None:
    data = _data()
    start, end = struct.unpack_from("<II", data, 256 + (address >> 16) * 8)
    low, high = 0, (end - start) // _ENTRY.size
    while low <= high:
        middle = (low + high) // 2
        first, last, length, position = _ENTRY.unpack_from(data, start + middle * _ENTRY.size)
        if address < first:
            high = middle - 1
        elif address > last:
            low = middle + 1
        else:
            return data[position:position + length].decode("utf-8")
    return None


def locate(ip: str | None) -> str | None:
    """「广东省 深圳市 · 移动」. None when unknown; IPv6 is not in the file."""
    try:
        address = ipaddress.ip_address(ip or "")
    except ValueError:
        return None
    address = getattr(address, "ipv4_mapped", None) or address
    if address.is_private:
        return PRIVATE
    found = _find(int(address)) if address.version == 4 else None
    if not found:
        return None
    country, province, city, carrier = (part if part != "0" else "" for part in found.split("|")[:4])
    place = " ".join(dict.fromkeys(part for part in ("" if country == "中国" and province else country, province, city) if part))
    return " · ".join(part for part in (place, carrier) if part) or None
