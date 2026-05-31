import os
from datetime import datetime
from typing import Any, Dict, List, Optional
from urllib.parse import urlparse

from adapters.patreon import PatreonAdapter
from adapters.rss import RSSAdapter
from adapters.youtube import YouTubeAdapter
from adapters.github import GitHubAdapter
from db import Database


DEFAULT_DOWNLOAD_ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "downloads")
PROXY_SCOPES = {"all", "sync", "download"}
PROXY_SCHEMES = {"http", "https", "socks5"}
PLATFORM_CREDENTIAL_DEFINITIONS = [
    {
        "platform": "patreon",
        "label": "Patreon",
        "auth_type": "cookie",
        "credential_label": "Cookie / Token",
        "description": "用于 Patreon 内容源的默认访问凭据。",
    }
]


class PostTrackerController:
    """Source/Item business controller."""

    def __init__(self, db_path="data.db"):
        self.db = Database(db_path)
        self.adapters = {
            "patreon": PatreonAdapter(),
            # RSS is registered as a first-class source adapter. It uses the same
            # Source/Item flow as Patreon and does not add any separate UI path.
            "rss": RSSAdapter(),
            "youtube": YouTubeAdapter(),
            "github": GitHubAdapter(),
        }

    # --- Sources ---
    def add_source(self, source_input: str, platform: str = "patreon", credential: Optional[str] = None) -> Dict[str, Any]:
        platform = platform.lower()
        if platform not in self.adapters:
            raise ValueError(f"暂不支持平台: {platform}")

        adapter = self.adapters[platform]
        source_info = adapter.get_source_info(
            source_input,
            credential=credential,
            proxy_url=self.get_proxy_url_for_scope("sync"),
        )

        self.db.add_source(
            source_id=source_info["id"],
            platform=source_info["platform"],
            source_type=source_info.get("source_type", "profile"),
            name=source_info["name"],
            url=source_info["url"],
            feed_url=source_info.get("feed_url"),
            adapter_key=source_info.get("adapter_key", source_info["platform"]),
        )
        if credential:
            self.db.upsert_source_cookie_account(source_info["id"], source_info["platform"], credential)
        return self.db.get_source(source_info["id"]) or source_info

    def list_sources(self) -> List[Dict[str, Any]]:
        return self.db.get_sources()

    def get_source(self, source_id: str) -> Optional[Dict[str, Any]]:
        return self.db.get_source(source_id)

    def delete_source(self, source_id: str) -> bool:
        source = self.db.get_source(source_id)
        if not source:
            return False
        self.db.delete_source(source_id)
        return True

    def update_source_credential(self, source_id: str, credential: str) -> bool:
        source = self.db.get_source(source_id)
        if not source:
            return False
        self.db.upsert_source_cookie_account(source_id, source["platform"], credential)
        return True

    def update_source_config(self, source_id: str, config: dict) -> bool:
        source = self.db.get_source(source_id)
        if not source:
            return False
        self.db.update_source_config(source_id, config)
        return True

    # --- Platform credentials ---
    def list_platform_credentials(self) -> List[dict]:
        results = []
        for definition in PLATFORM_CREDENTIAL_DEFINITIONS:
            credential = self.db.get_platform_credential(definition["platform"])
            results.append({
                **definition,
                "configured": bool(credential and credential.get("credential_value")),
                "updated_at": credential.get("updated_at") if credential else None,
            })
        return results

    def get_platform_credential(self, platform: str) -> Optional[dict]:
        definition = self._get_platform_credential_definition(platform)
        if not definition:
            return None
        credential = self.db.get_platform_credential(definition["platform"])
        return {
            **definition,
            "configured": bool(credential and credential.get("credential_value")),
            "credential": credential.get("credential_value") if credential else "",
            "updated_at": credential.get("updated_at") if credential else None,
        }

    def update_platform_credential(self, platform: str, credential: str, auth_type: str = None) -> Optional[dict]:
        definition = self._get_platform_credential_definition(platform)
        if not definition:
            return None
        self.db.upsert_platform_credential(
            definition["platform"],
            credential,
            auth_type or definition["auth_type"],
        )
        return self.get_platform_credential(definition["platform"])

    def delete_platform_credential(self, platform: str) -> bool:
        definition = self._get_platform_credential_definition(platform)
        if not definition:
            return False
        self.db.delete_platform_credential(definition["platform"])
        return True

    def _get_platform_credential_definition(self, platform: str) -> Optional[dict]:
        normalized = platform.lower()
        for definition in PLATFORM_CREDENTIAL_DEFINITIONS:
            if definition["platform"] == normalized:
                return definition
        return None

    # --- Sync ---
    def sync_items(
        self,
        source_id: Optional[str] = None,
        create_task: bool = True,
        trigger_type: str = "sync_source",
        parent_task_id: str = None,
    ) -> Dict[str, Any]:
        if source_id:
            source = self.db.get_source(source_id)
            if not source:
                raise ValueError(f"未找到已订阅的内容源 ID: {source_id}")
            sources_to_sync = [source]
        else:
            sources_to_sync = self.db.get_sources()

        sync_results = {}

        for source in sources_to_sync:
            sid = source["id"]
            name = source["name"]
            task_id = None
            if create_task and source_id:
                task_id = self.db.create_task(
                    "sync_source",
                    target_id=sid,
                    target_name=name,
                    message="同步任务已开始",
                )
            history_id = self.db.create_sync_history(
                source_id=sid,
                source_name=name,
                platform=source.get("platform"),
                trigger_type=trigger_type,
                task_id=task_id or parent_task_id,
                message="同步任务已开始",
            )

            adapter_key = source.get("adapter_key") or source["platform"]
            adapter = self.adapters.get(adapter_key)
            if not adapter:
                error = f"暂不支持平台适配器: {adapter_key}"
                self.db.update_source_sync_status(sid, "failed", error=error)
                if task_id:
                    self.db.update_task_status(task_id, "failed", error=error)
                self.db.finish_sync_history(
                    history_id,
                    "failed",
                    message="同步失败",
                    error=error,
                )
                sync_results[sid] = {
                    "name": name,
                    "status": "failed",
                    "error": error,
                    "task_id": task_id,
                }
                continue

            sync_config = source.get("sync_config") or {}
            sync_mode = sync_config.get("sync_mode", "fast")
            if sync_mode == "fast":
                sync_config.update({"custom_delay_min": 1.0, "custom_delay_max": 3.0, "custom_max_pages": 5})
            elif sync_mode == "safe":
                sync_config.update({"custom_delay_min": 2.0, "custom_delay_max": 5.0, "custom_max_pages": 1})
            proxy_url = self.get_proxy_url_for_scope("sync")
            if proxy_url:
                sync_config["proxy_url"] = proxy_url

            source_account = self.db.get_source_account(sid)
            platform_account = self.db.get_platform_credential(source.get("platform", ""))
            credential = (
                source_account.get("credential_value")
                if source_account and source_account.get("credential_value")
                else platform_account.get("credential_value") if platform_account else None
            )

            try:
                self.db.update_source_sync_status(sid, "syncing")
                items, next_cursor = adapter.fetch_items(
                    source,
                    since_time=source.get("last_sync_time"),
                    cursor=source.get("sync_cursor"),
                    credential=credential,
                    sync_config=sync_config,
                )

                if items:
                    self.db.save_items(items)

                self.db.update_source_cursor(sid, next_cursor)

                if not next_cursor:
                    search_result = self.db.search_items(source_id=sid, limit=1)
                    newest_items = search_result["data"]
                    if newest_items:
                        self.db.update_source_sync_time(sid, newest_items[0]["published_at"])
                    else:
                        current_time_str = datetime.utcnow().strftime("%Y-%m-%dT%H:%M:%S.000+00:00")
                        self.db.update_source_sync_time(sid, current_time_str)

                changed_count = len(items)
                self.db.update_source_sync_status(sid, "success", item_count=changed_count)
                message = f"同步成功，新增/更新 {changed_count} 条"
                if task_id:
                    self.db.update_task_status(task_id, "success", message=message)
                self.db.finish_sync_history(
                    history_id,
                    "success",
                    changed_items_count=changed_count,
                    has_more=bool(next_cursor),
                    message=message,
                )
                sync_results[sid] = {
                    "name": name,
                    "status": "success",
                    "new_items_count": changed_count,
                    "changed_items_count": changed_count,
                    "has_more": bool(next_cursor),
                    "task_id": task_id,
                }
            except Exception as e:
                error = str(e)
                self.db.update_source_sync_status(sid, "failed", error=error)
                if task_id:
                    self.db.update_task_status(task_id, "failed", error=error)
                self.db.finish_sync_history(
                    history_id,
                    "failed",
                    message="同步失败",
                    error=error,
                )
                sync_results[sid] = {
                    "name": name,
                    "status": "failed",
                    "error": error,
                    "task_id": task_id,
                }

        return sync_results

    def sync_all(self) -> Dict[str, Any]:
        sources = self.db.get_sources()
        task_id = self.db.create_task(
            "sync_all",
            target_name="全部内容源",
            message="全局同步任务已开始",
        )
        if not sources:
            message = "没有订阅任何内容源"
            self.db.update_task_status(task_id, "success", message=message)
            return {"task_id": task_id, "results": {}, "message": message}

        results = {}
        for source in sources:
            results.update(self.sync_items(
                source["id"],
                create_task=False,
                trigger_type="sync_all",
                parent_task_id=task_id,
            ))

        result_list = list(results.values())
        success_count = sum(1 for result in result_list if result.get("status") == "success")
        failed_count = sum(1 for result in result_list if result.get("status") == "failed")
        changed_count = sum(result.get("changed_items_count", result.get("new_items_count", 0)) or 0 for result in result_list)
        message = f"全局同步完成，成功 {success_count} 个，失败 {failed_count} 个，新增/更新 {changed_count} 条"

        if failed_count:
            errors = [
                f"{result.get('name', source_id)}: {result.get('error', '同步失败')}"
                for source_id, result in results.items()
                if result.get("status") == "failed"
            ]
            self.db.update_task_status(task_id, "failed", message=message, error="; ".join(errors))
        else:
            self.db.update_task_status(task_id, "success", message=message)

        return {"task_id": task_id, "results": results, "message": message}

    # --- Items ---
    def search_items(
        self,
        query_str: str = None,
        source_id: str = None,
        platform: str = None,
        status: str = None,
        start_date: str = None,
        end_date: str = None,
        limit: int = 50,
        offset: int = 0,
    ) -> Dict[str, Any]:
        return self.db.search_items(
            query_str=query_str,
            source_id=source_id,
            platform=platform,
            status=status,
            start_date=start_date,
            end_date=end_date,
            limit=limit,
            offset=offset,
        )

    def set_item_state(
        self,
        item_id: str,
        is_read: Optional[bool] = None,
        is_later: Optional[bool] = None,
    ) -> Optional[dict]:
        return self.db.set_item_state(item_id, is_read=is_read, is_later=is_later)

    def get_item_detail(self, item_id: str) -> Optional[dict]:
        return self.db.get_item_detail(item_id)

    def download_item(self, item_id: str) -> dict:
        item = self.db.get_item(item_id)
        if not item:
            return {"status": "error", "msg": "Item not found"}

        task_id = self.db.create_task(
            "download_item",
            target_id=item_id,
            target_name=item.get("title") or item_id,
            message="下载任务已开始",
        )
        self.db.update_task_progress(
            task_id,
            progress_current=0,
            progress_total=0,
            progress_percent=0,
            message="下载任务已开始",
        )
        return {"task_id": task_id, "status": "running", "message": "下载任务已开始"}

    def run_download_task(self, task_id: str, item_id: str):
        item = self.db.get_item(item_id)
        if not item:
            self.db.update_task_status(task_id, "failed", message="下载失败", error="Item not found")
            return

        source = self.db.get_source(item["source_id"])
        source_name = source["name"] if source else "Unknown"
        custom_path = source.get("download_path") if source else None

        from downloader import MediaDownloader

        global_path = self.db.get_setting("global_download_path", DEFAULT_DOWNLOAD_ROOT) or DEFAULT_DOWNLOAD_ROOT
        downloader = MediaDownloader(
            base_path=global_path,
            proxy_url=self.get_proxy_url_for_scope("download"),
        )

        def on_progress(progress: dict):
            self.db.update_task_progress(task_id, **progress)

        try:
            result = downloader.download_item_media(item, source_name, custom_path, progress_callback=on_progress)
            downloaded = result.get("downloaded", 0)
            failed = result.get("failed", 0)
            save_dir = result.get("save_dir")
            failure_details = result.get("failure_details") or []
            if save_dir:
                self.db.update_task_progress(task_id, output_path=save_dir)
            if result.get("status") in {"success", "partial"}:
                message = f"下载完成，共 {downloaded} 个文件"
                if failed:
                    message += f"，失败 {failed} 个"
                if save_dir:
                    message += f"，保存到 {save_dir}"
                final_status = "success" if result.get("status") == "success" else "partial"
                error = "; ".join(failure_details) if failure_details else message
                self.db.update_task_progress(
                    task_id,
                    progress_current=downloaded + failed,
                    progress_total=downloaded + failed,
                    progress_percent=100,
                    bytes_downloaded=result.get("bytes_downloaded"),
                    bytes_total=result.get("bytes_total"),
                    output_path=save_dir,
                    message=message,
                )
                if final_status == "success":
                    self.db.update_task_status(task_id, "success", message=message)
                else:
                    self.db.update_task_status(task_id, "partial", message=message, error=error)
            else:
                error = result.get("msg") or "下载失败"
                self.db.update_task_status(task_id, "failed", message="下载失败", error=error)
        except Exception as e:
            self.db.update_task_status(task_id, "failed", message="下载失败", error=str(e))

    # --- Tasks ---
    def list_tasks(self, limit: int = 50) -> List[dict]:
        return self.db.list_tasks(limit=limit)

    def get_task(self, task_id: str) -> Optional[dict]:
        return self.db.get_task(task_id)

    def list_source_sync_history(self, source_id: str, limit: int = 50) -> Optional[List[dict]]:
        if not self.db.get_source(source_id):
            return None
        return self.db.list_sync_history(source_id, limit=limit)

    def export_database(self, backup_path: str):
        self.db.backup_to(backup_path)

    # --- Settings & Folders ---
    def get_setting(self, key: str, default: str = None) -> str:
        return self.db.get_setting(key, default)

    def set_setting(self, key: str, value: str):
        self.db.set_setting(key, value)

    def get_proxy_settings(self) -> dict:
        return {
            "enabled": self.db.get_setting("proxy_enabled", "false") == "true",
            "url": self.db.get_setting("proxy_url", "") or "",
            "scope": self.db.get_setting("proxy_scope", "all") or "all",
        }

    def update_proxy_settings(self, enabled: bool, url: str = "", scope: str = "all") -> dict:
        normalized_url = (url or "").strip()
        normalized_scope = (scope or "all").strip().lower()
        if normalized_scope not in PROXY_SCOPES:
            raise ValueError("代理应用范围必须是 all、sync 或 download")
        if enabled:
            self._validate_proxy_url(normalized_url)

        self.db.set_setting("proxy_enabled", "true" if enabled else "false")
        self.db.set_setting("proxy_url", normalized_url)
        self.db.set_setting("proxy_scope", normalized_scope)
        return self.get_proxy_settings()

    def get_proxy_url_for_scope(self, scope: str) -> Optional[str]:
        settings = self.get_proxy_settings()
        if not settings["enabled"] or not settings["url"]:
            return None
        configured_scope = settings["scope"]
        if configured_scope == "all" or configured_scope == scope:
            return settings["url"]
        return None

    def _validate_proxy_url(self, proxy_url: str):
        if not proxy_url:
            raise ValueError("启用代理时必须填写代理地址")
        parsed = urlparse(proxy_url)
        if parsed.scheme not in PROXY_SCHEMES or not parsed.hostname or not parsed.port:
            raise ValueError("代理地址格式应类似 http://127.0.0.1:7897 或 socks5://127.0.0.1:7897")

    def get_folders(self) -> List[dict]:
        return self.db.get_folders()

    def create_folder(self, name: str) -> int:
        return self.db.create_folder(name)

    def delete_folder(self, folder_id: int):
        self.db.delete_folder(folder_id)

    def add_item_to_folder(self, folder_id: int, item_id: str):
        self.db.add_item_to_folder(folder_id, item_id)

    def remove_item_from_folder(self, folder_id: int, item_id: str):
        self.db.remove_item_from_folder(folder_id, item_id)

    def get_folder_items(self, folder_id: int) -> List[dict]:
        return self.db.get_folder_items(folder_id)
