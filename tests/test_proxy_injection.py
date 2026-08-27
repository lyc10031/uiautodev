import asyncio
from unittest.mock import AsyncMock, patch

import httpx
from fastapi import Request
from fastapi.responses import Response
from fastapi.testclient import TestClient

from uiautodev.app import app
from uiautodev.router import proxy


client = TestClient(app)


def test_static_remote_wda_script_served():
    response = client.get("/static/remote_wda_tab.js")

    assert response.status_code == 200
    assert "remote-wda" in response.text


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
