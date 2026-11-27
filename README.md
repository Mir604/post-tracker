# Post Tracker

[简体中文](README.zh-CN.md)

Post Tracker is a local-first, multi-platform content source aggregator and update tracker. It collects updates from supported sources into one local inbox while keeping the core model simple:

```text
source -> item
```

A **source** is a subscribed content origin, such as an RSS feed, a Patreon page, a YouTube channel, or a GitHub repository. An **item** is one update produced by that source.

> [!WARNING]
> Post Tracker is an early-stage project. APIs, database schema details, and adapter behavior may change as the project evolves.

## Interface Preview

![Post Tracker interface preview](docs/Post_Tracker_example_Feed_en.webp)

The image above shows the current interface. The UI may continue to evolve during early development.

## Features

- Add, remove, configure, and manually sync content sources.
- Run per-source sync or sync all configured sources.
- Review per-source sync history and local task logs.
- Search local items with keyword, platform, source, date, and state filters.
- Mark items as read, save them for later, and organize favorites into folders.
- Open item details and inspect available media or attachments.
- Download item media with local task progress tracking.
- Configure Patreon credentials locally, with source-specific credentials taking priority over platform defaults.
- Configure an optional application-level HTTP, HTTPS, or SOCKS5 proxy.
- Export a backup copy of the local SQLite database.

## Supported Platforms

| Platform | Current support |
| --- | --- |
| RSS / Atom | Add a feed URL and sync entries through the built-in RSS adapter. |
| Patreon | Add a Patreon source and sync accessible item metadata. Optional local Cookie / Token credentials are supported. |
| YouTube | Add a channel URL, `@handle` URL, or channel ID. Updates are read from YouTube's official channel feed. |
| GitHub | Add a repository URL. The first implementation tracks releases through the repository's `releases.atom` feed. |

Post Tracker does not currently use the GitHub API, perform OAuth login flows, or provide platform-specific support beyond the scopes listed above.

## Installation

Requirements:

- Python 3.10 or later
- A modern web browser

Create a virtual environment and install dependencies:

```powershell
git clone <repository-url>
cd Post_Tracker
python -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```

On Windows, start the local server with:

```powershell
.\start.bat
```

You can also run the FastAPI server directly:

```powershell
.venv\Scripts\python.exe -m uvicorn app:app --host 127.0.0.1 --port 8000
```

Then open:

```text
http://127.0.0.1:8000
```

Runtime data is stored locally. The SQLite database and downloaded media are intentionally excluded from Git.

## Project Structure

```text
Post_Tracker/
├── adapters/        # Platform adapters
├── docs/            # Public interface preview image
├── frontend/        # Static HTML, CSS, and JavaScript frontend
├── scripts/         # Local server helper scripts
├── app.py           # FastAPI routes
├── controller.py    # Source / Item business coordination
├── db.py            # SQLite initialization and queries
├── downloader.py    # Media download logic
├── requirements.txt
└── start.bat        # Windows launcher
```

## Local Data

Post Tracker is designed as a local, single-user tool. A fresh database is initialized automatically when the application starts.

The default local files are:

- `data.db`: SQLite runtime data
- `downloads/`: downloaded media and attachments

Back up local data before running migration scripts or testing major changes.

When upgrading an existing database, the first launch removes posts left behind by previously deleted sources, broken folder memberships, and unused source credentials. Export a database backup from Settings before upgrading if you want to retain those records.

New downloads include a short identifier in the item directory and attachment filename. Older downloads remain in their original directories. Requesting an old attachment again can download a separate copy in the new layout.

## Roadmap

Potential future adapters include:

- Pixiv
- FANBOX
- Bilibili
- X
- Instagram
- TikTok

These platforms are planned possibilities, not currently supported features. Their scope and implementation may change.

## Disclaimer

Post Tracker is intended for personal, local use. It is not designed to bypass platform permissions, unlock paid content, circumvent access controls, or violate platform rules. Users are responsible for complying with the terms and policies of each platform they access.
