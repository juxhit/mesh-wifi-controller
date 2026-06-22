import re
from dataclasses import dataclass

import httpx

from mesh.db.models import Firmware, Vendor
from mesh.catalog import detect_firmware_from_text

MODEL_PATTERNS: list[tuple[Vendor, re.Pattern[str], str]] = [
    (Vendor.asus, re.compile(r"\b(rt[- ]?ax[\w]+|rt[- ]?ac[\w]+|gt[- ]?ax[\w]+|zenwifi[\w]*)\b", re.I), "router"),
    (Vendor.tplink, re.compile(r"\b(archer\s*[\w-]+|deco\s*[\w-]+|ax\d+[\w]*|ac\d+[\w]*)\b", re.I), "router"),
    (Vendor.dlink, re.compile(r"\b(dir[- ]?\d+[\w]*|dap[- ]?\d+[\w]*|covr[- ]?[\w-]+)\b", re.I), "router"),
    (Vendor.mikrotik, re.compile(r"\b(hap\s*[\w-]+|rb\d+[\w]*|ccr\d+[\w]*|crs\d+[\w]*|ltap[\w]*)\b", re.I), "router"),
    (Vendor.keenetic, re.compile(r"\b(keenetic\s*[\w-]+|giga|hero|skipper|speedster)\b", re.I), "router"),
    (Vendor.xiaomi, re.compile(r"\b(router\s*[\w-]*|mi\s*router|redmi\s*router|ax\d+)\b", re.I), "router"),
    (Vendor.huawei, re.compile(r"\b(ax\d+\s*pro|huawei\s*router|hg\d+)\b", re.I), "router"),
    (Vendor.tenda, re.compile(r"\b(ac\d+|ax\d+|nova|tenda)\b", re.I), "router"),
    (Vendor.cudy, re.compile(r"\b(wr\d+|cudy)\b", re.I), "router"),
    (Vendor.cisco, re.compile(r"\b(rv\d+|meraki|linksys)\b", re.I), "router"),
]

HOSTNAME_VENDOR_HINTS: list[tuple[Vendor, re.Pattern[str]]] = [
    (Vendor.keenetic, re.compile(r"keenetic|netcraze", re.I)),
    (Vendor.mikrotik, re.compile(r"mikrotik|routeros", re.I)),
    (Vendor.asus, re.compile(r"asus|asuswrt", re.I)),
    (Vendor.tplink, re.compile(r"tp-?link|tplink|deco|archer", re.I)),
    (Vendor.dlink, re.compile(r"d-?link|dlink", re.I)),
    (Vendor.xiaomi, re.compile(r"xiaomi|mi-router|miwifi", re.I)),
    (Vendor.huawei, re.compile(r"huawei", re.I)),
    (Vendor.honor, re.compile(r"honor", re.I)),
    (Vendor.tenda, re.compile(r"tenda", re.I)),
    (Vendor.cudy, re.compile(r"cudy", re.I)),
    (Vendor.cisco, re.compile(r"cisco|linksys|meraki", re.I)),
]


@dataclass
class DeviceFingerprint:
    vendor: Vendor | None = None
    firmware: Firmware | None = None
    confidence: str = "unknown"
    device_type: str = "unknown"
    model: str | None = None
    product_name: str | None = None
    model_hint: str | None = None


def _match_model(text: str) -> DeviceFingerprint | None:
    for vendor, pattern, device_type in MODEL_PATTERNS:
        match = pattern.search(text)
        if match:
            model = match.group(1).strip()
            return DeviceFingerprint(
                vendor=vendor,
                confidence="medium",
                device_type=device_type,
                model=model,
                product_name=model,
                model_hint=model.lower().replace(" ", ""),
            )
    return None


def fingerprint_from_hostname(hostname: str | None) -> DeviceFingerprint | None:
    if not hostname:
        return None
    for vendor, pattern in HOSTNAME_VENDOR_HINTS:
        if pattern.search(hostname):
            fp = _match_model(hostname) or DeviceFingerprint(vendor=vendor, confidence="low", device_type="router")
            if not fp.model_hint:
                fp.model_hint = vendor.value
            return fp
    return _match_model(hostname)


async def fingerprint_from_http(
    ip: str, port: int, timeout: float, client: httpx.AsyncClient | None = None
) -> DeviceFingerprint:
    scheme = "https" if port == 443 else "http"
    fp = DeviceFingerprint()

    async def _probe(http: httpx.AsyncClient) -> None:
        nonlocal fp
        auth_resp = await http.get(f"{scheme}://{ip}:{port}/auth")
        headers = auth_resp.headers

        if headers.get("X-NDM-Challenge") or headers.get("X-NDM-Realm"):
            fp.vendor = Vendor.keenetic
            fp.firmware = Firmware.keenetic_os
            fp.confidence = "high"
            fp.device_type = "router"
            fp.model_hint = "keenetic"
            platform = headers.get("X-NDM-Platform") or headers.get("X-NDM-Version")
            if platform:
                fp.product_name = platform
                fp.model = platform

        resp = await http.get(f"{scheme}://{ip}:{port}/")
        text = resp.text
        text_lower = text.lower()
        server = headers.get("server", "").lower() or resp.headers.get("server", "").lower()
        title_match = re.search(r"<title>([^<]+)</title>", text, re.I)
        title = title_match.group(1).strip() if title_match else ""
        body_source = f"{title} {text_lower[:8000]} {server}"
        _apply_body_heuristics(fp, body_source, text_lower, server, title, text)

    try:
        if client is not None:
            await _probe(client)
        else:
            async with httpx.AsyncClient(timeout=timeout, verify=False, follow_redirects=True) as owned:
                await _probe(owned)
    except httpx.HTTPError:
        pass

    return fp


