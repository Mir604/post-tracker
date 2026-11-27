import re
import json
import time
import random
from typing import List, Dict, Any, Optional
from curl_cffi import requests
from bs4 import BeautifulSoup

from .base import BaseAdapter, SyncPageError


def _proxy_options(proxy_url: Optional[str]) -> dict:
    if not proxy_url:
        return {}
    return {"proxies": {"http": proxy_url, "https": proxy_url}}


class PatreonAdapter(BaseAdapter):
    """
    platform_id = "patreon"

    Patreon 平台适配器。
    用于在不登录状态下抓取公开的创作者信息和帖子元数据。
    """
    
    def __init__(self):
        self.headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/webp,*/*;q=0.8",
            "Accept-Language": "en-US,en;q=0.5",
        }

    def _normalize_url_and_vanity(self, url_or_name: str) -> tuple[str, str]:
        url_or_name = url_or_name.strip()
        if not url_or_name:
            raise ValueError("创作者主页链接或名字不能为空")
            
        if "patreon.com" in url_or_name:
            # 兼容各种链接格式，如：
            # https://www.patreon.com/sample_creator
            # https://www.patreon.com/c/sample_creator
            # https://www.patreon.com/cw/sample_creator
            # https://www.patreon.com/m/sample_creator
            # http://patreon.com/sample_creator/posts
            match = re.search(r'patreon\.com/(?:c/|cw/|m/)?([^/?#]+)', url_or_name)
            if match:
                vanity = match.group(1).rstrip('/')
            else:
                raise ValueError(f"无法从链接中提取创作者名字: {url_or_name}")
        else:
            vanity = url_or_name
            
        normalized_url = f"https://www.patreon.com/{vanity}"
        return normalized_url, vanity

    def get_source_info(
        self,
        source_input: str,
        credential: Optional[str] = None,
        proxy_url: Optional[str] = None,
    ) -> Dict[str, Any]:
        normalized_url, vanity = self._normalize_url_and_vanity(source_input)
        
        try:
            # 随机延迟，避免过快请求
            time.sleep(random.uniform(0.5, 1.5))
            
            headers = self.headers.copy()
            if credential:
                headers["Cookie"] = credential
                
            r = requests.get(normalized_url, headers=headers, impersonate="chrome", **_proxy_options(proxy_url))
            if r.status_code == 404:
                raise ValueError(f"未找到该 Patreon 创作者: {vanity}")
            elif r.status_code != 200:
                raise RuntimeError(f"请求 Patreon 页面失败，状态码: {r.status_code}")
                
            html_content = r.text
            soup = BeautifulSoup(html_content, 'html.parser')
            
            campaign_id = None
            name = None
            
            # 1. 尝试解析 ld+json 结构化数据 (最稳定)
            structured_script = soup.find('script', id='structured-data')
            if structured_script:
                try:
                    data = json.loads(structured_script.string)
                    main_entity = data.get("mainEntity", {})
                    name = main_entity.get("name")
                    
                    # 从头像或缩略图链接中正则匹配出 campaign_id
                    image_info = main_entity.get("image", {})
                    for key in ["contentUrl", "thumbnailUrl"]:
                        img_url = image_info.get(key, "")
                        match = re.search(r'/campaign/(\d+)', img_url)
                        if match:
                            campaign_id = match.group(1)
                            break
                except Exception:
                    pass
            
            # 2. 正则备份提取方案
            if not campaign_id:
                # 尝试匹配 /campaign/(\d+)
                match = re.search(r'/campaign/(\d+)', html_content)
                if match:
                    campaign_id = match.group(1)
                else:
                    # 尝试匹配 /api/campaigns/(\d+)
                    match = re.search(r'/api/campaigns/(\d+)', html_content)
                    if match:
                        campaign_id = match.group(1)
                    else:
                        # 尝试匹配 "campaign":{"data":{"id":"(\d+)"
                        match = re.search(r'"campaign":\s*\{\s*"data":\s*\{\s*"id"\s*:\s*"(\d+)"', html_content)
                        if match:
                            campaign_id = match.group(1)
            
            if not campaign_id:
                raise ValueError(f"无法在页面中定位该创作者的 Campaign ID。")
                
            # 获取创作者姓名
            if not name:
                title_tag = soup.find('title')
                if title_tag:
                    title_text = title_tag.get_text()
                    name_match = re.split(r'\s*\|\s*Patreon', title_text, flags=re.IGNORECASE)
                    if name_match:
                        name = name_match[0].replace(" is creating", "").replace("Creating", "").strip()
            
            if not name:
                meta_title = soup.find('meta', property='og:title')
                if meta_title:
                    name = meta_title.get('content', '').split('|')[0].strip()
                    
            return {
                "id": f"patreon:{campaign_id}",
                "platform": "patreon",
                "source_type": "creator",
                "name": name or vanity,
                "url": normalized_url,
                "feed_url": None,
                "adapter_key": "patreon"
            }
            
        except requests.exceptions.RequestException as e:
            raise RuntimeError(f"网络请求失败: {e}")

    def fetch_items(
        self,
        source: Dict[str, Any],
        since_time: Optional[str] = None,
        cursor: Optional[str] = None,
        credential: Optional[str] = None,
        sync_config: Optional[Dict[str, Any]] = None,
    ) -> tuple[List[Dict[str, Any]], Optional[str]]:
        source_id = source["id"]
        if not source_id.startswith("patreon:"):
            raise ValueError(f"非法的 Patreon 内容源 ID: {source_id}")
        campaign_id = source_id.split(":")[1]

        sync_config = sync_config or {}
        max_pages = int(sync_config.get("custom_max_pages", sync_config.get("max_pages", 5)) or 5)
        delay_min = float(sync_config.get("custom_delay_min", sync_config.get("delay_min", 1.0)) or 1.0)
        delay_max = float(sync_config.get("custom_delay_max", sync_config.get("delay_max", 3.0)) or 3.0)
        proxy_url = sync_config.get("proxy_url")
        
        # 构建字段查询
        fields = "title,url,published_at,embed,post_type,is_public,thumbnail,content,post_metadata"
        include_str = "images,attachments"
        if cursor:
            api_url = cursor
        else:
            api_url = f"https://www.patreon.com/api/posts?filter[campaign_id]={campaign_id}&page[count]=20&sort=-published_at&fields[post]={fields}&include={include_str}"
        
        headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
            "Accept": "application/json, text/plain, */*",
            "Accept-Language": "en-US,en;q=0.5",
            "Referer": f"https://www.patreon.com/campaign/{campaign_id}"
        }
        if credential:
            headers["Cookie"] = credential
        
        all_items = []
        current_url = api_url
        page_index = 1
        
        while current_url:
            # 随机延迟，防止被反爬虫拦截
            time.sleep(random.uniform(delay_min, delay_max))
            
            try:
                r = requests.get(current_url, headers=headers, impersonate="chrome", **_proxy_options(proxy_url))
                if r.status_code != 200:
                    raise RuntimeError(f"HTTP {r.status_code}")
                
                res_json = r.json()
                data = res_json.get("data")
                if res_json.get("errors") or not isinstance(data, list):
                    raise ValueError("Patreon 响应缺少有效的帖子列表")
                if not data:
                    current_url = None
                    break
                
                # 预处理 included 实体 (media 和 attachments)
                media_map = {}
                for inc in res_json.get("included", []):
                    inc_type = inc.get("type")
                    inc_id = inc.get("id")
                    inc_attrs = inc.get("attributes", {})
                    if inc_type == "media":
                        url = inc_attrs.get("image_urls", {}).get("original")
                        if url:
                            media_map[inc_id] = {
                                "url": url,
                                "type": "图片",
                                "name": (
                                    inc_attrs.get("file_name")
                                    or inc_attrs.get("filename")
                                    or inc_attrs.get("name")
                                ),
                                "size_bytes": (
                                    inc_attrs.get("size_bytes")
                                    or inc_attrs.get("file_size")
                                    or inc_attrs.get("size")
                                ),
                            }
                    elif inc_type == "attachment":
                        url = inc_attrs.get("url")
                        if url:
                            media_map[inc_id] = {
                                "url": url,
                                "type": inc_attrs.get("mimetype") or inc_attrs.get("file_type") or "附件",
                                "name": (
                                    inc_attrs.get("name")
                                    or inc_attrs.get("file_name")
                                    or inc_attrs.get("filename")
                                ),
                                "size_bytes": (
                                    inc_attrs.get("size_bytes")
                                    or inc_attrs.get("file_size")
                                    or inc_attrs.get("size")
                                ),
                            }
                
                page_items = []
                should_stop = False
                for p in data:
                    attrs = p.get("attributes", {})
                    pub_time = attrs.get("published_at")
                    
                    # 同一时间可能有其他新帖，数据库按帖子 ID 去重。
                    if since_time and pub_time and pub_time < since_time:
                        should_stop = True
                        break
                        
                    # 提取缩略图
                    thumbnail_url = None
                    thumb = attrs.get("thumbnail", {})
                    if thumb:
                        thumbnail_url = thumb.get("url") or thumb.get("large") or thumb.get("default")
                    
                    # 提取媒体直链
                    post_media_urls = []
                    rels = p.get("relationships", {})
                    
                    # Images
                    img_data = rels.get("images", {}).get("data", [])
                    for img in img_data:
                        m_id = img.get("id")
                        if m_id in media_map:
                            post_media_urls.append(media_map[m_id])
                            
                    # Attachments
                    att_data = rels.get("attachments", {}).get("data", [])
                    for att in att_data:
                        a_id = att.get("id")
                        if a_id in media_map:
                            post_media_urls.append(media_map[a_id])
                    
                    # 解析标签
                    tags = []
                    rel_tags = rels.get("user_defined_tags", {}).get("data", [])
                    for rt in rel_tags:
                        tag_id = rt.get("id", "")
                        if tag_id.startswith("user_defined;"):
                            tags.append(tag_id.replace("user_defined;", ""))
                    
                    tags_str = ",".join(tags) if tags else None
                    media_urls_str = json.dumps(post_media_urls) if post_media_urls else None
                    
                    item = {
                        "id": f"patreon:{p.get('id')}",
                        "source_id": source_id,
                        "platform": "patreon",
                        "title": attrs.get("title", "Untitled Post"),
                        "published_at": pub_time,
                        "url": attrs.get("url", ""),
                        "tags": tags_str,
                        "thumbnail_url": thumbnail_url,
                        "is_public": 1 if attrs.get("is_public", True) else 0,
                        "media_urls": media_urls_str
                    }
                    page_items.append(item)
                
                if should_stop:
                    all_items.extend(page_items)
                    current_url = None
                    break
                
                # 获取下一页链接
                links = res_json.get("links", {})
                current_url = links.get("next")
                all_items.extend(page_items)
                page_index += 1
                
                if not current_url:
                    break
                    
                if max_pages > 0 and page_index > max_pages:
                    break
                    
            except Exception as exc:
                raise SyncPageError(
                    f"Patreon 第 {page_index} 页同步失败：{exc}", all_items, current_url
                ) from exc
                
        return all_items, current_url
