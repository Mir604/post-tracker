import json
import logging
import os
import re
import tempfile
from hashlib import sha256
from pathlib import Path
from typing import Callable, Optional
from urllib.parse import urlsplit

from curl_cffi import requests

logger = logging.getLogger(__name__)

DEFAULT_DOWNLOAD_ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "downloads")
WINDOWS_DEVICES = {"CON", "PRN", "AUX", "NUL", "CONIN$", "CONOUT$"} | {
    prefix + digit for prefix in ("COM", "LPT") for digit in "123456789¹²³"
}


def _safe_component(value: str) -> str:
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", value)
    name = name.encode("utf-8")[:80].decode("utf-8", errors="ignore").strip(" .") or "_"
    if name.split(".")[0].upper() in WINDOWS_DEVICES:
        name = "_" + name
    return name


def _key(value: str) -> str:
    return sha256(value.encode("utf-8")).hexdigest()[:20]


class MediaDownloader:
    """Download item media files to a local source-based folder."""

    def __init__(self, base_path: str = DEFAULT_DOWNLOAD_ROOT, proxy_url: Optional[str] = None):
        self.base_path = base_path or DEFAULT_DOWNLOAD_ROOT
        self.proxy_url = proxy_url

    def _download_file(self, url: str, target: Path) -> int:
        if target.is_symlink():
            raise ValueError("Download target is a symbolic link")
        if target.is_file():
            return target.stat().st_size

        proxies = {"http": self.proxy_url, "https": self.proxy_url} if self.proxy_url else None
        temp_path = None
        try:
            with requests.Session() as session:
                with session.stream(
                    "GET", url, impersonate="chrome", proxies=proxies,
                    headers={"Accept-Encoding": "identity"}, timeout=(15, 120),
                ) as response:
                    if response.status_code != 200:
                        raise ValueError(f"HTTP {response.status_code}")
                    with tempfile.NamedTemporaryFile(dir=target.parent, suffix=".part", delete=False) as output:
                        temp_path = Path(output.name)
                        for chunk in response.iter_content():
                            output.write(chunk)
                        size = output.tell()
                    length = response.headers.get("content-length")
                    encoding = response.headers.get("content-encoding", "identity").lower()
                    if length and encoding == "identity" and size != int(length):
                        raise ValueError(f"Incomplete download ({size}/{length} bytes)")
            os.replace(temp_path, target)
            return size
        finally:
            if temp_path is not None:
                temp_path.unlink(missing_ok=True)

    def download_item_media(
        self,
        item: dict,
        source_name: str,
        custom_path: Optional[str] = None,
        progress_callback: Optional[Callable[[dict], None]] = None,
    ) -> dict:
        media_entries = item.get("media_urls") or []
        if isinstance(media_entries, str):
            media_entries = json.loads(media_entries)
        if not isinstance(media_entries, list):
            raise ValueError("Expected a list of media URLs")
        if not media_entries:
            return {"status": "success", "downloaded": 0, "failed": 0, "msg": "No media found"}

        root = Path(custom_path or self.base_path).expanduser().resolve()
        parent = root if custom_path else root / _safe_component(source_name)
        identity = item.get("id") or item.get("url") or json.dumps(media_entries, sort_keys=True)
        title = _safe_component(item.get("title") or "item")
        save_dir = (parent / f"{title}--{_key(identity)}").resolve()
        if not save_dir.is_relative_to(root):
            raise ValueError("Download directory falls outside the configured root")
        save_dir.mkdir(parents=True, exist_ok=True)

        total = len(media_entries)
        downloaded = 0
        bytes_downloaded = 0
        failures = []

        def report(count: int, filename: str, message: str):
            if progress_callback:
                progress_callback({
                    "progress_current": count,
                    "progress_total": total,
                    "progress_percent": round(count / total * 100, 2),
                    "bytes_downloaded": bytes_downloaded,
                    "bytes_total": bytes_downloaded,
                    "current_file": filename,
                    "output_path": str(save_dir),
                    "message": message,
                })

        for index, entry in enumerate(media_entries):
            filename = f"media_{index + 1:03d}"
            try:
                media = {"url": entry} if isinstance(entry, str) else entry
                if not isinstance(media, dict) or not isinstance(media.get("url"), str):
                    raise ValueError("Missing media URL")
                url = media["url"].strip()
                parsed = urlsplit(url)
                if parsed.scheme not in {"http", "https"} or not parsed.hostname:
                    raise ValueError("Invalid media URL")
                label = media.get("name") or media.get("filename") or media.get("file_name")
                name = _safe_component(label or Path(parsed.path).name or "media")
                stem, ext = os.path.splitext(name)
                filename = f"{stem}--{_key(url)}{ext}"
                report(index, filename, f"正在下载 {filename}")
                bytes_downloaded += self._download_file(url, save_dir / filename)
                downloaded += 1
            except Exception as exc:
                logger.warning("Download failed for %s: %s", filename, exc)
                failures.append(f"{filename}: {exc}")
            report(index + 1, filename, f"已处理 {index + 1}/{total} 个文件")

        status = "success"
        if failures:
            status = "partial" if downloaded else "failed"
        return {
            "status": status,
            "downloaded": downloaded,
            "failed": len(failures),
            "save_dir": str(save_dir),
            "bytes_downloaded": bytes_downloaded,
            "bytes_total": bytes_downloaded,
            "failure_details": failures,
        }
