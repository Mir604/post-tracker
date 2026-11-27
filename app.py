import os
import tempfile
from datetime import datetime
from pathlib import Path
from typing import Any, Optional

from fastapi import BackgroundTasks, FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from starlette.background import BackgroundTask

from controller import PostTrackerController

app = FastAPI(title="Post Tracker API", version="1.0")
controller = PostTrackerController()


@app.middleware("http")
async def disable_frontend_cache(request, call_next):
    response = await call_next(request)
    if not request.url.path.startswith("/api/"):
        response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
        response.headers["Pragma"] = "no-cache"
        response.headers["Expires"] = "0"
    return response


class AddSourceRequest(BaseModel):
    url_or_name: str
    platform: str = "patreon"
    credential: Optional[str] = None
    auth_cookie: Optional[str] = None


class UpdateCredentialRequest(BaseModel):
    credential: Optional[str] = None
    auth_cookie: Optional[str] = None


class SearchRequest(BaseModel):
    query: Optional[str] = None
    source_id: Optional[str] = None
    platform: Optional[str] = None
    status: Optional[str] = None
    start_date: Optional[str] = None
    end_date: Optional[str] = None
    limit: int = 50
    offset: int = 0


class ItemStateRequest(BaseModel):
    is_read: Optional[bool] = None
    is_later: Optional[bool] = None


class ConfigSourceRequest(BaseModel):
    sync_mode: str = "fast"
    custom_delay_min: float = 1.0
    custom_delay_max: float = 3.0
    custom_max_pages: int = 5
    download_path: Optional[str] = None
    credential: Optional[str] = None


class SettingRequest(BaseModel):
    key: str
    value: str


class PlatformCredentialRequest(BaseModel):
    credential: Optional[str] = None
    auth_cookie: Optional[str] = None
    auth_type: Optional[str] = None


class ProxySettingsRequest(BaseModel):
    enabled: bool = False
    url: Optional[str] = ""
    scope: str = "all"


class FolderRequest(BaseModel):
    name: str


def _credential_from(req: Any) -> Optional[str]:
    return req.credential if req.credential is not None else req.auth_cookie


# --- Source APIs ---
@app.get("/api/sources")
def list_sources():
    return {"status": "success", "data": controller.list_sources()}


@app.post("/api/sources")
def add_source(req: AddSourceRequest):
    try:
        source_info = controller.add_source(req.url_or_name, req.platform, _credential_from(req))
        return {"status": "success", "data": source_info}
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.put("/api/sources/{source_id}/credential")
def update_source_credential(source_id: str, req: UpdateCredentialRequest):
    credential = _credential_from(req)
    if credential is None:
        raise HTTPException(status_code=400, detail="No credential provided")
    if not controller.update_source_credential(source_id, credential):
        raise HTTPException(status_code=404, detail="Source not found")
    return {"status": "success"}


@app.put("/api/sources/{source_id}/config")
def update_source_config(source_id: str, req: ConfigSourceRequest):
    # Support both Pydantic versions allowed by requirements.txt.
    fields = req.model_dump(exclude_unset=True) if hasattr(req, "model_dump") else req.dict(exclude_unset=True)
    if not controller.update_source_config(source_id, fields):
        raise HTTPException(status_code=404, detail="Source not found")
    return {"status": "success"}


@app.delete("/api/sources/{source_id}")
def delete_source(source_id: str):
    if not controller.delete_source(source_id):
        raise HTTPException(status_code=404, detail="Source not found")
    return {"status": "success"}


@app.get("/api/platform-credentials")
def list_platform_credentials():
    return {"status": "success", "data": controller.list_platform_credentials()}


@app.get("/api/platform-credentials/{platform}")
def get_platform_credential(platform: str):
    credential = controller.get_platform_credential(platform)
    if credential is None:
        raise HTTPException(status_code=404, detail="Platform credential not supported")
    return {"status": "success", "data": credential}


@app.put("/api/platform-credentials/{platform}")
def update_platform_credential(platform: str, req: PlatformCredentialRequest):
    credential_value = _credential_from(req)
    if credential_value is None:
        raise HTTPException(status_code=400, detail="No credential provided")
    credential = controller.update_platform_credential(platform, credential_value, req.auth_type)
    if credential is None:
        raise HTTPException(status_code=404, detail="Platform credential not supported")
    return {"status": "success", "data": credential}


@app.delete("/api/platform-credentials/{platform}")
def delete_platform_credential(platform: str):
    if not controller.delete_platform_credential(platform):
        raise HTTPException(status_code=404, detail="Platform credential not supported")
    return {"status": "success"}


@app.get("/api/sources/{source_id}/sync-history")
def list_source_sync_history(source_id: str, limit: int = 50):
    history = controller.list_source_sync_history(source_id, limit=limit)
    if history is None:
        raise HTTPException(status_code=404, detail="Source not found")
    return {"status": "success", "data": history}


