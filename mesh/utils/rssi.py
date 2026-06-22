import re


def normalize_mac(mac: str) -> str:
    return mac.lower().replace("-", ":").strip()


def parse_rssi(value: object) -> int | None:
    if value is None:
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        return int(value)
    match = re.search(r"-?\d+", str(value).strip())
    if not match:
        return None
    return int(match.group())
