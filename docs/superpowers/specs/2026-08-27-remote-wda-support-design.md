# Remote WDA Support Design Specification

- **Date**: 2026-08-27
- **Topic**: Support Remote WDA (e.g. `http://10.209.28.186:8100`) for iOS UI Hierarchy and Control Inspection
- **Status**: Approved by User

---

## 1. Overview & Objectives

### 1.1 Goal
Enable `uiautodev` to inspect iOS devices over remote WebDriverAgent (WDA) HTTP endpoints (e.g. `http://10.209.28.186:8100`), bypassing the requirement of a local USB-muxed physical iOS connection. Users can dump UI hierarchy, capture screenshots, and query element properties seamlessly through both the web inspector UI and the CLI.

### 1.2 User Flow
1. User launches the local agent: `uiauto.dev app` (which opens `http://127.0.0.1:20242` by default).
2. On the device selection homepage, a 5th tab **[ 🌐 远程 WDA ]** is present alongside Android, iOS, Harmony, and Demo.
3. User enters the remote WDA URL (e.g. `http://10.209.28.186:8100`) and an optional alias (e.g. `Lab iPhone 15 Pro`), then clicks **[ 探测并保存 ]**.
4. The system validates connectivity via `/status`, fetches device metadata (model, OS version), and persists the device locally in `~/.uiautodev/remote_devices.json`.
5. A device card appears in the list with a **[ 连接检测 ]** button and a **[ 删除 ]** button.
6. Clicking the device card navigates to `/ios/{remote_serial}`, seamlessly reusing the official Vue inspector UI for tree hierarchy dumping, screenshot rendering, and control inspection.

---

## 2. System Architecture

```
+---------------------------------------------------------------+
|                      Browser / Web UI                         |
|   (http://127.0.0.1:20242 with injected remote_wda_tab.js)   |
|   [Android] [iOS] [Harmony] [Demo] [ 🌐 远程 WDA ]            |
+------------------------------+--------------------------------+
                               | REST API
                               v
+---------------------------------------------------------------+
|                     FastAPI Backend (:20242)                  |
|                                                               |
|   Proxy Router:                                               |
|     - Intercepts index.html, injects remote_wda_tab.js        |
|     - Serves static remote_wda_tab.js script                  |
|                                                               |
|   Remote WDA Router (/api/ios/remote/...):                    |
|     - POST /probe   (probe connection to WDA URL)             |
|     - POST /add     (probe, generate ID, save)                |
|     - GET  /list    (list saved remote devices)               |
|     - DELETE /{id}  (remove saved remote device)              |
|                                                               |
|   Device Router (/api/ios/{serial}/...):                      |
|     - /hierarchy, /screenshot, /info, etc.                    |
+------------------------------+--------------------------------+
                               |
                               v
+---------------------------------------------------------------+
|                       IOSProvider                             |
|   - Aggregates USB devices (usbmux) + Remote devices (JSON)   |
|   - Resolves driver by ID:                                    |
|       * starts with 'wda-' -> IOSDriver(wda_url=...)          |
|       * otherwise          -> IOSDriver(serial=...)           |
+------------------------------+--------------------------------+
                               |
                               v
+---------------------------------------------------------------+
|                        IOSDriver                              |
|   - USB Mode:    select_device(serial) + AppiumUSBClient      |
|   - Remote Mode: AppiumClient(wda_url) + requests             |
+------------------------------+--------------------------------+
                               | HTTP
                               v
               Remote WDA (http://10.209.28.186:8100)
```

---

## 3. Detailed Component Design

### 3.1 Remote Device Identifier Scheme
To prevent collision with FastAPI path parameters (slashes `/` and colons `:` in URLs) and frontend router state:
- Each remote WDA endpoint is assigned a normalized `serial`:
  - Format: `wda-{ip}_{port}`
  - Example: `http://10.209.28.186:8100` -> `wda-10_209_28_186_8100`
- Mapping between `serial` and `wda_url` is tracked in local storage and resolvable by `IOSProvider`.

### 3.2 Web UI Extension via Injected Script
- **Asset**: `uiautodev/static/remote_wda_tab.js`
- **Injection point**: `uiautodev/router/proxy.py` intercepts requests for `/` (homepage HTML) and injects `<script src="/static/remote_wda_tab.js"></script>` before `</body>`.
- **Static mount**: `app.mount("/static", StaticFiles(directory=...), name="static")` in `uiautodev/app.py`.
- **DOM Insertion**:
  - Script listens for `DOMContentLoaded` / uses a `MutationObserver` on `.van-tabs__nav` (Vant UI tabs component in Vue bundle).
  - Dynamically inserts tab `[ 🌐 远程 WDA ]`.
  - When active, hides the original device list container and displays the Remote WDA panel.
  - The Remote WDA panel contains:
    - Input form: WDA Address (`http://...`), Alias (optional), Submit button.
    - Card grid: Displays saved remote devices, status badge (Online/Offline), Connect button (links to `#/ios/{serial}` or `/ios/{serial}` matching frontend router), and Delete button.

