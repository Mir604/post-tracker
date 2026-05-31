import json
import logging
import os
from typing import Callable, Optional
from urllib.parse import urlparse

from curl_cffi import requests

logger = logging.getLogger(__name__)

DEFAULT_DOWNLOAD_ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "downloads")


def _proxy_options(proxy_url: Optional[str]) -> dict:
    if not proxy_url:
        return {}
    return {"proxies": {"http": proxy_url, "https": proxy_url}}


class MediaDownloader:
    """Download item media files to a local source-based folder."""

    def __init__(self, base_path: str = DEFAULT_DOWNLOAD_ROOT, proxy_url: Optional[str] = None):
        self.base_path = base_path or DEFAULT_DOWNLOAD_ROOT
        self.proxy_url = proxy_url

    def _sanitize_filename(self, name: str) -> str:
        import re
        return re.sub(r'[<>:"/\\|?*]', "_", name)

    def download_item_media(
        self,
        item: dict,
        source_name: str,
        custom_path: Optional[str] = None,
        progress_callback: Optional[Callable[[dict], None]] = None,
    ) -> dict:
        urls_str = item.get("media_urls")
        if not urls_str:
            return {"status": "success", "downloaded": 0, "msg": "No media found"}

        try:
            urls = json.loads(urls_str)
        except Exception:
            urls = []

        media_entries = []
        for entry in urls:
            if isinstance(entry, str) and entry.strip():
                media_entries.append({"url": entry.strip()})
            elif isinstance(entry, dict) and entry.get("url"):
                media_entries.append(entry)

        if not media_entries:
            return {"status": "success", "downloaded": 0, "msg": "Empty media"}

        if custom_path:
            save_dir = os.path.join(custom_path, self._sanitize_filename(item["title"]))
        else:
            save_dir = os.path.join(
                self.base_path,
                self._sanitize_filename(source_name),
                self._sanitize_filename(item["title"]),
            )

        os.makedirs(save_dir, exist_ok=True)
        total_count = len(media_entries)
        if progress_callback:
            progress_callback({
                "progress_current": 0,
                "progress_total": total_count,
                "progress_percent": 0,
                "output_path": save_dir,
                "message": f"准备下载 {total_count} 个文件",
            })

        downloaded_count = 0
        failed_count = 0
        bytes_downloaded = 0
        bytes_total = 0
        failure_details = []

        headers = {
            "User-Agent": (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/120.0.0.0 Safari/537.36"
            )
        }

        for idx, media in enumerate(media_entries):
            url = media["url"]
            parsed = urlparse(url)
            ext = os.path.splitext(parsed.path)[1] or ".png"
            source_name = media.get("name") or media.get("filename") or media.get("file_name")
            filename = self._sanitize_filename(source_name) if source_name else f"media_{idx + 1:03d}{ext}"
            file_path = os.path.join(save_dir, filename)
            progress_current = idx + 1
            progress_percent = round(progress_current / total_count * 100, 2) if total_count else 0

            if progress_callback:
                progress_callback({
                    "progress_current": idx,
                    "progress_total": total_count,
                    "progress_percent": round(idx / total_count * 100, 2) if total_count else 0,
                    "bytes_downloaded": bytes_downloaded,
                    "bytes_total": bytes_total,
                    "current_file": filename,
                    "output_path": save_dir,
                    "message": f"正在下载 {filename}",
                })

            if os.path.exists(file_path):
                downloaded_count += 1
                bytes_downloaded += os.path.getsize(file_path)
                bytes_total = max(bytes_total, bytes_downloaded)
                if progress_callback:
                    progress_callback({
                        "progress_current": progress_current,
                        "progress_total": total_count,
                        "progress_percent": progress_percent,
                        "bytes_downloaded": bytes_downloaded,
                        "bytes_total": bytes_total,
                        "current_file": filename,
                        "output_path": save_dir,
                        "message": f"已存在，跳过 {filename}",
                    })
                continue

            try:
                response = requests.get(url, headers=headers, impersonate="chrome", **_proxy_options(self.proxy_url))
                if response.status_code == 200:
                    content_length = int(response.headers.get("content-length") or 0)
                    bytes_total += content_length
                    with open(file_path, "wb") as f:
                        f.write(response.content)
                    bytes_downloaded += len(response.content)
                    downloaded_count += 1
                else:
                    failed_count += 1
                    failure_details.append(f"{filename}: HTTP {response.status_code}")
            except Exception as e:
                logger.error(f"Download failed for {url}: {e}")
                failed_count += 1
                failure_details.append(f"{filename}: {e}")

            if progress_callback:
                progress_callback({
                    "progress_current": progress_current,
                    "progress_total": total_count,
                    "progress_percent": progress_percent,
                    "bytes_downloaded": bytes_downloaded,
                    "bytes_total": bytes_total,
                    "current_file": filename,
                    "output_path": save_dir,
                    "message": f"已处理 {progress_current}/{total_count} 个文件",
                })

        return {
            "status": "success" if failed_count == 0 else "partial",
            "downloaded": downloaded_count,
            "failed": failed_count,
            "save_dir": save_dir,
            "bytes_downloaded": bytes_downloaded,
            "bytes_total": bytes_total,
            "failure_details": failure_details,
        }
