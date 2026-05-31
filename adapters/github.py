import re
from typing import Any, Dict, Optional
from urllib.parse import urlparse

from .rss import RSSAdapter


class GitHubAdapter(RSSAdapter):
    """GitHub repository adapter backed by Releases Atom."""

    platform_id = "github"
    _repo_part_pattern = re.compile(r"[A-Za-z0-9_.-]+")

    def get_source_info(
        self,
        source_input: str,
        credential: Optional[str] = None,
        proxy_url: Optional[str] = None,
    ) -> Dict[str, Any]:
        repository_url, feed_url = self._normalize_repository_url(source_input)
        source_info = super().get_source_info(feed_url, credential=credential, proxy_url=proxy_url)
        source_info.update({
            "source_type": "repository_releases",
            "url": repository_url,
        })
        return source_info

    def _normalize_repository_url(self, source_input: str) -> tuple[str, str]:
        normalized = source_input.strip().rstrip("/")
        if not normalized:
            raise ValueError("GitHub 仓库地址不能为空")
        if not normalized.startswith(("http://", "https://")):
            raise ValueError("请输入完整的 GitHub 仓库地址，例如 https://github.com/owner/repo")

        parsed = urlparse(normalized)
        if parsed.netloc.lower() not in {"github.com", "www.github.com"}:
            raise ValueError("请输入 github.com 下的仓库地址")

        path_parts = [part for part in parsed.path.split("/") if part]
        if len(path_parts) != 2:
            raise ValueError("请输入 GitHub 仓库主页地址，例如 https://github.com/owner/repo")

        owner, repo = path_parts
        if repo.endswith(".git"):
            repo = repo[:-4]
        if not self._repo_part_pattern.fullmatch(owner) or not self._repo_part_pattern.fullmatch(repo):
            raise ValueError("GitHub 仓库地址格式不正确")

        repository_url = f"https://github.com/{owner}/{repo}"
        return repository_url, f"{repository_url}/releases.atom"
