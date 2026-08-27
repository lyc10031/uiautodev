import json
from unittest.mock import Mock, patch

import pytest

from uiautodev.driver import ios
from uiautodev.driver.remote_storage import RemoteDeviceInfo
from uiautodev.exceptions import IOSDriverException


WDA_URL = "http://10.209.28.186:8100"
WDA_SERIAL = "wda-10_209_28_186_8100"


def test_init_with_wda_url_uses_remote_mode():
    with patch.object(ios.wdapy, "AppiumClient") as appium_client:
        driver = ios.IOSDriver(wda_url=WDA_URL)

    assert driver.is_remote is True
    assert driver.wda_url == WDA_URL
    assert driver.serial == WDA_SERIAL
    assert driver.device is None
    appium_client.assert_called_once_with(WDA_URL)


def test_init_with_wda_url_preserves_explicit_serial():
    with patch.object(ios.wdapy, "AppiumClient"):
        driver = ios.IOSDriver(serial="custom-serial", wda_url=WDA_URL)

    assert driver.serial == "custom-serial"


def test_init_with_stored_remote_serial_loads_wda_url(tmp_path):
    manager = ios.RemoteDeviceManager(storage_file=tmp_path / "remote_devices.json")
    manager.save(RemoteDeviceInfo(serial=WDA_SERIAL, wda_url=WDA_URL))

    with patch.object(ios, "RemoteDeviceManager", return_value=manager), patch.object(
        ios.wdapy, "AppiumClient"
    ) as appium_client:
        driver = ios.IOSDriver(serial=WDA_SERIAL)

    assert driver.is_remote is True
    assert driver.wda_url == WDA_URL
    assert driver.serial == WDA_SERIAL
    assert driver.device is None
    appium_client.assert_called_once_with(WDA_URL)


def test_init_with_unknown_remote_serial_raises_exception(tmp_path):
    manager = ios.RemoteDeviceManager(storage_file=tmp_path / "remote_devices.json")

    with patch.object(ios, "RemoteDeviceManager", return_value=manager), pytest.raises(
        IOSDriverException, match="wda-unknown"
    ):
        ios.IOSDriver(serial="wda-unknown")


def test_dump_hierarchy_uses_remote_appium_client():
    source = (
        '<XCUIElementTypeApplication type="XCUIElementTypeApplication" '
        'name="Demo" visible="true" x="0" y="0" width="100" height="200">'
        '</XCUIElementTypeApplication>'
    )
    source_tree = Mock(value=source)

    with patch.object(ios.wdapy, "AppiumClient") as appium_client:
        appium_client.return_value.sourcetree.return_value = source_tree
        driver = ios.IOSDriver(wda_url=WDA_URL)
        xml_data, hierarchy = driver.dump_hierarchy()

    assert xml_data == source
    assert hierarchy.name == "XCUIElementTypeApplication"
    appium_client.return_value.sourcetree.assert_called_once_with()


def test_remote_request_returns_response_content():
    session = Mock()
    session.request.return_value = Mock(status_code=200, content=b"status")

    with patch.object(ios.requests, "Session", return_value=session):
        driver = ios.IOSDriver(wda_url=WDA_URL)
        result = driver._request("GET", "/status")

    assert result == b"status"
    session.request.assert_called_once_with(
        "GET", f"{WDA_URL}/status", json=None, timeout=10.0
    )


def test_remote_request_forwards_custom_timeout_and_kwargs():
    session = Mock()
    session.request.return_value = Mock(status_code=200, content=b"status")

    with patch.object(ios.requests, "Session", return_value=session):
        driver = ios.IOSDriver(wda_url=WDA_URL)
        result = driver._request(
            "POST",
            "/session",
            payload={"capabilities": {}},
            timeout=3.5,
            headers={"X-Test": "true"},
        )

    assert result == b"status"
    session.request.assert_called_once_with(
        "POST",
        f"{WDA_URL}/session",
        json={"capabilities": {}},
        timeout=3.5,
        headers={"X-Test": "true"},
    )


def test_remote_request_raises_on_non_200_response():
    session = Mock()
    session.request.return_value = Mock(status_code=500, content=b"failure")

    with patch.object(ios.requests, "Session", return_value=session):
        driver = ios.IOSDriver(wda_url=WDA_URL)
        with pytest.raises(IOSDriverException, match="500"):
            driver._request("GET", "/status")


def test_status_returns_parsed_json_dict():
    session = Mock()
    session.request.return_value = Mock(
        status_code=200, content=json.dumps({"value": {"ready": True}}).encode()
    )

    with patch.object(ios.requests, "Session", return_value=session):
        driver = ios.IOSDriver(wda_url=WDA_URL)

    assert driver.status() == {"value": {"ready": True}}
