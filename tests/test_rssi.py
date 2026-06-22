import pytest

from mesh.utils.rssi import normalize_mac, parse_rssi


def test_parse_rssi():
    assert parse_rssi(-57) == -57
    assert parse_rssi("-57") == -57
    assert parse_rssi("-65@6Mbps") == -65
    assert parse_rssi(None) is None


def test_normalize_mac():
    assert normalize_mac("AA-BB-CC-DD-EE-FF") == "aa:bb:cc:dd:ee:ff"


def test_format_keenetic_ap():
    from mesh.adapters.keenetic import _format_keenetic_ap, _iface_label

    assert _format_keenetic_ap("WifiMaster1/AccessPoint0") == "5 GHz"
    assert _format_keenetic_ap("WifiMaster0/AccessPoint1") == "2.4 GHz Guest"
    assert _iface_label({"id": "Bridge0", "name": "Home", "description": "Home network"}) == "Bridge0"