@app.post("/api/sync")
def sync_items(source_id: Optional[str] = None):
    if source_id:
        if not controller.get_source(source_id):
            raise HTTPException(status_code=404, detail=f"Source {source_id} not found")
        results = controller.sync_items(source_id)
        return {"status": "success", "data": results}

    result = controller.sync_all()
    return {
        "status": "success",
        "message": result.get("message"),
        "task_id": result.get("task_id"),
        "data": result.get("results", {}),
    }


@app.get("/api/tasks")
def list_tasks(limit: int = 50):
    return {"status": "success", "data": controller.list_tasks(limit=limit)}


@app.get("/api/tasks/{task_id}")
def get_task(task_id: str):
    task = controller.get_task(task_id)
    if task is None:
        raise HTTPException(status_code=404, detail="Task not found")
    return {"status": "success", "data": task}


@app.post("/api/items/search")
def search_items(req: SearchRequest):
    try:
        result = controller.search_items(
            query_str=req.query,
            source_id=req.source_id,
            platform=req.platform,
            status=req.status,
            start_date=req.start_date,
            end_date=req.end_date,
            limit=req.limit,
            offset=req.offset,
        )
        return {"status": "success", "data": result["data"], "total": result["total"]}
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.get("/api/items/{item_id}")
def get_item_detail(item_id: str):
    result = controller.get_item_detail(item_id)
    if result is None:
        raise HTTPException(status_code=404, detail="Item not found")
    return result


@app.patch("/api/items/{item_id}/state")
def update_item_state(item_id: str, req: ItemStateRequest):
    fields = req.__fields_set__
    if not fields:
        raise HTTPException(status_code=400, detail="No state fields provided")
    result = controller.set_item_state(
        item_id,
        is_read=req.is_read if "is_read" in fields else None,
        is_later=req.is_later if "is_later" in fields else None,
    )
    if result is None:
        raise HTTPException(status_code=404, detail="Item not found")
    return result


@app.delete("/api/items/{item_id}/favorites")
def remove_item_from_all_folders(item_id: str):
    if not controller.remove_item_from_all_folders(item_id):
        raise HTTPException(status_code=404, detail="Item not found")
    return {"status": "success"}


@app.post("/api/items/{item_id}/download")
def download_item(item_id: str, background_tasks: BackgroundTasks):
    try:
        result = controller.download_item(item_id)
        if result.get("status") == "error":
            raise HTTPException(status_code=404, detail=result.get("msg"))
        background_tasks.add_task(controller.run_download_task, result["task_id"], item_id)
        return result
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


# --- Settings and folders ---
@app.get("/api/settings/{key}")
def get_setting(key: str):
    return {"status": "success", "data": {"key": key, "value": controller.get_setting(key)}}


@app.post("/api/settings")
def set_setting(req: SettingRequest):
    controller.set_setting(req.key, req.value)
    return {"status": "success"}


@app.get("/api/proxy-settings")
def get_proxy_settings():
    return {"status": "success", "data": controller.get_proxy_settings()}


@app.post("/api/proxy-settings")
def update_proxy_settings(req: ProxySettingsRequest):
    try:
        settings = controller.update_proxy_settings(req.enabled, req.url or "", req.scope)
        return {"status": "success", "data": settings}
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.get("/api/database/export")
def export_database():
    timestamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    filename = f"post-tracker-backup-{timestamp}.db"
    with tempfile.NamedTemporaryFile(prefix="post-tracker-backup-", suffix=".db", delete=False) as temp:
        backup_path = Path(temp.name)
    try:
        controller.export_database(str(backup_path))
    except Exception:
        backup_path.unlink(missing_ok=True)
        raise
    return FileResponse(
        backup_path,
        media_type="application/octet-stream",
        filename=filename,
        background=BackgroundTask(backup_path.unlink, missing_ok=True),
    )


@app.get("/api/folders")
def get_folders():
    return {"status": "success", "data": controller.get_folders()}


@app.post("/api/folders")
def create_folder(req: FolderRequest):
    try:
        folder_id = controller.create_folder(req.name)
        return {"status": "success", "data": {"id": folder_id}}
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.delete("/api/folders/{folder_id}")
def delete_folder(folder_id: int):
    controller.delete_folder(folder_id)
    return {"status": "success"}


@app.get("/api/folders/{folder_id}/items")
def get_folder_items(folder_id: int):
    return {"status": "success", "data": controller.get_folder_items(folder_id)}


@app.post("/api/folders/{folder_id}/items/{item_id}")
def add_item_to_folder(folder_id: int, item_id: str):
    try:
        controller.add_item_to_folder(folder_id, item_id)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return {"status": "success"}


@app.delete("/api/folders/{folder_id}/items/{item_id}")
def remove_item_from_folder(folder_id: int, item_id: str):
    controller.remove_item_from_folder(folder_id, item_id)
    return {"status": "success"}


frontend_dir = os.path.join(os.path.dirname(__file__), "frontend")
if not os.path.exists(frontend_dir):
    os.makedirs(frontend_dir)

app.mount("/", StaticFiles(directory=frontend_dir, html=True), name="frontend")
