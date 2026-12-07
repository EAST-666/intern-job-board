# -*- coding: utf-8 -*-
"""数据库层：建表 + 获取连接。

设计要点（面试会问）：
1. 为什么要 raw_jobs 和 jobs 两张表？
   raw 存「抓下来那一刻的原始数据」，清洗规则改了可以重放；jobs 是清洗后的干净表，前端只查它。
2. 去重靠数据库唯一索引，不靠 Python 里判断（并发下更安全）。
3. runs 表记录每次采集：抓了几页、入了几条，出问题能倒查。
"""
import sqlite3
from pathlib import Path

DB_PATH = Path(__file__).resolve().parent / "data" / "jobs.db"

SCHEMA = """
CREATE TABLE IF NOT EXISTS raw_jobs (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    source      TEXT NOT NULL,            -- 来源站点，如 shixiseng
    source_id   TEXT NOT NULL,            -- 站点内的岗位 id
    page        INTEGER,
    payload     TEXT NOT NULL,            -- 原始 JSON（抓下来什么样就存什么样）
    fetched_at  TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
    UNIQUE (source, source_id, fetched_at)
);

CREATE TABLE IF NOT EXISTS jobs (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    source      TEXT NOT NULL,
    source_id   TEXT NOT NULL,
    company     TEXT NOT NULL,
    title       TEXT NOT NULL,
    city        TEXT,
    salary_min  REAL,                     -- 统一折算成「元/天」或「元/月」
    salary_max  REAL,
    salary_unit TEXT,                     -- day / month / unknown
    salary_text TEXT,                     -- 原始薪资字符串，保留可追溯
    direction   TEXT,                     -- 后端 / 测试 / 数据 / 爬虫 / 其他
    degree      TEXT,
    url         TEXT,
    jd_text     TEXT,
    first_seen  TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
    last_seen   TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
);

-- 唯一索引：同一站点的同一个岗位只存一条。INSERT OR IGNORE 依赖它去重。
CREATE UNIQUE INDEX IF NOT EXISTS ux_jobs_source ON jobs (source, source_id);
CREATE INDEX IF NOT EXISTS ix_jobs_direction ON jobs (direction);
CREATE INDEX IF NOT EXISTS ix_jobs_city ON jobs (city);

CREATE TABLE IF NOT EXISTS runs (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    started_at  TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
    finished_at TEXT,
    pages       INTEGER DEFAULT 0,
    fetched     INTEGER DEFAULT 0,
    inserted    INTEGER DEFAULT 0,
    updated     INTEGER DEFAULT 0,
    status      TEXT DEFAULT 'running',
    note        TEXT
);
"""


def get_conn() -> sqlite3.Connection:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    return conn


def init_db() -> None:
    conn = get_conn()
    try:
        conn.executescript(SCHEMA)
        conn.commit()
    finally:
        conn.close()


if __name__ == "__main__":
    init_db()
    print(f"建表完成：{DB_PATH}")
    conn = get_conn()
    for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name"):
        print("  table:", row["name"])
    conn.close()
