from unittest.mock import Mock, patch

import pytest

from uiautodev import provider
from uiautodev.driver.ios import IOSDriver
from uiautodev.driver.remote_storage import RemoteDeviceInfo
from uiautodev.exceptions import IOSDriverException
from uiautodev.utils.usbmux import MuxDevice


WDA_URL = "http://10.209.28.186:8100"
WDA_SERIAL = "wda-10_209_28_186_8100"


def test_list_devices_aggregates_usb_and_remote_devices():
    usb_device = MuxDevice(1, "usb-serial", "USB")
    remote_device = RemoteDeviceInfo(
        serial=WDA_SERIAL,
        wda_url=WDA_URL,
        alias="Remote Lab iPhone",
        model="iPhone 15 Pro",
        version="17.4",
    )
    remote_manager = Mock()
    remote_manager.list_all.return_value = [remote_device]

    with patch.object(provider, "list_devices", return_value=[usb_device]), patch.object(
        provider, "RemoteDeviceManager", return_value=remote_manager, create=True
    ):
        devices = provider.IOSProvider().list_devices()

    assert [device.serial for device in devices] == ["usb-serial", WDA_SERIAL]
    usb_info, remote_info = devices
    assert usb_info.name == "unknown"
    assert remote_info.name == "Remote Lab iPhone (10.209.28.186:8100)"
    assert remote_info.model == "iPhone 15 Pro"
    assert remote_info.product == "17.4"
    assert remote_info.status == "device"
    assert remote_info.enabled is True


def test_list_devices_uses_remote_defaults_without_alias_or_metadata():
    remote_device = RemoteDeviceInfo(serial="wda-device", wda_url="https://wda.example.test/")
    remote_manager = Mock()
    remote_manager.list_all.return_value = [remote_device]

    with patch.object(provider, "list_devices", return_value=[]), patch.object(
        provider, "RemoteDeviceManager", return_value=remote_manager, create=True
    ):
        devices = provider.IOSProvider().list_devices()

    assert devices[0].name == "Remote WDA (wda.example.test)"
    assert devices[0].model == "iOS Remote Device"
    assert devices[0].product == "WDA"


def test_list_devices_returns_remote_devices_when_usbmux_fails(caplog):
    remote_device = RemoteDeviceInfo(
        serial=WDA_SERIAL,
        wda_url=WDA_URL,
        alias="Remote Lab iPhone",
    )
    remote_manager = Mock()
    remote_manager.list_all.return_value = [remote_device]

    with patch.object(provider, "list_devices", side_effect=RuntimeError("usbmuxd unavailable")), patch.object(
        provider, "RemoteDeviceManager", return_value=remote_manager, create=True
    ):
        devices = provider.IOSProvider().list_devices()

    assert [device.serial for device in devices] == [WDA_SERIAL]
    assert "Failed to list USB iOS devices" in caplog.text


def test_get_device_driver_returns_remote_ios_driver_for_wda_serial():
    remote_device = RemoteDeviceInfo(serial=WDA_SERIAL, wda_url=WDA_URL)
    remote_manager = Mock()
    remote_manager.get.return_value = remote_device
    with patch.object(provider, "RemoteDeviceManager", return_value=remote_manager), patch(
        "uiautodev.driver.ios.wdapy.AppiumClient"
    ):
        driver = provider.IOSProvider().get_device_driver(WDA_SERIAL)

    assert isinstance(driver, IOSDriver)
    assert driver.is_remote is True


def test_get_device_driver_returns_usb_ios_driver_for_normal_serial():
    usb_device = MuxDevice(1, "usb-serial", "USB")
    with patch("uiautodev.driver.ios.select_device", return_value=usb_device), patch(
        "uiautodev.driver.ios.wdapy.AppiumUSBClient"
    ):
        driver = provider.IOSProvider().get_device_driver("usb-serial")

    assert isinstance(driver, IOSDriver)
    assert driver.is_remote is False


def test_get_device_driver_looks_up_remote_and_passes_wda_url():
    remote_device = RemoteDeviceInfo(serial=WDA_SERIAL, wda_url=WDA_URL)
    remote_manager = Mock()
    remote_manager.get.return_value = remote_device
    expected_driver = Mock()
    with patch.object(provider, "IOSDriver", return_value=expected_driver) as ios_driver:
        ios_provider = provider.IOSProvider()
        ios_provider.remote_manager = remote_manager
        driver = ios_provider.get_device_driver(WDA_SERIAL)

    assert driver is expected_driver
    remote_manager.get.assert_called_once_with(WDA_SERIAL)
    ios_driver.assert_called_once_with(serial=WDA_SERIAL, wda_url=WDA_URL)


def test_get_device_driver_raises_when_remote_device_is_not_found():
    remote_manager = Mock()
    remote_manager.get.return_value = None
    ios_provider = provider.IOSProvider()
    ios_provider.remote_manager = remote_manager

    with patch.object(provider, "IOSDriver") as ios_driver:
        with pytest.raises(IOSDriverException, match=f"Remote device not found: {WDA_SERIAL}"):
            ios_provider.get_device_driver(WDA_SERIAL)

    remote_manager.get.assert_called_once_with(WDA_SERIAL)
    ios_driver.assert_not_called()


def test_get_device_driver_uses_updated_remote_wda_url():
    old_device = RemoteDeviceInfo(serial=WDA_SERIAL, wda_url="http://old-wda:8100")
    updated_device = RemoteDeviceInfo(serial=WDA_SERIAL, wda_url="http://new-wda:8100")
    remote_manager = Mock()
    remote_manager.get.side_effect = [old_device, updated_device]
    first_driver = Mock(wda_url=old_device.wda_url)
    updated_driver = Mock(wda_url=updated_device.wda_url)

    with patch.object(provider, "IOSDriver", side_effect=[first_driver, updated_driver]) as ios_driver:
        ios_provider = provider.IOSProvider()
        ios_provider.remote_manager = remote_manager
        assert ios_provider.get_device_driver(WDA_SERIAL) is first_driver
        assert ios_provider.get_device_driver(WDA_SERIAL) is updated_driver

    assert first_driver.wda_url == "http://old-wda:8100"
    assert updated_driver.wda_url == "http://new-wda:8100"
    assert remote_manager.get.call_count == 2
    assert ios_driver.call_args_list == [
        (( ), {"serial": WDA_SERIAL, "wda_url": old_device.wda_url}),
        (( ), {"serial": WDA_SERIAL, "wda_url": updated_device.wda_url}),
    ]


def test_list_devices_returns_usb_devices_when_remote_storage_fails(caplog):
    usb_device = MuxDevice(1, "usb-serial", "USB")
    remote_manager = Mock()
    remote_manager.list_all.side_effect = RuntimeError("remote storage unavailable")

    with patch.object(provider, "list_devices", return_value=[usb_device]), patch.object(
        provider, "RemoteDeviceManager", return_value=remote_manager, create=True
    ):
        devices = provider.IOSProvider().list_devices()

    assert [device.serial for device in devices] == ["usb-serial"]
    assert "Failed to list remote iOS devices" in caplog.text
