# Remote WDA Support Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Enable `uiautodev` to inspect iOS devices over remote WebDriverAgent (WDA) HTTP endpoints (e.g. `http://10.209.28.186:8100`) via a new "🌐 远程 WDA" tab on the web inspector and full backend driver/provider support.

**Architecture:** A local persistent `RemoteDeviceManager` stores remote WDA configurations; `IOSDriver` is refactored into a dual-mode driver (USB vs Remote WDA) reusing `wdapy.AppiumClient` and the XML hierarchy parser; `IOSProvider` aggregates USB and remote devices; a new FastAPI router provides remote WDA management endpoints; and `uiautodev/router/proxy.py` injects a lightweight frontend script `remote_wda_tab.js` into the proxied web inspector page.

**Tech Stack:** Python 3.10+, FastAPI, Starlette, Pydantic, requests, wdapy, pytest, vanilla JavaScript / Vant UI DOM manipulation.

---

### Task 1: Remote Device Storage (`RemoteDeviceManager`)

**Files:**
- Create: `uiautodev/driver/remote_storage.py`
- Test: `tests/test_remote_storage.py`

- [ ] **Step 1: Write the failing test for RemoteDeviceManager**

Create `tests/test_remote_storage.py`:

```python
import json
from pathlib import Path
from uiautodev.driver.remote_storage import RemoteDeviceManager, RemoteDeviceInfo, url_to_serial, normalize_url


def test_url_to_serial_and_normalize():
    assert normalize_url("http://10.209.28.186:8100/") == "http://10.209.28.186:8100"
    assert normalize_url("10.209.28.186:8100") == "http://10.209.28.186:8100"
    assert url_to_serial("http://10.209.28.186:8100") == "wda-10_209_28_186_8100"


def test_remote_device_manager_crud(tmp_path: Path):
    storage_file = tmp_path / "remote_devices.json"
    manager = RemoteDeviceManager(storage_file=storage_file)

    assert manager.list_all() == []

    device = RemoteDeviceInfo(
        serial="wda-10_209_28_186_8100",
        wda_url="http://10.209.28.186:8100",
        alias="Lab iPhone 15 Pro",
        model="iPhone 15 Pro",
        version="17.4",
    )
    manager.save(device)

    loaded = manager.get("wda-10_209_28_186_8100")
    assert loaded is not None
    assert loaded.alias == "Lab iPhone 15 Pro"
    assert loaded.wda_url == "http://10.209.28.186:8100"
    assert len(manager.list_all()) == 1

    # Update alias
    device.alias = "Updated Alias"
    manager.save(device)
    assert manager.get("wda-10_209_28_186_8100").alias == "Updated Alias"

    # Remove
    assert manager.remove("wda-10_209_28_186_8100") is True
    assert manager.get("wda-10_209_28_186_8100") is None
    assert manager.list_all() == []


def test_remote_device_manager_corrupted_file(tmp_path: Path):
    storage_file = tmp_path / "remote_devices.json"
    storage_file.write_text("invalid json content", encoding="utf-8")

    manager = RemoteDeviceManager(storage_file=storage_file)
    assert manager.list_all() == []
    assert (tmp_path / "remote_devices.json.bak").exists()
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/test_remote_storage.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'uiautodev.driver.remote_storage'`

- [ ] **Step 3: Implement RemoteDeviceManager**

Create `uiautodev/driver/remote_storage.py`:

```python
import json
import logging
import re
import shutil
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional
from pydantic import BaseModel, Field

logger = logging.getLogger(__name__)

DEFAULT_STORAGE_FILE = Path.home() / ".uiautodev" / "remote_devices.json"


def normalize_url(url: str) -> str:
    url = url.strip()
    if not url.startswith("http://") and not url.startswith("https://"):
        url = f"http://{url}"
    return url.rstrip("/")


def url_to_serial(url: str) -> str:
    norm = normalize_url(url)
    clean = re.sub(r"^https?://", "", norm)
    clean = clean.replace(".", "_").replace(":", "_").replace("/", "_")
    return f"wda-{clean}"


class RemoteDeviceInfo(BaseModel):
    serial: str
    wda_url: str
    alias: Optional[str] = None
    model: Optional[str] = None
    version: Optional[str] = None
    created_at: str = Field(default_factory=lambda: datetime.utcnow().isoformat())
    last_seen: Optional[str] = None


class RemoteDeviceManager:
    def __init__(self, storage_file: Optional[Path] = None):
        self.storage_file = storage_file or DEFAULT_STORAGE_FILE

    def _ensure_dir(self):
        self.storage_file.parent.mkdir(parents=True, exist_ok=True)

    def _read_data(self) -> Dict[str, dict]:
        if not self.storage_file.exists():
            return {}
        try:
            with self.storage_file.open("r", encoding="utf-8") as f:
                data = json.load(f)
                return data.get("devices", {})
        except Exception as e:
            logger.warning(f"Failed to read {self.storage_file}: {e}. Backing up.")
            try:
                bak_file = self.storage_file.with_suffix(".json.bak")
                shutil.copyfile(self.storage_file, bak_file)
            except Exception:
                pass
            return {}

    def _write_data(self, devices: Dict[str, dict]):
        self._ensure_dir()
        temp_file = self.storage_file.with_suffix(".tmp")
        payload = {
            "version": 1,
            "devices": devices,
        }
        with temp_file.open("w", encoding="utf-8") as f:
            json.dump(payload, f, indent=2, ensure_ascii=False)
        temp_file.replace(self.storage_file)

    def list_all(self) -> List[RemoteDeviceInfo]:
        raw = self._read_data()
        devices = []
        for item in raw.values():
            try:
                devices.append(RemoteDeviceInfo(**item))
            except Exception as e:
                logger.warning(f"Invalid remote device data {item}: {e}")
        return devices

    def get(self, serial: str) -> Optional[RemoteDeviceInfo]:
        raw = self._read_data()
        if serial in raw:
            return RemoteDeviceInfo(**raw[serial])
        return None

    def save(self, device: RemoteDeviceInfo):
        raw = self._read_data()
        raw[device.serial] = device.dict()
        self._write_data(raw)

    def remove(self, serial: str) -> bool:
        raw = self._read_data()
        if serial in raw:
            del raw[serial]
            self._write_data(raw)
            return True
        return False
```

- [ ] **Step 4: Run test to verify it passes**

Run: `pytest tests/test_remote_storage.py -v`
Expected: PASS

---

### Task 2: Refactor `IOSDriver` for Remote Mode

**Files:**
- Modify: `uiautodev/driver/ios.py`
- Test: `tests/test_ios_driver_remote.py`

- [ ] **Step 1: Write failing test for IOSDriver in Remote Mode**

Create `tests/test_ios_driver_remote.py`:

```python
from unittest.mock import MagicMock, patch
import pytest
from uiautodev.driver.ios import IOSDriver


def test_ios_driver_remote_initialization():
    driver = IOSDriver(wda_url="http://10.209.28.186:8100")
    assert driver.is_remote is True
    assert driver.wda_url == "http://10.209.28.186:8100"
    assert driver.serial == "wda-10_209_28_186_8100"
    assert driver.device is None


@patch("wdapy.AppiumClient")
def test_ios_driver_remote_dump_hierarchy(mock_client_cls):
    mock_wda = MagicMock()
    mock_wda.sourcetree.return_value = {
        "value": "<XCUIElementTypeApplication name='TestApp'></XCUIElementTypeApplication>"
    }
    mock_client_cls.return_value = mock_wda

    driver = IOSDriver(wda_url="http://10.209.28.186:8100")
    hierarchy = driver.dump_hierarchy()

    assert hierarchy is not None
    assert hierarchy.name == "XCUIElementTypeApplication"


@patch("requests.Session.request")
def test_ios_driver_remote_request(mock_req):
    mock_resp = MagicMock()
    mock_resp.status_code = 200
    mock_resp.json.return_value = {"value": {"status": "ok"}}
    mock_req.return_value = mock_resp

    driver = IOSDriver(wda_url="http://10.209.28.186:8100")
    res = driver._request("GET", "/status")

    assert res.json() == {"value": {"status": "ok"}}
    mock_req.assert_called_once()
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/test_ios_driver_remote.py -v`
Expected: FAIL with `TypeError: IOSDriver.__init__() missing 1 required positional argument: 'serial'` or assertion failure.

