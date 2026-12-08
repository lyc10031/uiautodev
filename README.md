# uiautodev
[![codecov](https://codecov.io/gh/codeskyblue/appinspector/graph/badge.svg?token=aLTg4VOyQH)](https://codecov.io/gh/codeskyblue/appinspector)
[![PyPI version](https://badge.fury.io/py/uiautodev.svg)](https://badge.fury.io/py/uiautodev)

https://uiauto.dev

> ~~In China visit: https://uiauto.devsleep.com~~

UI Inspector for Android, iOS and Harmony help inspector element properties, and auto generate XPath, script.

# Install
```bash
pip install uiautodev

# or with Harmony support
pip install "uiautodev[harmony]"
# ref
# https://developer.huawei.com/consumer/cn/doc/harmonyos-guides/hypium-python-guidelines
```

# Usage
```bash
Usage: uiauto.dev [OPTIONS] COMMAND [ARGS]...

Options:
  -v, --verbose  verbose mode
  -h, --help     Show this message and exit.

Commands:
  server       start uiauto.dev local server [Default]
  android      COMMAND: tap, tapElement, installApp, currentApp,...
  ios          COMMAND: tap, tapElement, installApp, currentApp,...
  self-update  Update uiautodev to latest version
  version      Print version
  shutdown     Shutdown server
```

```bash
# run local server and open browser
uiauto.dev
```

## Remote iOS via WebDriverAgent

`uiautodev` can inspect an iOS device through a remote WebDriverAgent (WDA)
HTTP endpoint, without connecting the device to this computer over USB.

### Requirements

- WebDriverAgent is running on the iOS device.
- The computer can reach the device's WDA address, for example
  `http://10.209.28.186:8100`.
- Start `uiautodev` on its default port, `20242`. The inspector uses this port
  when detecting the local client.

```bash
uiauto.dev server --port 20242
```

Open <http://127.0.0.1:20242>, select **🌐 远程 WDA**, enter the WDA address
and an optional alias, then click **探测并保存**. A successful probe adds a
device card with its model and iOS version. Click **检查控件** to open the normal
iOS inspector.

Remote device configurations are persisted in:

```text
~/.uiautodev/remote_devices.json
```

You can verify connectivity through the API before using the web interface:

```bash
curl -X POST http://127.0.0.1:20242/api/ios/remote/probe \
  -H 'Content-Type: application/json' \
  -d '{"url":"http://10.209.28.186:8100"}'
```

A successful response resembles:

```json
{
  "success": true,
  "url": "http://10.209.28.186:8100",
  "serial": "wda-10_209_28_186_8100",
  "model": "iphone",
  "version": "26.1"
}
```

# Environment

```sh
# Default driver is uiautomator2
# Set the environment variable below to switch to adb driver
export UIAUTODEV_USE_ADB_DRIVER=1
```

# Web UI

The inspector frontend is bundled in the Python package and served locally. It
does not require an internet connection.

```sh
uiautodev server --port 20242
```

To use the hosted frontend instead, opt in explicitly:

```sh
uiautodev server --remote-ui --server-url https://web.uiauto.dev
```

The hosted frontend can be cached after one online visit for later offline use:

```sh
uiautodev server --remote-ui --offline
```

# DEVELOP

see [DEVELOP.md](DEVELOP.md)

# Links
- https://app.tangoapp.dev/ 基于webadb的手机远程控制项目
- https://docs.tangoapp.dev/scrcpy/video/web-codecs/ H264解码器

# LICENSE
[MIT](LICENSE)
