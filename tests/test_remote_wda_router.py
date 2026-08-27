from types import SimpleNamespace
from unittest.mock import Mock, patch

from fastapi.testclient import TestClient

from uiautodev.app import app
from uiautodev.driver.remote_storage import RemoteDeviceInfo
from uiautodev.router import remote_wda


client = TestClient(app)


def test_probe_returns_wda_metadata_from_status_dict():
    status = {
        "value": {
            "build": {"version": "17.4"},
            "device": "iPhone 15 Pro",
        }
    }

    with patch.object(remote_wda.wdapy, "AppiumClient") as appium_client:
        appium_client.return_value.request.return_value = status
        response = client.post(
            "/api/ios/remote/probe", json={"url": " 10.0.0.2:8100/ "}
        )

    assert response.status_code == 200
    assert response.json() == {
        "success": True,
        "url": "http://10.0.0.2:8100",
        "serial": "wda-10_0_0_2_8100",
        "model": "iPhone 15 Pro",
        "version": "17.4",
    }
    appium_client.assert_called_once_with("http://10.0.0.2:8100")


def test_probe_prefers_ios_version_over_wda_build_version():
    status = {
        "value": {
            "build": {"version": "9.9.9"},
            "os": {"name": "iOS", "version": "26.1"},
            "device": "iphone",
        }
    }

    with patch.object(remote_wda.wdapy, "AppiumClient") as appium_client:
        appium_client.return_value.request.return_value = status
        response = client.post(
            "/api/ios/remote/probe", json={"url": "10.209.28.186:8100"}
        )

    assert response.status_code == 200
    assert response.json()["version"] == "26.1"


def test_probe_returns_clear_error_on_connection_failure():
    with patch.object(remote_wda.wdapy, "AppiumClient") as appium_client:
        appium_client.return_value.request.side_effect = OSError("offline")
        response = client.post("/api/ios/remote/probe", json={"url": "wda.test:8100"})

    assert response.status_code == 200
    assert response.json() == {"success": False, "message": "无法连接到 WDA: offline"}


def test_probe_times_out_after_five_seconds():
    with patch.object(remote_wda.wdapy, "AppiumClient") as appium_client:
        appium_client.return_value.request.side_effect = TimeoutError("timed out")
        response = client.post("/api/ios/remote/probe", json={"url": "wda.test:8100"})

    assert response.status_code == 200
    data = response.json()
    assert data["success"] is False
    assert "超时" in data["message"]


def test_add_normalizes_url_probes_and_saves_device():
    manager = Mock()
    status = SimpleNamespace(build=SimpleNamespace(version="17.5"), device="iPhone 15")

    with patch.object(remote_wda, "RemoteDeviceManager", return_value=manager), patch.object(
        remote_wda.wdapy, "AppiumClient"
    ) as appium_client:
        appium_client.return_value.request.return_value = status
        response = client.post(
            "/api/ios/remote/add",
            json={"url": "https://wda.test:8100/", "alias": "Lab phone"},
        )

    assert response.status_code == 200
    data = response.json()
    assert data["success"] is True
    assert data["device"]["serial"] == "wda-wda_test_8100"
    assert data["device"]["wda_url"] == "https://wda.test:8100"
    assert data["device"]["alias"] == "Lab phone"
    assert data["device"]["model"] == "iPhone 15"
    assert data["device"]["version"] == "17.5"
    manager.save.assert_called_once()
    saved = manager.save.call_args.args[0]
    assert isinstance(saved, RemoteDeviceInfo)
    assert saved.wda_url == "https://wda.test:8100"


def test_add_uses_defaults_when_probe_fails():
    manager = Mock()
    with patch.object(remote_wda, "RemoteDeviceManager", return_value=manager), patch.object(
        remote_wda.wdapy, "AppiumClient"
    ) as appium_client:
        appium_client.return_value.request.side_effect = OSError("offline")
        response = client.post("/api/ios/remote/add", json={"url": "wda.test:8100"})

    assert response.status_code == 200
    device = response.json()["device"]
    assert device["model"] is None
    assert device["version"] is None
    manager.save.assert_called_once()


def test_list_returns_saved_remote_devices():
    devices = [RemoteDeviceInfo(serial="wda-one", wda_url="http://one:8100")]
    with patch.object(remote_wda, "RemoteDeviceManager") as manager_class:
        manager_class.return_value.list_all.return_value = devices
        response = client.get("/api/ios/remote/list")

    assert response.status_code == 200
    assert response.json() == [devices[0].model_dump()]


def test_delete_removes_existing_remote_device():
    with patch.object(remote_wda, "RemoteDeviceManager") as manager_class:
        manager_class.return_value.remove.return_value = True
        response = client.delete("/api/ios/remote/wda-one")

    assert response.status_code == 200
    assert response.json() == {"success": True, "serial": "wda-one"}
    manager_class.return_value.remove.assert_called_once_with("wda-one")


def test_delete_reports_missing_remote_device():
    with patch.object(remote_wda, "RemoteDeviceManager") as manager_class:
        manager_class.return_value.remove.return_value = False
        response = client.delete("/api/ios/remote/missing")

    assert response.status_code == 200
    assert response.json() == {
        "success": False,
        "message": "未找到设备: missing",
    }
