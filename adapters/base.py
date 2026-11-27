from abc import ABC, abstractmethod
from typing import Any, Dict, List, Optional


class SyncPageError(RuntimeError):
    """A failed page, with completed pages that can be saved before retrying."""

    def __init__(self, message, completed_items, retry_cursor):
        super().__init__(message)
        self.completed_items = completed_items
        self.retry_cursor = retry_cursor


class BaseAdapter(ABC):
    """
    所有平台适配器的抽象基类。
    Source 是平台无关的内容源，Item 是内容源产出的更新项。
    """

    platform_id: str = ""

    @abstractmethod
    def get_source_info(
        self,
        source_input: str,
        credential: Optional[str] = None,
        proxy_url: Optional[str] = None,
    ) -> Dict[str, Any]:
        """
        根据用户输入解析内容源基础信息。

        返回结构：
            {
                "id": str,
                "platform": str,
                "source_type": str,
                "name": str,
                "url": str,
                "feed_url": Optional[str],
                "adapter_key": str
            }
        """
        pass

    @abstractmethod
    def fetch_items(
        self,
        source: Dict[str, Any],
        since_time: Optional[str] = None,
        cursor: Optional[str] = None,
        credential: Optional[str] = None,
        sync_config: Optional[Dict[str, Any]] = None,
    ) -> tuple[List[Dict[str, Any]], Optional[str]]:
        """
        拉取特定内容源的更新项列表。
        返回 (items, next_cursor)，next_cursor 为 None 表示本次同步追平。
        """
        pass
