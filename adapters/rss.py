import hashlib
import re
import json
import time
import urllib.parse
from typing import List, Dict, Any, Optional
from datetime import datetime
import feedparser
from curl_cffi import requests

from .base import BaseAdapter


def _proxy_options(proxy_url: Optional[str]) -> dict:
    if not proxy_url:
        return {}
    return {"proxies": {"http": proxy_url, "https": proxy_url}}


class RSSAdapter(BaseAdapter):
    """
    platform_id = "rss"

    通用 RSS 内容源适配器。
    用于解析 RSS/Atom 订阅源并转换为系统统一的 Source/Item 元数据格式。
    """

    platform_id = "rss"
    
    def __init__(self):
        self.headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
            "Accept": "application/xml,text/xml,application/xhtml+xml,text/html;q=0.9,image/webp,*/*;q=0.8",
        }

    def _get_feed_id(self, feed_url: str) -> str:
        md5_hash = hashlib.md5(feed_url.strip().encode('utf-8')).hexdigest()
        return f"{self.platform_id}:{md5_hash}"

    def _get_item_id(self, source_id: str, entry: Dict[str, Any]) -> str:
        raw_item_identity = (
            entry.get("id")
            or entry.get("guid")
            or entry.get("link")
            or f"{entry.get('title', '')}:{entry.get('published', '') or entry.get('updated', '')}"
        )
        if not raw_item_identity:
            raw_item_identity = json.dumps(entry, sort_keys=True, ensure_ascii=False, default=str)

        identity_base = f"{source_id}:{raw_item_identity}"
        item_hash = hashlib.md5(identity_base.encode("utf-8")).hexdigest()
        return f"{self.platform_id}:{item_hash}"

    def get_source_info(
        self,
        source_input: str,
        credential: Optional[str] = None,
        proxy_url: Optional[str] = None,
    ) -> Dict[str, Any]:
        """
        解析 RSS/Atom 订阅源，获取基本信息。
        在 RSS 场景下，source_input 代表 RSS Feed 的 URL 直链。
        """
        feed_url = source_input.strip()
        if not feed_url.startswith(("http://", "https://")):
            raise ValueError(f"非法的 RSS 链接协议: {feed_url}，必须以 http:// 或 https:// 开头")

        try:
            # 采用 curl_cffi 模拟浏览器环境获取 XML 内容
            r = requests.get(feed_url, headers=self.headers, impersonate="chrome", **_proxy_options(proxy_url))
            if r.status_code != 200:
                raise RuntimeError(f"请求 RSS 内容失败，HTTP 状态码: {r.status_code}")
                
            # 解析 XML
            feed_data = feedparser.parse(r.content)
            if feed_data.bozo and not feed_data.entries:
                raise ValueError(f"XML 格式解析错误: {feed_data.bozo_exception}")

            feed_title = feed_data.feed.get("title", "").strip()
            if not feed_title:
                feed_title = urllib.parse.urlparse(feed_url).netloc or "未命名订阅源"

            # 对应内容源主页
            homepage_url = feed_data.feed.get("link", feed_url)

            return {
                "id": self._get_feed_id(feed_url),
                "platform": self.platform_id,
                "source_type": "feed",
                "name": feed_title,
                "url": homepage_url,
                "feed_url": feed_url,
                "adapter_key": self.platform_id
            }
        except Exception as e:
            raise RuntimeError(f"无法解析 RSS 订阅源信息: {e}")

    def fetch_items(
        self,
        source: Dict[str, Any],
        since_time: Optional[str] = None,
        cursor: Optional[str] = None,
        credential: Optional[str] = None,
        sync_config: Optional[Dict[str, Any]] = None,
    ) -> tuple[List[Dict[str, Any]], Optional[str]]:
        """
        拉取 RSS 订阅源的文章列表（更新项元数据）。
        需要通过 kwargs 传入 feed_url。
        """
        source_id = source["id"]
        feed_url = source.get("feed_url") or cursor
        proxy_url = (sync_config or {}).get("proxy_url")
        if not feed_url:
            raise ValueError("RSSAdapter fetch_items 需要 source.feed_url")

        try:
            r = requests.get(feed_url, headers=self.headers, impersonate="chrome", **_proxy_options(proxy_url))
            if r.status_code != 200:
                raise RuntimeError(f"请求 RSS 帖子列表失败，HTTP 状态码: {r.status_code}")

            feed_data = feedparser.parse(r.content)
            if feed_data.bozo and not feed_data.entries:
                raise ValueError(f"XML 格式解析错误: {feed_data.bozo_exception}")

            items = []
            
            for entry in feed_data.entries:
                item_id = self._get_item_id(source_id, entry)

                # 2. 提取并标准化发布时间 (发布时间 ISO 8601 标准化为 UTC 时间)
                pub_time = None
                if "published_parsed" in entry and entry.published_parsed:
                    pub_time = time.strftime("%Y-%m-%dT%H:%M:%SZ", entry.published_parsed)
                elif "updated_parsed" in entry and entry.updated_parsed:
                    pub_time = time.strftime("%Y-%m-%dT%H:%M:%SZ", entry.updated_parsed)
                else:
                    # 降级采用当前本地时间
                    pub_time = datetime.utcnow().strftime("%Y-%m-%dT%H:%M:%SZ")

                # 增量筛选：过滤掉在 since_time 之前的文章
                if since_time and pub_time <= since_time:
                    continue

                # 3. 提取文章内容与摘要
                summary = entry.get("summary") or entry.get("description") or ""
                
                content_str = ""
                content_list = entry.get("content")
                if isinstance(content_list, list) and len(content_list) > 0:
                    content_str = content_list[0].get("value", "")
                else:
                    content_str = entry.get("content", {}).get("value", "") or summary

                # 4. 提取缩略图及媒体直链
                thumbnail_url = None
                media_urls = []

                # 从 enclosure 属性中提取媒体
                enclosures = entry.get("enclosures", [])
                for enc in enclosures:
                    enc_url = enc.get("href") or enc.get("url")
                    if enc_url:
                        enc_type = enc.get("type", "")
                        media_urls.append({
                            "url": enc_url,
                            "type": enc_type or "媒体",
                            "name": enc.get("title"),
                            "size_bytes": enc.get("length"),
                        })
                        if "image" in enc_type and not thumbnail_url:
                            thumbnail_url = enc_url

                # 从 media:content 节点中提取媒体
                media_content = entry.get("media_content", [])
                for mc in media_content:
                    mc_url = mc.get("url")
                    if mc_url:
                        media_urls.append({
                            "url": mc_url,
                            "type": mc.get("type") or "媒体",
                            "name": mc.get("title"),
                            "size_bytes": mc.get("fileSize") or mc.get("filesize"),
                        })
                        if not thumbnail_url:
                            thumbnail_url = mc_url

                # 从 media:thumbnail 节点中提取缩略图
                media_thumbnail = entry.get("media_thumbnail", [])
                for mt in media_thumbnail:
                    mt_url = mt.get("url")
                    if mt_url and not thumbnail_url:
                        thumbnail_url = mt_url

                # 如果元数据中没有，则从富文本内容中匹配第一张 <img>
                if not thumbnail_url:
                    img_match = re.search(r'<img[^>]+src=["\']([^"\']+)["\']', content_str or summary)
                    if img_match:
                        thumbnail_url = img_match.group(1)
                        if thumbnail_url not in [media.get("url") for media in media_urls if isinstance(media, dict)]:
                            media_urls.append({
                                "url": thumbnail_url,
                                "type": "图片",
                                "name": None,
                                "size_bytes": None,
                            })

                # 将媒体数组存为 JSON 字符串
                media_urls_str = json.dumps(media_urls) if media_urls else None

                # 5. 提取分类标签
                tags_list = []
                tags_data = entry.get("tags", [])
                if tags_data:
                    for t in tags_data:
                        term = t.get("term")
                        if term:
                            tags_list.append(term)
                tags_str = ",".join(tags_list) if tags_list else None

                item = {
                    "id": item_id,
                    "source_id": source_id,
                    "platform": self.platform_id,
                    "title": entry.get("title", "Untitled Post").strip(),
                    "published_at": pub_time,
                    "url": entry.get("link", ""),
                    "tags": tags_str,
                    "thumbnail_url": thumbnail_url,
                    "is_public": 1,
                    "media_urls": media_urls_str,
                    "content": content_str  # 保留全文给全文索引或正文展示使用
                }
                items.append(item)

            # RSS 不需要进行游标翻页，因此下一个 cursor 为 None
            return items, None
        except Exception as e:
            raise RuntimeError(f"RSS 订阅项抓取失败: {e}")
