from typing import Any, Dict, List, Optional, Tuple

import wdapy
from fastapi import APIRouter
from pydantic import BaseModel
from wdapy._proto import GET

from uiautodev.driver.remote_storage import (
    RemoteDeviceInfo,
    RemoteDeviceManager,
    normalize_url,
    url_to_serial,
)


router = APIRouter()
remote_wda_router = router


class RemoteURLRequest(BaseModel):
    url: str


class AddRemoteDeviceRequest(RemoteURLRequest):
    alias: Optional[str] = None


class ProbeSuccessResponse(BaseModel):
    success: bool = True
    url: str
    serial: str
    model: Optional[str] = None
    version: Optional[str] = None


class ProbeFailureResponse(BaseModel):
    success: bool = False
    message: str


class AddRemoteDeviceResponse(BaseModel):
    success: bool = True
    device: RemoteDeviceInfo


class OperationFailureResponse(BaseModel):
    success: bool = False
    message: str


def _value(source: Any, key: str, default: Any = None) -> Any:
    if isinstance(source, dict):
        return source.get(key, default)
    return getattr(source, key, default)


def _extract_metadata(status: Any) -> Tuple[Optional[str], Optional[str]]:
    value = _value(status, "value", status)
    os_info = _value(value, "os", {})
    build = _value(value, "build", {})
    version = (
        _value(os_info, "version")
        or _value(value, "version")
        or _value(build, "version")
    )
    model = (
        _value(value, "deviceName")
        or _value(value, "device")
        or _value(value, "model")
        or _value(status, "deviceName")
        or _value(status, "device")
        or _value(status, "model")
    )
    return version, model


def _probe_url(url: str) -> ProbeSuccessResponse:
    normalized_url = normalize_url(url)
    client = wdapy.AppiumClient(normalized_url)
    client.request_timeout = 5
    try:
        status = client.request(GET, "/status")
    except TimeoutError as error:
        raise TimeoutError("请求超时") from error
    version, model = _extract_metadata(status)
    return ProbeSuccessResponse(
        url=normalized_url,
        serial=url_to_serial(normalized_url),
        model=model,
        version=version,
    )


@router.post("/probe", response_model=Any)
def probe(request: RemoteURLRequest) -> Dict[str, Any]:
    try:
        return _probe_url(request.url).model_dump()
    except Exception as error:
        return ProbeFailureResponse(message=f"无法连接到 WDA: {error}").model_dump()


@router.post("/add", response_model=Any)
def add(request: AddRemoteDeviceRequest) -> Dict[str, Any]:
    normalized_url = normalize_url(request.url)
    serial = url_to_serial(normalized_url)
    model = None
    version = None
    try:
        result = _probe_url(normalized_url)
        model = result.model
        version = result.version
    except Exception:
        pass

    device = RemoteDeviceInfo(
        serial=serial,
        wda_url=normalized_url,
        alias=request.alias,
        model=model,
        version=version,
    )
    RemoteDeviceManager().save(device)
    return AddRemoteDeviceResponse(device=device).model_dump()


@router.get("/list", response_model=List[RemoteDeviceInfo])
def list_devices() -> List[RemoteDeviceInfo]:
    return RemoteDeviceManager().list_all()


@router.delete("/{serial}", response_model=Any)
def delete(serial: str) -> Dict[str, Any]:
    if RemoteDeviceManager().remove(serial):
        return {"success": True, "serial": serial}
    return OperationFailureResponse(message=f"未找到设备: {serial}").model_dump()