- [ ] **Step 3: Update IOSDriver to support remote mode**

Modify `uiautodev/driver/ios.py`:
- Update `__init__(self, serial: Optional[str] = None, wda_url: Optional[str] = None)`
- If `wda_url` is provided or `serial.startswith("wda-")`:
  - Flag `self.is_remote = True`
  - Determine `self.wda_url` (from argument or `RemoteDeviceManager().get(serial).wda_url`)
  - Set `self.serial = serial or url_to_serial(self.wda_url)`
  - Set `self.device = None`
  - Initialize `self.wda = wdapy.AppiumClient(self.wda_url)`
  - Initialize `self._session = requests.Session()`
- In `_request(method, path, **kwargs)`:
  - If `self.is_remote`:
    - Send request via `self._session.request(method, f"{self.wda_url}{path}", timeout=kwargs.pop("timeout", 10.0), **kwargs)`
  - If not `self.is_remote`:
    - Keep current USB connection code: `conn = self.device.make_http_connection(port=8100) ...`
- Ensure all methods (`dump_hierarchy`, `screenshot`, `window_size`, `tap`, `home`, `app_current`, `status`, etc.) work seamlessly.

- [ ] **Step 4: Run test to verify it passes**

Run: `pytest tests/test_ios_driver_remote.py -v`
Expected: PASS

---

### Task 3: Refactor `IOSProvider` for Device Aggregation

**Files:**
- Modify: `uiautodev/provider.py`
- Test: `tests/test_ios_provider.py`

- [ ] **Step 1: Write failing test for IOSProvider aggregation**

Create `tests/test_ios_provider.py`:

```python
from unittest.mock import MagicMock, patch
from uiautodev.provider import IOSProvider, DeviceInfo
from uiautodev.driver.remote_storage import RemoteDeviceInfo


@patch("uiautodev.driver.remote_storage.RemoteDeviceManager.list_all")
@patch("usbmux.list_devices")
def test_ios_provider_list_devices(mock_usb_list, mock_remote_list):
    # Mock USB device
    usb_dev = MagicMock()
    usb_dev.serial = "00008101-00123456789"
    mock_usb_list.return_value = [usb_dev]

    # Mock Remote device
    mock_remote_list.return_value = [
        RemoteDeviceInfo(
            serial="wda-10_209_28_186_8100",
            wda_url="http://10.209.28.186:8100",
            alias="Remote Lab iPhone",
            model="iPhone 15",
            version="17.4",
        )
    ]

    provider = IOSProvider()
    devices = provider.list_devices()

    assert len(devices) == 2
    serials = [d.serial for d in devices]
    assert "00008101-00123456789" in serials
    assert "wda-10_209_28_186_8100" in serials

    remote_item = next(d for d in devices if d.serial == "wda-10_209_28_186_8100")
    assert remote_item.name == "Remote Lab iPhone (10.209.28.186:8100)"
    assert remote_item.model == "iPhone 15"


@patch("uiautodev.driver.remote_storage.RemoteDeviceManager.get")
def test_ios_provider_get_remote_driver(mock_remote_get):
    mock_remote_get.return_value = RemoteDeviceInfo(
        serial="wda-10_209_28_186_8100",
        wda_url="http://10.209.28.186:8100",
    )

    provider = IOSProvider()
    driver = provider.get_device_driver("wda-10_209_28_186_8100")

    assert driver.is_remote is True
    assert driver.wda_url == "http://10.209.28.186:8100"
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/test_ios_provider.py -v`
Expected: FAIL (because `IOSProvider` currently only returns usbmux devices and cannot resolve `wda-` serials).

- [ ] **Step 3: Update IOSProvider**

