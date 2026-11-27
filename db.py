import json
import re
import sqlite3
from contextlib import closing, contextmanager
from datetime import datetime
from hashlib import md5
from typing import Optional
from uuid import uuid4


def utc_now_iso() -> str:
    return datetime.utcnow().strftime("%Y-%m-%dT%H:%M:%S.000+00:00")


class Database:
    def __init__(self, db_path="data.db"):
        self.db_path = db_path
        self.init_db()

    def get_connection(self):
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        return conn

    @contextmanager
    def _connection(self):
        with closing(self.get_connection()) as conn, conn:
            yield conn

    def init_db(self):
        with self._connection() as conn:
            cursor = conn.cursor()

            cursor.execute("""
            CREATE TABLE IF NOT EXISTS sources (
                id TEXT PRIMARY KEY,
                platform TEXT NOT NULL,
                source_type TEXT NOT NULL DEFAULT 'profile',
                name TEXT NOT NULL,
                url TEXT NOT NULL,
                feed_url TEXT,
                adapter_key TEXT NOT NULL,
                last_sync_time TEXT,
                last_sync_at TEXT,
                last_sync_status TEXT DEFAULT 'never',
                last_sync_error TEXT,
                last_sync_item_count INTEGER DEFAULT 0,
                sync_cursor TEXT,
                sync_status TEXT DEFAULT 'idle',
                last_error TEXT,
                sync_config TEXT,
                download_path TEXT,
                created_at TEXT,
                updated_at TEXT
            );
            """)
            self._ensure_source_sync_columns(cursor)

            cursor.execute("""
            CREATE TABLE IF NOT EXISTS items (
                id TEXT PRIMARY KEY,
                source_id TEXT NOT NULL,
                platform TEXT NOT NULL,
                title TEXT NOT NULL,
                published_at TEXT NOT NULL,
                url TEXT NOT NULL,
                tags TEXT,
                thumbnail_url TEXT,
                is_public INTEGER DEFAULT 1,
                media_urls TEXT,
                summary TEXT,
                content TEXT,
                created_at TEXT,
                updated_at TEXT,
                FOREIGN KEY (source_id) REFERENCES sources (id) ON DELETE CASCADE
            );
            """)

            cursor.execute("""
            CREATE TABLE IF NOT EXISTS accounts (
                id TEXT PRIMARY KEY,
                platform TEXT NOT NULL,
                display_name TEXT,
                auth_type TEXT NOT NULL DEFAULT 'cookie',
                credential_value TEXT,
                status TEXT DEFAULT 'active',
                last_checked_at TEXT,
                created_at TEXT,
                updated_at TEXT
            );
            """)

            cursor.execute("""
            CREATE TABLE IF NOT EXISTS source_accounts (
                source_id TEXT NOT NULL,
                account_id TEXT NOT NULL,
                PRIMARY KEY (source_id, account_id),
                FOREIGN KEY (source_id) REFERENCES sources (id) ON DELETE CASCADE,
                FOREIGN KEY (account_id) REFERENCES accounts (id) ON DELETE CASCADE
            );
            """)

            cursor.execute("""
            CREATE TABLE IF NOT EXISTS settings (
                key TEXT PRIMARY KEY,
                value TEXT
            );
            """)

            cursor.execute("""
            CREATE TABLE IF NOT EXISTS folders (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL UNIQUE,
                created_at TEXT
            );
            """)

            cursor.execute("""
            CREATE TABLE IF NOT EXISTS folder_items (
                folder_id INTEGER,
                item_id TEXT,
                PRIMARY KEY (folder_id, item_id),
                FOREIGN KEY (folder_id) REFERENCES folders (id) ON DELETE CASCADE,
                FOREIGN KEY (item_id) REFERENCES items (id) ON DELETE CASCADE
            );
            """)

            cursor.execute("""
            CREATE TABLE IF NOT EXISTS item_states (
                item_id TEXT PRIMARY KEY,
                is_read INTEGER NOT NULL DEFAULT 0,
                read_at TEXT,
                is_later INTEGER NOT NULL DEFAULT 0,
                later_at TEXT,
                updated_at TEXT NOT NULL,
                FOREIGN KEY (item_id) REFERENCES items (id) ON DELETE CASCADE
            );
            """)

            cursor.execute("""
            CREATE TABLE IF NOT EXISTS tasks (
                id TEXT PRIMARY KEY,
                type TEXT NOT NULL,
                status TEXT NOT NULL,
                target_id TEXT,
                target_name TEXT,
                message TEXT,
                error TEXT,
                created_at TEXT NOT NULL,
                started_at TEXT,
                finished_at TEXT,
                progress_current INTEGER DEFAULT 0,
                progress_total INTEGER DEFAULT 0,
                progress_percent REAL DEFAULT 0,
                bytes_downloaded INTEGER DEFAULT 0,
                bytes_total INTEGER DEFAULT 0,
                current_file TEXT,
                output_path TEXT
            );
            """)
            self._ensure_task_progress_columns(cursor)

            cursor.execute("""
            CREATE TABLE IF NOT EXISTS sync_history (
                id TEXT PRIMARY KEY,
                source_id TEXT NOT NULL,
                source_name TEXT,
                platform TEXT,
                trigger_type TEXT NOT NULL,
                status TEXT NOT NULL,
                started_at TEXT NOT NULL,
                finished_at TEXT,
                changed_items_count INTEGER DEFAULT 0,
                has_more INTEGER DEFAULT 0,
                message TEXT,
                error TEXT,
                task_id TEXT
            );
            """)

            cursor.execute("""
            CREATE INDEX IF NOT EXISTS idx_sync_history_source_started
            ON sync_history(source_id, started_at DESC);
            """)

            cursor.execute("""
            CREATE VIRTUAL TABLE IF NOT EXISTS items_fts USING fts5(
                title,
                tags,
                summary,
                content,
                content='items',
                content_rowid='rowid'
            );
            """)

            cursor.execute("""
            CREATE TRIGGER IF NOT EXISTS items_ai AFTER INSERT ON items BEGIN
                INSERT INTO items_fts(rowid, title, tags, summary, content)
                VALUES (new.rowid, new.title, new.tags, new.summary, new.content);
            END;
            """)
            cursor.execute("""
            CREATE TRIGGER IF NOT EXISTS items_ad AFTER DELETE ON items BEGIN
                INSERT INTO items_fts(items_fts, rowid, title, tags, summary, content)
                VALUES('delete', old.rowid, old.title, old.tags, old.summary, old.content);
            END;
            """)
            cursor.execute("""
            CREATE TRIGGER IF NOT EXISTS items_au AFTER UPDATE ON items BEGIN
                INSERT INTO items_fts(items_fts, rowid, title, tags, summary, content)
                VALUES('delete', old.rowid, old.title, old.tags, old.summary, old.content);
                INSERT INTO items_fts(rowid, title, tags, summary, content)
                VALUES (new.rowid, new.title, new.tags, new.summary, new.content);
            END;
            """)

            cursor.execute("CREATE INDEX IF NOT EXISTS idx_items_source_id ON items(source_id)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_items_published_at_id ON items(published_at DESC, id ASC)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_folder_items_item_id ON folder_items(item_id)")
            if cursor.execute("PRAGMA user_version").fetchone()[0] < 1:
                self._repair_orphaned_rows(cursor)
                cursor.execute("PRAGMA user_version = 1")
            conn.commit()

    @staticmethod
    def _remove_unused_source_accounts(cursor):
        # Platform defaults are independent of any subscription.
        cursor.execute("""
            DELETE FROM accounts
            WHERE id GLOB 'account:*'
              AND NOT EXISTS (SELECT 1 FROM source_accounts WHERE account_id = accounts.id)
        """)

    def _repair_orphaned_rows(self, cursor):
        # Older builds only enabled foreign keys on the initialization connection.
        cursor.execute("""
            DELETE FROM items WHERE NOT EXISTS (SELECT 1 FROM sources WHERE id = items.source_id)
        """)
        cursor.execute("""
            DELETE FROM folder_items
            WHERE NOT EXISTS (SELECT 1 FROM folders WHERE id = folder_items.folder_id)
               OR NOT EXISTS (SELECT 1 FROM items WHERE id = folder_items.item_id)
        """)
        cursor.execute("""
            DELETE FROM item_states WHERE NOT EXISTS (SELECT 1 FROM items WHERE id = item_states.item_id)
        """)
        cursor.execute("""
            DELETE FROM source_accounts
            WHERE NOT EXISTS (SELECT 1 FROM sources WHERE id = source_accounts.source_id)
               OR NOT EXISTS (SELECT 1 FROM accounts WHERE id = source_accounts.account_id)
        """)
        self._remove_unused_source_accounts(cursor)

    def _ensure_source_sync_columns(self, cursor):
        cursor.execute("PRAGMA table_info(sources);")
        columns = {row["name"] for row in cursor.fetchall()}
        migrations = {
            "last_sync_at": "ALTER TABLE sources ADD COLUMN last_sync_at TEXT;",
            "last_sync_status": "ALTER TABLE sources ADD COLUMN last_sync_status TEXT DEFAULT 'never';",
            "last_sync_error": "ALTER TABLE sources ADD COLUMN last_sync_error TEXT;",
            "last_sync_item_count": "ALTER TABLE sources ADD COLUMN last_sync_item_count INTEGER DEFAULT 0;",
        }
        for column, sql in migrations.items():
            if column not in columns:
                cursor.execute(sql)

        cursor.execute("""
        UPDATE sources
        SET
            last_sync_at = COALESCE(last_sync_at, last_sync_time),
            last_sync_status = CASE
                WHEN last_sync_status IS NOT NULL
                     AND last_sync_status IN ('syncing', 'success', 'failed')
                THEN last_sync_status
                WHEN last_sync_status = 'never'
                     AND COALESCE(last_sync_at, last_sync_time) IS NULL
                THEN 'never'
                WHEN sync_status IN ('syncing', 'success', 'failed') THEN sync_status
                WHEN COALESCE(last_sync_at, last_sync_time) IS NOT NULL THEN 'success'
                ELSE 'never'
            END,
            last_sync_error = COALESCE(last_sync_error, last_error),
            last_sync_item_count = COALESCE(last_sync_item_count, 0)
        WHERE
            last_sync_status IS NULL
            OR last_sync_status NOT IN ('never', 'syncing', 'success', 'failed')
            OR (last_sync_status = 'never' AND COALESCE(last_sync_at, last_sync_time) IS NOT NULL)
            OR (last_sync_at IS NULL AND last_sync_time IS NOT NULL)
            OR (last_sync_error IS NULL AND last_error IS NOT NULL)
            OR last_sync_item_count IS NULL;
        """)

    def _ensure_task_progress_columns(self, cursor):
        cursor.execute("PRAGMA table_info(tasks);")
        columns = {row["name"] for row in cursor.fetchall()}
        migrations = {
            "progress_current": "ALTER TABLE tasks ADD COLUMN progress_current INTEGER DEFAULT 0;",
            "progress_total": "ALTER TABLE tasks ADD COLUMN progress_total INTEGER DEFAULT 0;",
            "progress_percent": "ALTER TABLE tasks ADD COLUMN progress_percent REAL DEFAULT 0;",
            "bytes_downloaded": "ALTER TABLE tasks ADD COLUMN bytes_downloaded INTEGER DEFAULT 0;",
            "bytes_total": "ALTER TABLE tasks ADD COLUMN bytes_total INTEGER DEFAULT 0;",
            "current_file": "ALTER TABLE tasks ADD COLUMN current_file TEXT;",
            "output_path": "ALTER TABLE tasks ADD COLUMN output_path TEXT;",
        }
        for column, sql in migrations.items():
            if column not in columns:
                cursor.execute(sql)

    # --- Sources ---
    def add_source(
        self,
        source_id: str,
        platform: str,
        source_type: str,
        name: str,
        url: str,
        feed_url: str = None,
        adapter_key: str = None,
        sync_config: dict = None,
        download_path: str = None,
    ):
        now = utc_now_iso()
        adapter_key = adapter_key or platform
        sync_config_str = json.dumps(sync_config or {"sync_mode": "fast"}, ensure_ascii=False)
        with self._connection() as conn:
            cursor = conn.cursor()
            cursor.execute("""
            INSERT INTO sources (
                id, platform, source_type, name, url, feed_url, adapter_key,
                sync_config, download_path, created_at, updated_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(id) DO UPDATE SET
                platform=excluded.platform,
                source_type=excluded.source_type,
                name=excluded.name,
                url=excluded.url,
                feed_url=excluded.feed_url,
                adapter_key=excluded.adapter_key,
                sync_config=COALESCE(sources.sync_config, excluded.sync_config),
                download_path=COALESCE(excluded.download_path, sources.download_path),
                updated_at=excluded.updated_at;
            """, (
                source_id, platform, source_type, name, url, feed_url, adapter_key,
                sync_config_str, download_path, now, now
            ))
            conn.commit()

    def get_sources(self):
        with self._connection() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM sources ORDER BY name ASC;")
            return [self._hydrate_source(dict(row)) for row in cursor.fetchall()]

    def get_source(self, source_id: str):
        with self._connection() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM sources WHERE id = ?;", (source_id,))
            row = cursor.fetchone()
            return self._hydrate_source(dict(row)) if row else None

    def delete_source(self, source_id: str):
        with self._connection() as conn:
            cursor = conn.cursor()
            cursor.execute("DELETE FROM sources WHERE id = ?;", (source_id,))
            self._remove_unused_source_accounts(cursor)
            conn.commit()

    def update_source_sync_time(self, source_id: str, sync_time: str):
        with self._connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                "UPDATE sources SET last_sync_time = ?, updated_at = ? WHERE id = ?;",
                (sync_time, utc_now_iso(), source_id),
            )
            conn.commit()

    def update_source_cursor(self, source_id: str, sync_cursor: str):
        with self._connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                "UPDATE sources SET sync_cursor = ?, updated_at = ? WHERE id = ?;",
                (sync_cursor, utc_now_iso(), source_id),
            )
            conn.commit()

    def update_source_status(self, source_id: str, status: str, last_error: str = None):
        item_count = None
        if status == "success":
            item_count = 0
        self.update_source_sync_status(source_id, status, error=last_error, item_count=item_count)

    def update_source_sync_status(self, source_id: str, status: str, error: str = None, item_count: int = None):
        if status not in {"never", "syncing", "success", "failed"}:
            raise ValueError(f"Invalid source sync status: {status}")

        now = utc_now_iso()
        with self._connection() as conn:
            cursor = conn.cursor()
            if status == "syncing":
                cursor.execute("""
                UPDATE sources
                SET last_sync_status = 'syncing',
                    last_sync_error = NULL,
                    sync_status = 'syncing',
                    last_error = NULL,
                    updated_at = ?
                WHERE id = ?;
                """, (now, source_id))
            elif status == "success":
                cursor.execute("""
                UPDATE sources
                SET last_sync_status = 'success',
                    last_sync_at = ?,
                    last_sync_error = NULL,
                    last_sync_item_count = COALESCE(?, last_sync_item_count, 0),
                    sync_status = 'success',
                    last_error = NULL,
                    updated_at = ?
                WHERE id = ?;
                """, (now, item_count, now, source_id))
            elif status == "failed":
                cursor.execute("""
                UPDATE sources
                SET last_sync_status = 'failed',
                    last_sync_error = ?,
                    sync_status = 'failed',
                    last_error = ?,
                    updated_at = ?
                WHERE id = ?;
                """, (error, error, now, source_id))
            else:
                cursor.execute("""
                UPDATE sources
                SET last_sync_status = 'never',
                    last_sync_at = NULL,
                    last_sync_error = NULL,
                    last_sync_item_count = COALESCE(?, 0),
                    sync_status = 'idle',
                    last_error = NULL,
                    updated_at = ?
                WHERE id = ?;
                """, (item_count, now, source_id))

            if cursor.rowcount == 0:
                raise ValueError(f"Source not found: {source_id}")
            conn.commit()

    def update_source_config(self, source_id: str, config: dict) -> bool:
        with self._connection() as conn:
            conn.execute("BEGIN IMMEDIATE")
            source = conn.execute(
                "SELECT platform, sync_config, download_path FROM sources WHERE id = ?", (source_id,)
            ).fetchone()
            if source is None:
                return False
            current = self._loads_json(source["sync_config"], {})
            if not isinstance(current, dict):
                current = {}
            for key in ("sync_mode", "custom_delay_min", "custom_delay_max", "custom_max_pages"):
                if key in config:
                    current[key] = config[key]
            conn.execute("""
                UPDATE sources SET sync_config = ?, download_path = ?, updated_at = ? WHERE id = ?
            """, (json.dumps(current, ensure_ascii=False),
                  config.get("download_path", source["download_path"]), utc_now_iso(), source_id))
            if config.get("credential") is not None:
                self._write_source_cookie(conn, source_id, source["platform"], config["credential"])
            return True

    def _hydrate_source(self, source: dict) -> dict:
        config = self._loads_json(source.get("sync_config"), {})
        account = self.get_source_account(source["id"])
        source["sync_config"] = config
        source["sync_mode"] = config.get("sync_mode", "fast")
        source["custom_delay_min"] = config.get("custom_delay_min", 1.0)
        source["custom_delay_max"] = config.get("custom_delay_max", 3.0)
        source["custom_max_pages"] = config.get("custom_max_pages", 5)
        source["account_id"] = account.get("id") if account else None
        source["credential_status"] = "configured" if account and account.get("credential_value") else "missing"
        source["resume_url"] = source.get("sync_cursor")
        source["last_sync_status"] = source.get("last_sync_status") or "never"
        source["last_sync_error"] = source.get("last_sync_error")
        source["last_sync_item_count"] = int(source.get("last_sync_item_count") or 0)
        return source

    # --- Accounts ---
    def upsert_source_cookie_account(self, source_id: str, platform: str, credential_value: str):
        with self._connection() as conn:
            return self._write_source_cookie(conn, source_id, platform, credential_value)

    @staticmethod
    def _write_source_cookie(conn, source_id: str, platform: str, credential_value: str):
        account_id = "account:{}:{}".format(
            platform,
            md5(f"{source_id}:{platform}:cookie".encode("utf-8")).hexdigest(),
        )
        now = utc_now_iso()
        conn.execute("""
            INSERT INTO accounts (
                id, platform, display_name, auth_type, credential_value,
                status, created_at, updated_at
            )
            VALUES (?, ?, ?, 'cookie', ?, 'active', ?, ?)
            ON CONFLICT(id) DO UPDATE SET
                credential_value=excluded.credential_value,
                updated_at=excluded.updated_at;
            """, (account_id, platform, f"{platform} cookie", credential_value or "", now, now))
        conn.execute("""
            INSERT OR IGNORE INTO source_accounts (source_id, account_id)
            VALUES (?, ?);
            """, (source_id, account_id))
        return account_id

    def get_source_account(self, source_id: str):
        with self._connection() as conn:
            cursor = conn.cursor()
            cursor.execute("""
            SELECT a.*
            FROM accounts a
            JOIN source_accounts sa ON a.id = sa.account_id
            WHERE sa.source_id = ?
            ORDER BY a.updated_at DESC
            LIMIT 1;
            """, (source_id,))
            row = cursor.fetchone()
            return dict(row) if row else None

    def upsert_platform_credential(self, platform: str, credential_value: str, auth_type: str = "cookie"):
        platform = platform.lower()
        if credential_value is None:
            credential_value = ""
        account_id = f"platform:{platform}:default"
        now = utc_now_iso()
        with self._connection() as conn:
            cursor = conn.cursor()
            cursor.execute("""
            INSERT INTO accounts (
                id, platform, display_name, auth_type, credential_value,
                status, created_at, updated_at
            )
            VALUES (?, ?, ?, ?, ?, 'active', ?, ?)
            ON CONFLICT(id) DO UPDATE SET
                auth_type=excluded.auth_type,
                credential_value=excluded.credential_value,
                status='active',
                updated_at=excluded.updated_at;
            """, (account_id, platform, f"{platform} default credential", auth_type, credential_value, now, now))
            conn.commit()
        return account_id

    def get_platform_credential(self, platform: str):
        with self._connection() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM accounts WHERE id = ?;", (f"platform:{platform.lower()}:default",))
            row = cursor.fetchone()
            return dict(row) if row else None

    def delete_platform_credential(self, platform: str):
        with self._connection() as conn:
            cursor = conn.cursor()
            cursor.execute("DELETE FROM accounts WHERE id = ?;", (f"platform:{platform.lower()}:default",))
            conn.commit()

    def backup_to(self, backup_path: str):
        with self._connection() as source:
            with closing(sqlite3.connect(backup_path)) as backup:
                source.backup(backup)

    # --- Items ---
    def get_item(self, item_id: str) -> Optional[dict]:
        with self._connection() as conn:
            cursor = conn.cursor()
            cursor.execute("""
            SELECT i.*, s.name as source_name, s.platform as source_platform,
                   COALESCE(st.is_read, 0) as is_read,
                   st.read_at as read_at,
                   COALESCE(st.is_later, 0) as is_later,
                   st.later_at as later_at,
                   st.updated_at as state_updated_at,
                   CASE WHEN EXISTS (
                       SELECT 1 FROM folder_items fi WHERE fi.item_id = i.id
                   ) THEN 1 ELSE 0 END as is_favorited
            FROM items i
            JOIN sources s ON i.source_id = s.id
            LEFT JOIN item_states st ON st.item_id = i.id
            WHERE i.id = ?;
            """, (item_id,))
            row = cursor.fetchone()
            return self._hydrate_item(dict(row)) if row else None

    def get_item_detail(self, item_id: str) -> Optional[dict]:
        item = self.get_item(item_id)
        if not item:
            return None

        with self._connection() as conn:
            cursor = conn.cursor()
            cursor.execute("""
            SELECT f.id, f.name
            FROM folders f
            JOIN folder_items fi ON f.id = fi.folder_id
            WHERE fi.item_id = ?
            ORDER BY f.name ASC;
            """, (item_id,))
            folders = [dict(row) for row in cursor.fetchall()]

        item["folders"] = folders
        item["is_favorited"] = bool(folders)
        return item

    def save_items(self, items: list[dict]) -> int:
        if not items:
            return 0
        now = utc_now_iso()
        changed = 0
        with self._connection() as conn:
            cursor = conn.cursor()
            for item in items:
                source_id = item.get("source_id")
                if not source_id:
                    raise ValueError(f"Item {item.get('id')} missing source_id")
                platform = item.get("platform")
                if not platform:
                    source = cursor.execute("SELECT platform FROM sources WHERE id = ?", (source_id,)).fetchone()
                    platform = source["platform"] if source else "unknown"
                cursor.execute("""
                INSERT INTO items (
                    id, source_id, platform, title, published_at, url, tags,
                    thumbnail_url, is_public, media_urls, summary, content,
                    created_at, updated_at
                )
                VALUES (?, ?, ?, ?, COALESCE(?, ?), ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET
                    source_id=excluded.source_id,
                    platform=excluded.platform,
                    title=excluded.title,
                    published_at=COALESCE(?, items.published_at),
                    url=excluded.url,
                    tags=excluded.tags,
                    thumbnail_url=excluded.thumbnail_url,
                    is_public=excluded.is_public,
                    media_urls=excluded.media_urls,
                    summary=excluded.summary,
                    content=excluded.content,
                    updated_at=excluded.updated_at
                WHERE (items.source_id, items.platform, items.title, items.url, items.tags,
                       items.thumbnail_url, items.is_public, items.media_urls, items.summary, items.content)
                   IS NOT
                      (excluded.source_id, excluded.platform, excluded.title, excluded.url, excluded.tags,
                       excluded.thumbnail_url, excluded.is_public, excluded.media_urls, excluded.summary, excluded.content)
                   OR (? IS NOT NULL AND items.published_at IS NOT excluded.published_at);
                """, (
                    item["id"],
                    source_id,
                    platform,
                    item["title"],
                    item["published_at"],
                    now,
                    item["url"],
                    item.get("tags"),
                    item.get("thumbnail_url"),
                    item.get("is_public", 1),
                    item.get("media_urls"),
                    item.get("summary"),
                    item.get("content"),
                    item.get("created_at") or now,
                    now,
                    item["published_at"],
                    item["published_at"],
                ))
                changed += cursor.rowcount
            conn.commit()
        return changed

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
    ):
        sql = """
        SELECT i.*, s.name as source_name, s.platform as source_platform,
               COALESCE(st.is_read, 0) as is_read,
               st.read_at as read_at,
               COALESCE(st.is_later, 0) as is_later,
               st.later_at as later_at,
               st.updated_at as state_updated_at,
               CASE WHEN EXISTS (
                   SELECT 1 FROM folder_items fi WHERE fi.item_id = i.id
               ) THEN 1 ELSE 0 END as is_favorited
        FROM items i
        JOIN sources s ON i.source_id = s.id
        LEFT JOIN item_states st ON st.item_id = i.id
        """
        params = []
        where_clauses = []

        indexed_terms = []
        for term in (query_str or "").split():
            if term.isascii() and term.isalnum():
                indexed_terms.append(f'"{term}"')
            else:
                # FTS drops punctuation and indexes unsegmented Chinese text as
                # one token. Match these keywords literally in each indexed field.
                fields = ("title", "tags", "summary", "content")
                matches = [f"instr(lower(i.{field}), lower(?)) > 0" for field in fields]
                params.extend([term] * len(fields))
                if term.isalnum():
                    # Keep FTS case and accent folding for other Unicode words.
                    matches.append("i.rowid IN (SELECT rowid FROM items_fts WHERE items_fts MATCH ?)")
                    params.append(f'"{term}"')
                where_clauses.append("(" + " OR ".join(matches) + ")")
        if indexed_terms:
            where_clauses.append("i.rowid IN (SELECT rowid FROM items_fts WHERE items_fts MATCH ?)")
            params.append(" AND ".join(indexed_terms))

        if source_id:
            where_clauses.append("i.source_id = ?")
            params.append(source_id)

        if platform and platform != "all":
            where_clauses.append("i.platform = ?")
            params.append(platform)

        if status and status != "all":
            if status == "unread":
                where_clauses.append("COALESCE(st.is_read, 0) = 0")
            elif status == "read":
                where_clauses.append("COALESCE(st.is_read, 0) = 1")
            elif status == "later":
                where_clauses.append("COALESCE(st.is_later, 0) = 1")
            elif status == "favorited":
                where_clauses.append("EXISTS (SELECT 1 FROM folder_items fi WHERE fi.item_id = i.id)")

        if start_date:
            where_clauses.append("datetime(i.published_at) >= datetime(?)")
            params.append(start_date)

        if end_date:
            if re.fullmatch(r"\d{4}-\d{2}-\d{2}", end_date):
                where_clauses.append("date(i.published_at) <= date(?)")
            else:
                where_clauses.append("datetime(i.published_at) <= datetime(?)")
            params.append(end_date)

        count_sql = """
        SELECT COUNT(*)
        FROM items i
        JOIN sources s ON i.source_id = s.id
        LEFT JOIN item_states st ON st.item_id = i.id
        """
        if where_clauses:
            where_sql = " WHERE " + " AND ".join(where_clauses)
            sql += where_sql
            count_sql += where_sql

        sql += " ORDER BY i.published_at DESC, i.id ASC LIMIT ? OFFSET ?"
        data_params = params + [limit, offset]

        with self._connection() as conn:
            cursor = conn.cursor()
            cursor.execute(count_sql, params)
            total_count = cursor.fetchone()[0]
            cursor.execute(sql, data_params)
            items = [self._hydrate_item(dict(row)) for row in cursor.fetchall()]
            return {"data": items, "total": total_count}

    def get_item_state(self, item_id: str) -> Optional[dict]:
        if not self.get_item(item_id):
            return None
        with self._connection() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM item_states WHERE item_id = ?;", (item_id,))
            row = cursor.fetchone()
            if not row:
                return {
                    "item_id": item_id,
                    "is_read": False,
                    "read_at": None,
                    "is_later": False,
                    "later_at": None,
                    "updated_at": None,
                }
            state = dict(row)
            state["is_read"] = bool(state.get("is_read"))
            state["is_later"] = bool(state.get("is_later"))
            return state

    def set_item_state(self, item_id: str, is_read: Optional[bool] = None, is_later: Optional[bool] = None) -> Optional[dict]:
        if not self.get_item(item_id):
            return None

        current = self.get_item_state(item_id) or {}
        now = utc_now_iso()
        next_is_read = bool(current.get("is_read", False)) if is_read is None else bool(is_read)
        next_is_later = bool(current.get("is_later", False)) if is_later is None else bool(is_later)
        read_at = current.get("read_at")
        later_at = current.get("later_at")

        if is_read is not None:
            read_at = now if is_read else None
        if is_later is not None:
            later_at = now if is_later else None

        with self._connection() as conn:
            cursor = conn.cursor()
            cursor.execute("""
            INSERT INTO item_states (item_id, is_read, read_at, is_later, later_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?)
            ON CONFLICT(item_id) DO UPDATE SET
                is_read=excluded.is_read,
                read_at=excluded.read_at,
                is_later=excluded.is_later,
                later_at=excluded.later_at,
                updated_at=excluded.updated_at;
            """, (
                item_id,
                1 if next_is_read else 0,
                read_at,
                1 if next_is_later else 0,
                later_at,
                now,
            ))
            conn.commit()
        return self.get_item_state(item_id)

    def mark_item_read(self, item_id: str, is_read: bool = True) -> Optional[dict]:
        return self.set_item_state(item_id, is_read=is_read)

    def mark_item_later(self, item_id: str, is_later: bool = True) -> Optional[dict]:
        return self.set_item_state(item_id, is_later=is_later)

    # --- Tasks ---
    def create_task(self, task_type: str, target_id: str = None, target_name: str = None, message: str = None) -> str:
        if task_type not in {"sync_source", "sync_all", "download_item"}:
            raise ValueError(f"Invalid task type: {task_type}")

        task_id = f"task:{uuid4().hex}"
        now = utc_now_iso()
        with self._connection() as conn:
            cursor = conn.cursor()
            cursor.execute("""
            INSERT INTO tasks (
                id, type, status, target_id, target_name, message, error,
                created_at, started_at, finished_at,
                progress_current, progress_total, progress_percent,
                bytes_downloaded, bytes_total
            )
            VALUES (?, ?, 'running', ?, ?, ?, NULL, ?, ?, NULL, 0, 0, 0, 0, 0);
            """, (task_id, task_type, target_id, target_name, message, now, now))
            conn.commit()
        return task_id

    def update_task_status(self, task_id: str, status: str, message: str = None, error: str = None):
        if status not in {"running", "success", "partial", "failed"}:
            raise ValueError(f"Invalid task status: {status}")

        now = utc_now_iso()
        with self._connection() as conn:
            cursor = conn.cursor()
            if status == "running":
                cursor.execute("""
                UPDATE tasks
                SET status = 'running',
                    message = COALESCE(?, message),
                    error = ?,
                    finished_at = NULL
                WHERE id = ?;
                """, (message, error, task_id))
            elif status == "success":
                cursor.execute("""
                UPDATE tasks
                SET status = 'success',
                    message = COALESCE(?, message),
                    error = NULL,
                    progress_percent = CASE
                        WHEN type = 'download_item' THEN 100
                        ELSE progress_percent
                    END,
                    finished_at = ?
                WHERE id = ?;
                """, (message, now, task_id))
            elif status == "partial":
                cursor.execute("""
                UPDATE tasks
                SET status = 'partial',
                    message = COALESCE(?, message),
                    error = ?,
                    progress_percent = CASE
                        WHEN type = 'download_item' THEN 100
                        ELSE progress_percent
                    END,
                    finished_at = ?
                WHERE id = ?;
                """, (message, error, now, task_id))
            else:
                cursor.execute("""
                UPDATE tasks
                SET status = 'failed',
                    message = COALESCE(?, message),
                    error = ?,
                    finished_at = ?
                WHERE id = ?;
                """, (message, error, now, task_id))

            if cursor.rowcount == 0:
                raise ValueError(f"Task not found: {task_id}")
            conn.commit()

    def update_task_progress(
        self,
        task_id: str,
        progress_current: int = None,
        progress_total: int = None,
        progress_percent: float = None,
        bytes_downloaded: int = None,
        bytes_total: int = None,
        current_file: str = None,
        output_path: str = None,
        message: str = None,
    ):
        updates = []
        params = []
        fields = {
            "progress_current": progress_current,
            "progress_total": progress_total,
            "progress_percent": progress_percent,
            "bytes_downloaded": bytes_downloaded,
            "bytes_total": bytes_total,
            "current_file": current_file,
            "output_path": output_path,
            "message": message,
        }
        for field, value in fields.items():
            if value is not None:
                updates.append(f"{field} = ?")
                params.append(value)

        if not updates:
            return

        params.append(task_id)
        with self._connection() as conn:
            cursor = conn.cursor()
            cursor.execute(f"""
            UPDATE tasks
            SET {", ".join(updates)}
            WHERE id = ?;
            """, params)
            if cursor.rowcount == 0:
                raise ValueError(f"Task not found: {task_id}")
            conn.commit()

    def list_tasks(self, limit: int = 50):
        safe_limit = max(1, min(int(limit or 50), 200))
        with self._connection() as conn:
            cursor = conn.cursor()
            cursor.execute("""
            SELECT *
            FROM tasks
            ORDER BY datetime(created_at) DESC, created_at DESC, rowid DESC
            LIMIT ?;
            """, (safe_limit,))
            return [dict(row) for row in cursor.fetchall()]

    def get_task(self, task_id: str):
        with self._connection() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM tasks WHERE id = ?;", (task_id,))
            row = cursor.fetchone()
            return dict(row) if row else None

    # --- Sync history ---
    def create_sync_history(
        self,
        source_id: str,
        source_name: str = None,
        platform: str = None,
        trigger_type: str = "sync_source",
        task_id: str = None,
        message: str = None,
    ) -> str:
        if trigger_type not in {"sync_source", "sync_all"}:
            raise ValueError(f"Invalid sync trigger type: {trigger_type}")

        history_id = f"sync_history:{uuid4().hex}"
        now = utc_now_iso()
        with self._connection() as conn:
            cursor = conn.cursor()
            cursor.execute("""
            INSERT INTO sync_history (
                id, source_id, source_name, platform, trigger_type, status,
                started_at, finished_at, changed_items_count, has_more,
                message, error, task_id
            )
            VALUES (?, ?, ?, ?, ?, 'running', ?, NULL, 0, 0, ?, NULL, ?);
            """, (history_id, source_id, source_name, platform, trigger_type, now, message, task_id))
            conn.commit()
        return history_id

    def finish_sync_history(
        self,
        history_id: str,
        status: str,
        changed_items_count: int = 0,
        has_more: bool = False,
        message: str = None,
        error: str = None,
    ):
        if status not in {"success", "failed"}:
            raise ValueError(f"Invalid sync history status: {status}")

        now = utc_now_iso()
        with self._connection() as conn:
            cursor = conn.cursor()
            cursor.execute("""
            UPDATE sync_history
            SET status = ?,
                finished_at = ?,
                changed_items_count = ?,
                has_more = ?,
                message = COALESCE(?, message),
                error = ?
            WHERE id = ?;
            """, (
                status,
                now,
                int(changed_items_count or 0),
                1 if has_more else 0,
                message,
                error,
                history_id,
            ))
            if cursor.rowcount == 0:
                raise ValueError(f"Sync history not found: {history_id}")
            conn.commit()

    def list_sync_history(self, source_id: str, limit: int = 50):
        safe_limit = max(1, min(int(limit or 50), 200))
        with self._connection() as conn:
            cursor = conn.cursor()
            cursor.execute("""
            SELECT *
            FROM sync_history
            WHERE source_id = ?
            ORDER BY datetime(started_at) DESC, started_at DESC, rowid DESC
            LIMIT ?;
            """, (source_id, safe_limit))
            rows = []
            for row in cursor.fetchall():
                entry = dict(row)
                entry["changed_items_count"] = int(entry.get("changed_items_count") or 0)
                entry["has_more"] = bool(entry.get("has_more"))
                rows.append(entry)
            return rows

    # --- Settings ---
    def get_setting(self, key: str, default: str = None) -> str:
        with self._connection() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT value FROM settings WHERE key = ?;", (key,))
            row = cursor.fetchone()
            return row["value"] if row else default

    def set_setting(self, key: str, value: str):
        with self._connection() as conn:
            cursor = conn.cursor()
            cursor.execute("""
            INSERT INTO settings (key, value)
            VALUES (?, ?)
            ON CONFLICT(key) DO UPDATE SET value=excluded.value;
            """, (key, value))
            conn.commit()

    # --- Folders ---
    def get_folders(self):
        with self._connection() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT id, name, created_at FROM folders ORDER BY created_at DESC;")
            return [dict(row) for row in cursor.fetchall()]

    def create_folder(self, name: str):
        with self._connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                "INSERT INTO folders (name, created_at) VALUES (?, ?);",
                (name, utc_now_iso()),
            )
            conn.commit()
            return cursor.lastrowid

    def delete_folder(self, folder_id: int):
        with self._connection() as conn:
            cursor = conn.cursor()
            cursor.execute("DELETE FROM folders WHERE id = ?;", (folder_id,))
            conn.commit()

    def add_item_to_folder(self, folder_id: int, item_id: str):
        with self._connection() as conn:
            cursor = conn.cursor()
            try:
                cursor.execute(
                    "INSERT OR IGNORE INTO folder_items (folder_id, item_id) VALUES (?, ?);",
                    (folder_id, item_id),
                )
            except sqlite3.IntegrityError:
                if not cursor.execute("SELECT 1 FROM folders WHERE id = ?", (folder_id,)).fetchone():
                    raise LookupError("Folder not found")
                if not cursor.execute("SELECT 1 FROM items WHERE id = ?", (item_id,)).fetchone():
                    raise LookupError("Item not found")
                raise
            conn.commit()

    def remove_item_from_folder(self, folder_id: int, item_id: str):
        with self._connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                "DELETE FROM folder_items WHERE folder_id = ? AND item_id = ?;",
                (folder_id, item_id),
            )
            conn.commit()

    def remove_item_from_all_folders(self, item_id: str) -> bool:
        with self._connection() as conn:
            conn.execute("DELETE FROM folder_items WHERE item_id = ?", (item_id,))
            return conn.execute("SELECT 1 FROM items WHERE id = ?", (item_id,)).fetchone() is not None

    def get_folder_items(self, folder_id: int):
        sql = """
        SELECT i.*, s.name as source_name, s.platform as source_platform,
               COALESCE(st.is_read, 0) as is_read,
               st.read_at as read_at,
               COALESCE(st.is_later, 0) as is_later,
               st.later_at as later_at,
               st.updated_at as state_updated_at,
               1 as is_favorited
        FROM items i
        JOIN sources s ON i.source_id = s.id
        JOIN folder_items fi ON i.id = fi.item_id
        LEFT JOIN item_states st ON st.item_id = i.id
        WHERE fi.folder_id = ?
        ORDER BY i.published_at DESC
        """
        with self._connection() as conn:
            cursor = conn.cursor()
            cursor.execute(sql, (folder_id,))
            return [self._hydrate_item(dict(row)) for row in cursor.fetchall()]

    @staticmethod
    def _hydrate_item(item: dict) -> dict:
        item["is_read"] = bool(item.get("is_read", 0))
        item["is_later"] = bool(item.get("is_later", 0))
        item["is_favorited"] = bool(item.get("is_favorited", 0))
        return item

    @staticmethod
    def _loads_json(value: str, default):
        if not value:
            return default
        try:
            return json.loads(value)
        except Exception:
            return default