### 3.3 Backend Storage: `RemoteDeviceManager`
- **Location**: `uiautodev/driver/remote_storage.py`
- **Storage file**: `~/.uiautodev/remote_devices.json`
- **Schema**:
```json
{
  "version": 1,
  "devices": {
    "wda-10_209_28_186_8100": {
      "serial": "wda-10_209_28_186_8100",
      "wda_url": "http://10.209.28.186:8100",
      "alias": "Lab iPhone 15 Pro",
      "model": "iPhone 15 Pro",
      "version": "17.4",
      "created_at": "2026-08-27T10:00:00Z",
      "last_seen": "2026-08-27T10:00:00Z"
    }
  }
}
```
- **Error resilience**: Auto-creates folder if missing; handles corrupt JSON by backing up and reinitializing gracefully.

### 3.4 Driver Refactoring: `IOSDriver`
File: `uiautodev/driver/ios.py`
- **Dual initialization**:
  - `IOSDriver(serial: Optional[str] = None, wda_url: Optional[str] = None)`
  - If `wda_url` is provided (or if `serial.startswith("wda-")`):
    - Initializes in **Remote Mode**:
      - `self.device = None` (no usbmux connection required)
      - `self.wda = wdapy.AppiumClient(self.wda_url)`
      - `self.serial = serial or url_to_serial(wda_url)`
    - `_request(method, path, ...)`:
      - In Remote Mode, sends standard HTTP requests using `requests.Session()` directly to `f"{self.wda_url}{path}"` with appropriate timeout.
      - In USB Mode, preserves existing `self.device.make_http_connection(port=8100)`.
- **Common operations**:
  - `dump_hierarchy()`: Uses `self.wda.sourcetree()` -> parses XML with `parse_xml_element()` (identical in both modes).
  - `screenshot()`: Uses `self.wda.screenshot()` -> returns PIL Image (identical in both modes).
  - `window_size()`, `tap()`, `status()`, `home()`: Fully compatible with `wdapy.AppiumClient`.

### 3.5 Provider Refactoring: `IOSProvider`
File: `uiautodev/provider.py`
- `list_devices()`:
  - Fetches physical USB devices via `usbmux.list_devices()`.
  - Reads saved remote devices from `RemoteDeviceManager.list_all()`.
  - Combines both lists into `DeviceInfo` objects (`platform="ios"`, `remote=True/False`).
- `get_device_driver(serial: str)`:
  - Checks if `serial.startswith("wda-")` or exists in `RemoteDeviceManager`:
    - Retrieves `wda_url` and returns `IOSDriver(serial=serial, wda_url=wda_url)`.
  - Otherwise, returns `IOSDriver(serial=serial)` for USB mode.

### 3.6 API Contracts
New router: `uiautodev/router/remote_wda.py` mounted at `/api/ios/remote`
1. **Probe endpoint**:
   - `POST /api/ios/remote/probe`
   - Request: `{"url": "http://10.209.28.186:8100"}`
   - Response: `{"success": true, "status": {...}, "model": "iPhone 15 Pro", "version": "17.4"}`
2. **Add endpoint**:
   - `POST /api/ios/remote/add`
   - Request: `{"url": "http://10.209.28.186:8100", "alias": "Lab iPhone"}`
   - Response: `{"success": true, "device": {"serial": "wda-10_209_28_186_8100", ...}}`
3. **List endpoint**:
   - `GET /api/ios/remote/list`
   - Response: `[{"serial": "wda-10_209_28_186_8100", "wda_url": "...", "alias": "...", ...}]`
4. **Delete endpoint**:
   - `DELETE /api/ios/remote/{serial}`
   - Response: `{"success": true}`

---

## 4. Error Handling & Edge Cases

1. **WDA Network Unreachable / Timeout**:
   - 5-second connection/read timeout on `/status` probes.
   - User-friendly error message: "无法连接到 WDA (http://...)，请检查手机 WDA 服务是否启动且网络互通".
2. **Trailing Slashes in URLs**:
   - Input `http://10.209.28.186:8100/` automatically normalized to `http://10.209.28.186:8100`.
3. **Duplicate WDA Addition**:
   - Adding an existing URL updates the alias and refreshes metadata without throwing an error.
4. **Missing or Corrupt Storage File**:
   - Atomic file writes using a temporary file.
   - If corrupted, logs warning, backs up to `remote_devices.json.bak`, and resets with an empty record.

---

## 5. Testing Plan

1. **Unit Tests**:
   - `tests/test_remote_storage.py`: Storage CRUD, file creation, corruption recovery.
   - `tests/test_ios_driver_remote.py`: Mock WDA HTTP server (`/status`, `/source`, `/screenshot`), verifying `dump_hierarchy()` and `screenshot()` with `IOSDriver(wda_url=...)`.
   - `tests/test_ios_provider.py`: Verify aggregation of USB and remote devices, and correct driver instantiation.
   - `tests/test_remote_router.py`: FastAPI `TestClient` tests for `/api/ios/remote/*` endpoints.
2. **Integration Verification**:
   - Start `uiauto.dev` server locally.
   - Probe remote mock / real WDA endpoint.
   - Inspect web injection: verify `remote_wda_tab.js` is loaded and rendered.
   - Run full regression suite (`pytest`).