Modify `uiautodev/provider.py`:
- In `IOSProvider`:
  - Add `self.remote_manager = RemoteDeviceManager()`
  - In `list_devices()`:
    - Query `usbmux.list_devices()` (wrapped in try/except)
    - Query `self.remote_manager.list_all()`
    - For each remote device, create `DeviceInfo(serial=dev.serial, name=..., model=dev.model or "iOS Device", platform="ios", prop={"remote": True, "wda_url": dev.wda_url})`
    - Return combined list
  - In `get_device_driver(serial: str)`:
    - If `serial.startswith("wda-")`:
      - Get remote info from `self.remote_manager.get(serial)`
      - If found, return `IOSDriver(serial=serial, wda_url=remote_info.wda_url)`
      - Otherwise, attempt to construct URL or raise `DeviceNotFoundException`
    - Else: return `IOSDriver(serial=serial)`

- [ ] **Step 4: Run test to verify it passes**

Run: `pytest tests/test_ios_provider.py -v`
Expected: PASS

---

### Task 4: Remote WDA API Router

**Files:**
- Create: `uiautodev/router/remote_wda.py`
- Modify: `uiautodev/app.py`
- Test: `tests/test_remote_wda_router.py`

- [ ] **Step 1: Write failing test for Remote WDA Router endpoints**

Create `tests/test_remote_wda_router.py`:

```python
from unittest.mock import patch, MagicMock
from fastapi.testclient import TestClient
from uiautodev.app import app
from uiautodev.driver.remote_storage import RemoteDeviceInfo

client = TestClient(app)


@patch("wdapy.AppiumClient")
def test_probe_endpoint_success(mock_client_cls):
    mock_client = MagicMock()
    mock_client.status.return_value = {
        "build": {"version": "1.0"},
        "os": {"version": "17.4", "name": "iOS"},
        "device": "iPhone",
    }
    mock_client_cls.return_value = mock_client

    response = client.post(
        "/api/ios/remote/probe",
        json={"url": "http://10.209.28.186:8100"},
    )
    assert response.status_code == 200
    data = response.json()
    assert data["success"] is True
    assert data["version"] == "17.4"


@patch("wdapy.AppiumClient")
def test_probe_endpoint_failure(mock_client_cls):
    mock_client = MagicMock()
    mock_client.status.side_effect = Exception("Connection refused")
    mock_client_cls.return_value = mock_client

    response = client.post(
        "/api/ios/remote/probe",
        json={"url": "http://invalid-ip:8100"},
    )
    assert response.status_code == 200
    data = response.json()
    assert data["success"] is False
    assert "无法连接到 WDA" in data["message"]


@patch("wdapy.AppiumClient")
def test_add_and_list_and_delete_remote_device(mock_client_cls, tmp_path):
    mock_client = MagicMock()
    mock_client.status.return_value = {
        "os": {"version": "17.4"},
        "device": "iPhone 15",
    }
    mock_client_cls.return_value = mock_client

    # Add
    resp_add = client.post(
        "/api/ios/remote/add",
        json={"url": "http://10.209.28.186:8100", "alias": "Lab Phone"},
    )
    assert resp_add.status_code == 200
    add_data = resp_add.json()
    assert add_data["success"] is True
    serial = add_data["device"]["serial"]
    assert serial == "wda-10_209_28_186_8100"

    # List
    resp_list = client.get("/api/ios/remote/list")
    assert resp_list.status_code == 200
    list_data = resp_list.json()
    assert any(d["serial"] == serial for d in list_data)

    # Delete
    resp_del = client.delete(f"/api/ios/remote/{serial}")
    assert resp_del.status_code == 200
    assert resp_del.json()["success"] is True
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/test_remote_wda_router.py -v`
Expected: FAIL (404 Not Found on `/api/ios/remote/probe`).

- [ ] **Step 3: Implement Remote WDA Router and mount in app.py**

Create `uiautodev/router/remote_wda.py`:
- Pydantic models: `ProbeRequest`, `ProbeResponse`, `AddRemoteDeviceRequest`, `AddRemoteDeviceResponse`
- Router functions:
  - `probe`: calls `wdapy.AppiumClient(url).status()` with timeout, extracts OS version, device name
  - `add`: normalizes URL, probes, saves to `RemoteDeviceManager`, returns device info
  - `list_devices`: returns `RemoteDeviceManager().list_all()`
  - `delete_device`: calls `RemoteDeviceManager().remove(serial)`

