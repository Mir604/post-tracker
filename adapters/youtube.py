import re
from typing import Any, Dict, Optional
from urllib.parse import parse_qs, urlparse

from curl_cffi import requests

from .rss import RSSAdapter, _proxy_options


class YouTubeAdapter(RSSAdapter):
    """YouTube channel adapter backed by the official channel Atom feed."""

    platform_id = "youtube"
    _channel_id_pattern = re.compile(r"UC[A-Za-z0-9_-]{20,}")

    def get_source_info(
        self,
        source_input: str,
        credential: Optional[str] = None,
        proxy_url: Optional[str] = None,
    ) -> Dict[str, Any]:
        channel_id = self._resolve_channel_id(source_input, proxy_url=proxy_url)
        feed_url = f"https://www.youtube.com/feeds/videos.xml?channel_id={channel_id}"
        source_info = super().get_source_info(feed_url, credential=credential, proxy_url=proxy_url)
        source_info.update({
            "source_type": "channel",
            "url": f"https://www.youtube.com/channel/{channel_id}",
        })
        return source_info

    def _resolve_channel_id(self, source_input: str, proxy_url: Optional[str] = None) -> str:
        normalized = source_input.strip()
        if not normalized:
            raise ValueError("YouTube 频道地址或频道 ID 不能为空")

        direct_match = self._channel_id_pattern.fullmatch(normalized)
        if direct_match:
            return direct_match.group(0)

        if normalized.startswith("@"):
            normalized = f"https://www.youtube.com/{normalized}"
        elif not normalized.startswith(("http://", "https://")):
            raise ValueError("请输入 YouTube channel URL、@handle URL 或频道 ID")

        parsed = urlparse(normalized)
        if parsed.netloc.lower() not in {"youtube.com", "www.youtube.com", "m.youtube.com"}:
            raise ValueError("请输入 youtube.com 下的频道地址")

        query_channel_id = parse_qs(parsed.query).get("channel_id", [None])[0]
        if query_channel_id and self._channel_id_pattern.fullmatch(query_channel_id):
            return query_channel_id

        path_match = re.search(r"/channel/(UC[A-Za-z0-9_-]{20,})", parsed.path)
        if path_match:
            return path_match.group(1)

        if parsed.path.startswith("/@"):
            return self._resolve_channel_id_from_page(normalized, proxy_url=proxy_url)

        raise ValueError("无法从该地址解析 YouTube 频道 ID，请输入 /channel/ 地址、@handle 地址或频道 ID")

    def _resolve_channel_id_from_page(self, channel_url: str, proxy_url: Optional[str] = None) -> str:
        response = requests.get(
            channel_url,
            headers=self.headers,
            impersonate="chrome",
            **_proxy_options(proxy_url),
        )
        if response.status_code != 200:
            raise RuntimeError(f"请求 YouTube 频道页面失败，HTTP 状态码: {response.status_code}")

        patterns = (
            r'"channelId":"(UC[A-Za-z0-9_-]{20,})"',
            r'"externalId":"(UC[A-Za-z0-9_-]{20,})"',
            r'<meta\s+itemprop="channelId"\s+content="(UC[A-Za-z0-9_-]{20,})"',
            r'/channel/(UC[A-Za-z0-9_-]{20,})',
        )
        for pattern in patterns:
            match = re.search(pattern, response.text)
            if match:
                return match.group(1)

        raise ValueError("无法从 YouTube @handle 页面解析频道 ID")
