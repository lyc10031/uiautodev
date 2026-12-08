import asyncio
import hashlib
import json
import logging
from pathlib import Path
from typing import Optional

import httpx
import websockets
from fastapi import APIRouter, HTTPException, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, Response, StreamingResponse
from starlette.background import BackgroundTask

logger = logging.getLogger(__name__)
router = APIRouter()
cache_dir = Path("./cache")
base_url = 'https://web.uiauto.dev'
_resolved_base_url: Optional[str] = None
REMOTE_WDA_SCRIPT = '<script src="/static/remote_wda_tab.js?v=5"></script>'
LOCAL_UI_CLEANUP_SCRIPT = '<script src="/static/local_ui_cleanup.js?v=1"></script>'
LOCAL_UI_SCRIPTS = REMOTE_WDA_SCRIPT + LOCAL_UI_CLEANUP_SCRIPT
WEBUI_DIR = (Path(__file__).resolve().parent.parent / "webui").resolve()
use_local_ui = True
LOCAL_ASSET_MEDIA_TYPES = {
    ".css": "text/css",
    ".eot": "application/vnd.ms-fontobject",
    ".ico": "image/x-icon",
    ".js": "text/javascript",
    ".svg": "image/svg+xml",
    ".ttf": "font/ttf",
    ".webp": "image/webp",
    ".woff": "font/woff",
    ".woff2": "font/woff2",
}


def local_webui_file(path: str) -> Optional[Path]:
    candidate = (WEBUI_DIR / path.lstrip("/")).resolve()
    try:
        candidate.relative_to(WEBUI_DIR)
    except ValueError:
        return None
    return candidate if candidate.is_file() else None


async def resolve_base_url() -> str:
    """Resolve redirects once so asset paths use the final upstream origin."""
    global _resolved_base_url
    if _resolved_base_url is None:
        async with httpx.AsyncClient(
            timeout=httpx.Timeout(30.0), follow_redirects=True
        ) as client:
            response = await client.get(base_url)
        final_url = response.url.copy_with(path="/", query=None, fragment=None)
        _resolved_base_url = str(final_url).rstrip("/")
    return _resolved_base_url


async def inject_script(response: Response, script: str) -> Response:
    content_type = response.headers.get("content-type", "").lower()
    if "text/html" not in content_type:
        return response

    if hasattr(response, "body"):
        body = response.body
    else:
        body = b"".join([chunk async for chunk in response.body_iterator])
        if response.background is not None:
            await response.background()

    encoding = getattr(response, "charset", None) or "utf-8"
    html = body.decode(encoding, errors="replace")
    if script not in html:
        if "</body>" in html:
            html = html.replace("</body>", f"{script}</body>", 1)
        else:
            html = f"{html}{script}"

    headers = {
        key: value
        for key, value in response.headers.items()
        if key.lower() not in {"content-length", "content-encoding"}
    }
    return Response(
        content=html,
        status_code=response.status_code,
        headers=headers,
        media_type="text/html",
    )


async def inject_remote_wda_script(response: Response) -> Response:
    """Inject the remote WDA extension into proxied HTML responses."""
    return await inject_script(response, REMOTE_WDA_SCRIPT)

@router.get("/")
@router.get("/android/{path:path}")
@router.get("/ios/{path:path}")
@router.get("/demo/{path:path}")
@router.get("/harmony/{path:path}")
async def proxy_html(request: Request):
    if use_local_ui:
        index_file = WEBUI_DIR / "index.html"
        if index_file.is_file():
            response = Response(content=index_file.read_bytes(), media_type="text/html")
            response.headers["Cache-Control"] = "no-store"
            return await inject_script(response, LOCAL_UI_SCRIPTS)

    cache = HTTPCache(cache_dir, base_url, key='homepage')
    response = await cache.proxy_request(request, update_cache=True)
    return await inject_remote_wda_script(response)

@router.get("/assets/{path:path}")
@router.get('/favicon.ico')
async def proxy_assets(request: Request, path: str = ""):
    if use_local_ui:
        local_file = local_webui_file(request.url.path)
        if local_file is None:
            raise HTTPException(status_code=404, detail="Not Found")
        media_type = LOCAL_ASSET_MEDIA_TYPES.get(local_file.suffix.lower())
        return FileResponse(local_file, media_type=media_type)

    upstream_base_url = await resolve_base_url()
    target_url = f"{upstream_base_url}{request.url.path}"
    cache = HTTPCache(cache_dir, target_url)
    return await cache.proxy_request(request)