Modify `uiautodev/app.py`:
- Import `from uiautodev.router.remote_wda import router as remote_wda_router`
- `app.include_router(remote_wda_router, prefix="/api/ios/remote", tags=["remote_wda"])`

- [ ] **Step 4: Run test to verify it passes**

Run: `pytest tests/test_remote_wda_router.py -v`
Expected: PASS

---

### Task 5: Web UI Extension Script & HTML Proxy Injection

**Files:**
- Create: `uiautodev/static/remote_wda_tab.js`
- Modify: `uiautodev/router/proxy.py`
- Modify: `uiautodev/app.py`
- Test: `tests/test_proxy_injection.py`

- [ ] **Step 1: Write test for proxy HTML injection**

Create `tests/test_proxy_injection.py`:

```python
from fastapi.testclient import TestClient
from uiautodev.app import app

client = TestClient(app)


def test_static_remote_wda_script_served():
    resp = client.get("/static/remote_wda_tab.js")
    assert resp.status_code == 200
    assert "remote-wda" in resp.text


def test_proxy_html_injection():
    resp = client.get("/")
    assert resp.status_code == 200
    assert '<script src="/static/remote_wda_tab.js"></script>' in resp.text
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/test_proxy_injection.py -v`
Expected: FAIL (script not found or injection missing).

- [ ] **Step 3: Create frontend script and configure proxy injection**

Create `uiautodev/static/remote_wda_tab.js`:
- Vanilla JS component:
  - Uses `MutationObserver` to watch for tab bar rendering (`.van-tabs__nav` or `.van-tabs`).
  - Appends tab `[ 🌐 远程 WDA ]`.
  - On click, handles tab switching: hides original device list panel, reveals `#remote-wda-container`.
  - `#remote-wda-container` includes:
    - Input form: Address input (`http://10.209.28.186:8100`), Alias input, "探测并保存" button.
    - Status message / loading spinner.
    - Card grid: lists saved remote devices from `/api/ios/remote/list`.
    - Each card displays: Alias, WDA URL, Model, OS Version, [连接 / 检查控件] button (navigates to `#/ios/{serial}` or `/ios/{serial}`), and [删除] button.
  - Handles API calls to `/api/ios/remote/probe`, `/add`, `/list`, `/delete`.

Modify `uiautodev/app.py`:
- Mount static files:
```python
from fastapi.staticfiles import StaticFiles
static_dir = Path(__file__).parent / "static"
app.mount("/static", StaticFiles(directory=str(static_dir)), name="static")
```

Modify `uiautodev/router/proxy.py`:
- In `proxy_html(request: Request)`:
  - Check response content type or method.
  - If HTML is returned:
    - Read body, inject `<script src="/static/remote_wda_tab.js"></script></body>` before `</body>`.
    - Return `Response(content=modified_html, media_type="text/html", status_code=200, headers=headers)`.

- [ ] **Step 4: Run test to verify it passes**

Run: `pytest tests/test_proxy_injection.py -v`
Expected: PASS

---

### Task 6: Integration Verification & Regression Testing

**Files:**
- Test all: `tests/`

- [ ] **Step 1: Run complete pytest suite**

Run: `pytest -v`
Expected: All tests pass (including existing touch_controller, pydantic, api, android, and all new remote tests).

- [ ] **Step 2: Run lsp_diagnostics on all touched files**

Verify zero errors or warnings on:
- `uiautodev/driver/remote_storage.py`
- `uiautodev/driver/ios.py`
- `uiautodev/provider.py`
- `uiautodev/router/remote_wda.py`
- `uiautodev/router/proxy.py`
- `uiautodev/app.py`

- [ ] **Step 3: Manual / CLI smoke test**

Run: `python -m uiautodev.cli --help`
Verify `uiautodev` loads without import or syntax errors.
