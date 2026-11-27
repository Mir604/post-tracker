# Post Tracker

[English](README.md)

Post Tracker 是一个本地优先的多平台内容源聚合与更新追踪工具。它将不同平台的更新集中到一个本地收件箱中，并保持简单清晰的核心模型：

```text
source -> item
```

**Source / 内容源** 是可订阅的内容来源，例如 RSS Feed、Patreon 页面、YouTube 频道或 GitHub 仓库。**Item / 更新项** 是内容源产生的一条更新记录。

> [!WARNING]
> Post Tracker 仍处于 early-stage。随着项目继续开发，API、数据库结构细节和平台适配方式后续可能调整。

## 界面预览

![Post Tracker 界面预览](docs/Post_Tracker_example_Feed_zh-CN.webp)

上图展示当前界面。界面仍可能在早期开发阶段继续调整。

## 基础功能

- 添加、删除、配置和手动同步内容源。
- 单独同步某个内容源，或同步全部已配置内容源。
- 查看各内容源的同步历史和本地任务日志。
- 使用关键词、平台、内容源、时间和状态筛选本地更新项。
- 将更新项标记为已读、加入稍后查看，或整理到收藏夹。
- 打开更新项详情并查看可用媒体或附件。
- 下载更新项媒体，并在本地任务中心查看进度。
- 在本地配置 Patreon 凭据；内容源独立凭据优先于平台默认凭据。
- 可选配置应用内 HTTP、HTTPS 或 SOCKS5 代理。
- 导出本地 SQLite 数据库备份。

## 当前已支持平台

| 平台 | 当前支持范围 |
| --- | --- |
| RSS / Atom | 添加 Feed URL，并通过内置 RSS adapter 同步更新项。 |
| Patreon | 添加 Patreon 内容源并同步当前可访问的更新元数据。支持可选的本地 Cookie / Token 凭据。 |
| YouTube | 添加频道 URL、`@handle` URL 或频道 ID，通过 YouTube 官方频道 Feed 读取更新。 |
| GitHub | 添加仓库 URL。第一阶段通过仓库的 `releases.atom` Feed 追踪 Releases。 |

Post Tracker 当前不会调用 GitHub API，不提供 OAuth 登录流程，也不包含超出上表范围的平台专属能力。

## 安装与运行

环境要求：

- Python 3.10 或更高版本
- 现代浏览器

创建虚拟环境并安装依赖：

```powershell
git clone <repository-url>
cd Post_Tracker
python -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```

在 Windows 上可以使用启动脚本：

```powershell
.\start.bat
```

也可以直接启动 FastAPI 服务：

```powershell
.venv\Scripts\python.exe -m uvicorn app:app --host 127.0.0.1 --port 8000
```

然后打开：

```text
http://127.0.0.1:8000
```

运行数据保存在本地。SQLite 数据库和下载内容已被 Git 忽略。

## 项目结构

```text
Post_Tracker/
├── adapters/        # 平台适配器
├── docs/            # 公开界面预览图
├── frontend/        # 原生 HTML、CSS 和 JavaScript 前端
├── scripts/         # 本地服务辅助脚本
├── app.py           # FastAPI 路由入口
├── controller.py    # Source / Item 业务协调层
├── db.py            # SQLite 初始化和查询
├── downloader.py    # 媒体下载逻辑
├── requirements.txt
└── start.bat        # Windows 启动脚本
```

## 本地数据

Post Tracker 面向本地单用户使用。应用启动时会自动初始化新数据库。

默认本地文件：

- `data.db`：SQLite 运行数据
- `downloads/`：已下载的媒体和附件

运行迁移脚本或测试较大改动前，请先备份本地数据。

旧数据库首次升级时会清理此前取消订阅后残留的帖子、失效的收藏关联和已失去来源的专属凭据。若想保留这部分记录，请先从设置中导出数据库备份。

新下载的条目目录和附件文件名带有短标识，用于区分同名内容。旧下载文件保留在原目录，再次下载旧附件时，可能会在新目录生成一份副本。

## 平台路线图

后续可能接入的平台包括：

- Pixiv
- FANBOX
- Bilibili
- X
- Instagram
- TikTok

这些平台目前仅属于计划方向，不是已经支持的功能。后续范围和实现方式可能调整。

## 免责声明

Post Tracker 面向个人本地使用。项目不用于绕过平台权限、破解付费内容、规避访问控制或违反平台规则。用户需要自行遵守所访问平台的条款和政策。