class HTTPCache:
    def __init__(self, cache_dir: Path, target_url: str, key: Optional[str] = None):
        self.cache_dir = cache_dir
        self.target_url = target_url
        self.key = key or hashlib.md5(target_url.encode()).hexdigest()
        self.file_body = self.cache_dir / 'http' / (self.key + ".body")
        self.file_headers = self.file_body.with_suffix(".headers")

    async def proxy_request(self, request: Request, update_cache: bool = False):
        response = await self.get_cached_response(request)
        if not response:
            response = await self.proxy_and_save_response(request)
            return response
        if update_cache:
            # async update cache in background
            asyncio.create_task(self.update_cache(request))
        return response

    async def get_cached_response(self, request: Request):
        if request.method == 'GET' and self.file_body.exists():
            logger.info(f"Cache hit: {self.file_body}")
            headers = {}
            if self.file_headers.exists():
                with self.file_headers.open('rb') as f:
                    headers = json.load(f)
            body_fd = self.file_body.open("rb")
            return StreamingResponse(
                content=body_fd,
                status_code=200,
                headers=headers,
                background=BackgroundTask(body_fd.close)
            )
        return None

    async def update_cache(self, request: Request):
        try:
            await self.proxy_and_save_response(request)
        except Exception as e:
            logger.error("Update cache failed")

    async def proxy_and_save_response(self, request: Request) -> Response:
        logger.debug(f"Proxying request... {request.url.path}")
        response = await proxy_http(request, self.target_url)
        # save response to cache
        if request.method == "GET" and response.status_code == 200 and self.cache_dir.exists():
            self.file_body.parent.mkdir(parents=True, exist_ok=True)
            with self.file_body.open("wb") as f:
                f.write(response.body)
            with self.file_headers.open("w", encoding="utf-8") as f:
                headers = response.headers
                headers['cache-status'] = 'HIT'
                json.dump(dict(headers), f, indent=2, ensure_ascii=False)
        return response


# WebSocket 转发
@router.websocket("/proxy/ws/{target_url:path}")
async def proxy_ws(websocket: WebSocket, target_url: str):
    await websocket.accept()
    logger.info(f"WebSocket target_url: {target_url}")

    try:
        async with websockets.connect(target_url) as target_ws:
            async def from_client():
                while True:
                    msg = await websocket.receive_text()
                    await target_ws.send(msg)

            async def from_server():
                while True:
                    msg = await target_ws.recv()
                    if isinstance(msg, bytes):
                        await websocket.send_bytes(msg)
                    elif isinstance(msg, str):
                        await websocket.send_text(msg)
                    else:
                        raise RuntimeError("Unknown message type", msg)

            await asyncio.gather(from_client(), from_server())

    except WebSocketDisconnect:
        pass
    except Exception as e:
        logger.error(f"WS Error: {e}")
        await websocket.close()

# ref: https://stackoverflow.com/questions/74555102/how-to-forward-fastapi-requests-to-another-server
def make_reverse_proxy(base_url: str, strip_prefix: str = ""):
    async def _reverse_proxy(request: Request):
        client = httpx.AsyncClient(base_url=base_url)
        client.timeout = httpx.Timeout(30.0, read=300.0)
        path = request.url.path
        if strip_prefix and path.startswith(strip_prefix):
            path = path[len(strip_prefix):]
        target_url = httpx.URL(
            path=path, query=request.url.query.encode("utf-8")
        )
        exclude_headers = [b"host", b"connection", b"accept-encoding"]
        headers = [(k, v) for k, v in request.headers.raw if k not in exclude_headers]
        headers.append((b'accept-encoding', b''))
        
        req = client.build_request(
            request.method, target_url, headers=headers, content=request.stream()
        )
        r = await client.send(req, stream=True)#, follow_redirects=True)
        
        response_headers = {
            k: v for k, v in r.headers.items()
            if k.lower() not in {"transfer-encoding", "connection", "content-length"}
        }
        async def gen_content():
            async for chunk in r.aiter_bytes(chunk_size=40960):
                yield chunk
        
        async def aclose():
            await client.aclose()
        
        return StreamingResponse(
            content=gen_content(),
            status_code=r.status_code,
            headers=response_headers,
            background=BackgroundTask(aclose),
        )

    return _reverse_proxy


async def proxy_http(request: Request, target_url: str):
    logger.info(f"HTTP target_url: {target_url}")

    async with httpx.AsyncClient(
        timeout=httpx.Timeout(30.0), follow_redirects=True
    ) as client:
        body = await request.body() if request.method in {"POST", "PUT", "PATCH", "DELETE"} else None
        headers = {k: v for k, v in request.headers.items() if k.lower() not in {"host", "x-target-url"}}
        headers['accept-encoding'] = ''  # disable gzip
        resp = await client.request(
            request.method,
            target_url,
            content=body,
            headers=headers,
        )
        return Response(content=resp.content, status_code=resp.status_code, headers=dict(resp.headers))
