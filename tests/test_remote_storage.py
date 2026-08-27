import json
from pathlib import Path

from uiautodev.driver.remote_storage import (
    RemoteDeviceInfo,
    RemoteDeviceManager,
    normalize_url,
    url_to_serial,
)


def test_url_to_serial_and_normalize():
    assert normalize_url(" http://10.209.28.186:8100/ ") == "http://10.209.28.186:8100"
    assert normalize_url("10.209.28.186:8100") == "http://10.209.28.186:8100"
    assert normalize_url("https://wda.example.test/path/") == "https://wda.example.test/path"
    assert url_to_serial("http://10.209.28.186:8100") == "wda-10_209_28_186_8100"
    assert url_to_serial("https://wda.example.test/path/") == "wda-wda_example_test_path"


def test_remote_device_info_defaults_and_manager_crud(tmp_path: Path):
    storage_file = tmp_path / "remote_devices.json"
    manager = RemoteDeviceManager(storage_file=storage_file)

    assert manager.list_all() == []
    assert manager.get("missing") is None
    assert manager.remove("missing") is False

    device = RemoteDeviceInfo(
        serial="wda-10_209_28_186_8100",
        wda_url="http://10.209.28.186:8100",
        alias="Lab iPhone 15 Pro",
        model="iPhone 15 Pro",
        version="17.4",
    )
    manager.save(device)

    loaded = manager.get(device.serial)
    assert loaded is not None
    assert loaded.alias == "Lab iPhone 15 Pro"
    assert loaded.wda_url == "http://10.209.28.186:8100"
    assert loaded.created_at
    assert loaded.last_seen is None
    assert len(manager.list_all()) == 1

    device.alias = "Updated Alias"
    manager.save(device)
    updated = manager.get(device.serial)
    assert updated is not None
    assert updated.alias == "Updated Alias"
    assert len(manager.list_all()) == 1

    assert manager.remove(device.serial) is True
    assert manager.get(device.serial) is None
    assert manager.list_all() == []


def test_manager_persists_json_atomically_and_reloads(tmp_path: Path):
    storage_file = tmp_path / "nested" / "remote_devices.json"
    device = RemoteDeviceInfo(
        serial="wda-device",
        wda_url="http://device:8100",
        alias="Test device",
    )

    RemoteDeviceManager(storage_file=storage_file).save(device)

    assert storage_file.exists()
    assert not (storage_file.parent / "remote_devices.tmp").exists()
    payload = json.loads(storage_file.read_text(encoding="utf-8"))
    assert payload["version"] == 1
    assert payload["devices"][device.serial]["alias"] == "Test device"
    assert RemoteDeviceManager(storage_file=storage_file).get(device.serial) == device


def test_corrupted_file_is_backed_up_and_recovered(tmp_path: Path):
    storage_file = tmp_path / "remote_devices.json"
    storage_file.write_text("invalid json content", encoding="utf-8")

    manager = RemoteDeviceManager(storage_file=storage_file)

    assert manager.list_all() == []
    backup_file = tmp_path / "remote_devices.json.bak"
    assert backup_file.exists()
    assert backup_file.read_text(encoding="utf-8") == "invalid json content"

    manager.save(
        RemoteDeviceInfo(serial="wda-recovered", wda_url="http://recovered:8100")
    )
    assert manager.get("wda-recovered") is not None