def _apply_body_heuristics(
    fp: DeviceFingerprint, body_source: str, text_lower: str, server: str, title: str, text: str
) -> None:
    if fp.vendor is None:
        if "mikrotik" in body_source or "routeros" in body_source or "webfig" in text_lower:
            fp.vendor = Vendor.mikrotik
            fp.firmware = Firmware.routeros
            fp.confidence = "high" if "routeros" in server else "medium"
            fp.device_type = "router"
            fp.model_hint = "mikrotik"
        elif "asus" in body_source or "asuswrt" in body_source:
            fp.vendor = Vendor.asus
            fp.confidence = "medium"
            fp.device_type = "router"
            fp.model_hint = "asuswrt"
        elif "tp-link" in body_source or "tplink" in body_source or "tether" in body_source:
            fp.vendor = Vendor.tplink
            fp.confidence = "medium"
            fp.device_type = "router"
            fp.model_hint = "tplink"
        elif "d-link" in body_source or "dlink" in body_source:
            fp.vendor = Vendor.dlink
            fp.confidence = "medium"
            fp.device_type = "router"
            fp.model_hint = "dlink"
        elif "keenetic" in body_source or "ndm" in server:
            fp.vendor = Vendor.keenetic
            fp.firmware = Firmware.keenetic_os
            fp.confidence = "medium"
            fp.device_type = "router"
            fp.model_hint = "keenetic"
        elif "xiaomi" in body_source or "miwifi" in body_source:
            fp.vendor = Vendor.xiaomi
            fp.confidence = "medium"
            fp.device_type = "router"
            fp.model_hint = "xiaomi"
        elif "huawei" in body_source:
            fp.vendor = Vendor.huawei
            fp.confidence = "medium"
            fp.device_type = "router"
            fp.model_hint = "huawei"
        elif "honor" in body_source:
            fp.vendor = Vendor.honor
            fp.confidence = "medium"
            fp.device_type = "router"
            fp.model_hint = "honor"
        elif "tenda" in body_source:
            fp.vendor = Vendor.tenda
            fp.confidence = "medium"
            fp.device_type = "router"
            fp.model_hint = "tenda"
        elif "cudy" in body_source:
            fp.vendor = Vendor.cudy
            fp.confidence = "medium"
            fp.device_type = "router"
            fp.model_hint = "cudy"
        elif "cisco" in body_source or "linksys" in body_source:
            fp.vendor = Vendor.cisco
            fp.confidence = "medium"
            fp.device_type = "router"
            fp.model_hint = "cisco"

    detected_fw = detect_firmware_from_text(body_source)
    if detected_fw:
        fp.firmware = detected_fw
        if detected_fw == Firmware.asuswrt and fp.vendor is None:
            fp.vendor = Vendor.asus
        if detected_fw == Firmware.merlin and fp.vendor is None:
            fp.vendor = Vendor.asus
            fp.model_hint = "merlin"

    model_fp = _match_model(f"{title} {text[:5000]}")
    if model_fp:
        if fp.vendor is None:
            fp.vendor = model_fp.vendor
        fp.model = model_fp.model or fp.model
        fp.product_name = model_fp.product_name or fp.product_name
        fp.model_hint = model_fp.model_hint or fp.model_hint
        fp.device_type = model_fp.device_type
        if fp.confidence == "unknown":
            fp.confidence = "medium"

    if not fp.product_name and title and title.lower() not in ("login", "router", "wireless"):
        fp.product_name = title[:80]

    if "access point" in text_lower or "accesspoint" in text_lower:
        fp.device_type = "access_point"
    elif "repeater" in text_lower or "extender" in text_lower:
        fp.device_type = "repeater"
    elif fp.device_type == "unknown" and fp.vendor:
        fp.device_type = "router"


def merge_fingerprints(*fps: DeviceFingerprint | None) -> DeviceFingerprint:
    result = DeviceFingerprint()
    priority = {"high": 3, "medium": 2, "low": 1, "unknown": 0}

    for fp in fps:
        if not fp:
            continue
        if fp.vendor and (result.vendor is None or priority[fp.confidence] > priority[result.confidence]):
            result.vendor = fp.vendor
            result.confidence = fp.confidence
        if fp.model and not result.model:
            result.model = fp.model
        if fp.product_name and not result.product_name:
            result.product_name = fp.product_name
        if fp.model_hint and not result.model_hint:
            result.model_hint = fp.model_hint
        if fp.firmware and not result.firmware:
            result.firmware = fp.firmware
        if fp.device_type != "unknown" and result.device_type == "unknown":
            result.device_type = fp.device_type
        elif fp.device_type != "unknown" and priority.get(fp.confidence, 0) >= priority.get(result.confidence, 0):
            result.device_type = fp.device_type

    return result
