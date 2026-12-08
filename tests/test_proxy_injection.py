import asyncio
from unittest.mock import AsyncMock, patch

import httpx
import pytest
from fastapi import Request
from fastapi.responses import Response
from fastapi.testclient import TestClient

from uiautodev.app import app
from uiautodev.router import proxy


client = TestClient(app)


@pytest.fixture(autouse=True)
def force_remote_ui(monkeypatch):
    monkeypatch.setattr(proxy, "use_local_ui", False)
    monkeypatch.setattr(proxy, "_resolved_base_url", None, raising=False)


def test_local_ui_serves_bundled_index(monkeypatch):
    monkeypatch.setattr(proxy, "use_local_ui", True)

    with patch(
        "uiautodev.router.proxy.HTTPCache.proxy_request",
        new=AsyncMock(),
    ) as proxy_request:
        response = client.get("/android/10.209.201.151:5555")

    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    assert "<title>UIAuto.DEV</title>" in response.text
    assert 'src="/assets/index-b593d606.js"' in response.text
    assert '<script src="/static/remote_wda_tab.js?v=5"></script>' in response.text
    assert '<script src="/static/local_ui_cleanup.js?v=1"></script>' in response.text
    proxy_request.assert_not_called()


def test_bundled_ui_has_no_remote_frontend_dependencies():
    index = (proxy.WEBUI_DIR / "index.html").read_text()
    javascript = (proxy.WEBUI_DIR / "assets/index-b593d606.js").read_text()
    stylesheet = (proxy.WEBUI_DIR / "assets/index-c1d7a6f2.css").read_text()

    for content in (index, javascript, stylesheet):
        assert "web.uiauto.dev" not in content
        assert "api.uiauto.dev" not in content
        assert "hm.baidu.com" not in content


def test_local_ui_serves_bundled_assets(monkeypatch):
    monkeypatch.setattr(proxy, "use_local_ui", True)

    js = client.get("/assets/index-b593d606.js")
    font = client.get("/assets/Inter-roman.var-17fe38ab.woff2")
    favicon = client.get("/favicon.ico")

    assert js.status_code == 200
    assert js.headers["content-type"].startswith("text/javascript")
    assert len(js.content) == (proxy.WEBUI_DIR / "assets/index-b593d606.js").stat().st_size
    assert font.status_code == 200
    assert font.headers["content-type"] == "font/woff2"
    assert favicon.status_code == 200
    assert favicon.headers["content-type"] == "image/x-icon"


def test_local_ui_missing_asset_does_not_proxy(monkeypatch):
    monkeypatch.setattr(proxy, "use_local_ui", True)

    with patch(
        "uiautodev.router.proxy.HTTPCache.proxy_request",
        new=AsyncMock(),
    ) as proxy_request:
        response = client.get("/assets/missing.js")

    assert response.status_code == 404
    proxy_request.assert_not_called()


def test_static_remote_wda_script_served():
    response = client.get("/static/remote_wda_tab.js")

    assert response.status_code == 200
    assert "remote-wda" in response.text


def test_static_local_ui_cleanup_script_served():
    response = client.get("/static/local_ui_cleanup.js")

    assert response.status_code == 200
    assert ".p-menubar-end" in response.text
    assert "desktop.uiauto.dev" in response.text
    assert "github.com/codeskyblue/uiautodev" in response.text


def test_proxy_injects_remote_wda_script_before_body_end():
    upstream = Response(
        content="<html><body><main>Inspector</main></body></html>",
        media_type="text/html",
        headers={"x-upstream": "uiauto.dev"},
    )

    with patch(
        "uiautodev.router.proxy.HTTPCache.proxy_request",
        new=AsyncMock(return_value=upstream),
    ):
        response = client.get("/")

    assert response.status_code == 200
    assert '<script src="/static/remote_wda_tab.js?v=5"></script></body>' in response.text
    assert "local_ui_cleanup.js" not in response.text
    assert response.headers["x-upstream"] == "uiauto.dev"


def test_proxy_does_not_inject_non_html_response():
    upstream = Response(content='{"ready":true}', media_type="application/json")

    with patch(
        "uiautodev.router.proxy.HTTPCache.proxy_request",
        new=AsyncMock(return_value=upstream),
    ):
        response = client.get("/")

    assert response.text == '{"ready":true}'
    assert "remote_wda_tab.js" not in response.text


def test_proxy_http_client_follows_upstream_redirects(monkeypatch):
    captured = {}

    class FakeClient:
        def __init__(self, **kwargs):
            captured.update(kwargs)

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return None

        async def request(self, *args, **kwargs):
            return httpx.Response(
                200,
                content=b"<html></html>",
                headers={"content-type": "text/html"},
            )

    monkeypatch.setattr(proxy.httpx, "AsyncClient", FakeClient)
    request = Request(
        {
            "type": "http",
            "method": "GET",
            "path": "/",
            "headers": [],
            "query_string": b"",
            "scheme": "http",
            "server": ("testserver", 80),
            "client": ("testclient", 50000),
        }
    )

    response = asyncio.run(proxy.proxy_http(request, "https://uiauto.dev"))

    assert response.status_code == 200
    assert captured["follow_redirects"] is True


def test_resolve_base_url_uses_redirect_destination_origin(monkeypatch):
    class FakeClient:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return None

        async def get(self, url):
            return httpx.Response(
                200,
                request=httpx.Request("GET", "https://uiauto2.devsleep.com/"),
                content=b"<html></html>",
            )

    monkeypatch.setattr(proxy.httpx, "AsyncClient", lambda **kwargs: FakeClient())
    monkeypatch.setattr(proxy, "_resolved_base_url", None, raising=False)

    resolved = asyncio.run(proxy.resolve_base_url())

    assert resolved == "https://uiauto2.devsleep.com"
