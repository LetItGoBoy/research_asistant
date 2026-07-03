"""SQLite 存储层：视频、评论、分析结果三张表。"""
import sqlite3
import time
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS videos (
    video_id        TEXT PRIMARY KEY,
    keyword         TEXT,
    title           TEXT,
    author          TEXT,
    publish_time    INTEGER,
    digg_count      INTEGER DEFAULT 0,
    comment_count   INTEGER DEFAULT 0,
    share_count     INTEGER DEFAULT 0,
    collect_count   INTEGER DEFAULT 0,
    url             TEXT,
    comments_crawled INTEGER DEFAULT 0,
    crawled_at      INTEGER
);

CREATE TABLE IF NOT EXISTS comments (
    comment_id      TEXT PRIMARY KEY,
    video_id        TEXT,
    content         TEXT,
    digg_count      INTEGER DEFAULT 0,
    ip_location     TEXT,
    publish_time    INTEGER,
    is_valid        INTEGER DEFAULT 1,
    invalid_reason  TEXT,
    crawled_at      INTEGER
);
CREATE INDEX IF NOT EXISTS idx_comments_video ON comments(video_id);

CREATE TABLE IF NOT EXISTS analysis (
    comment_id      TEXT PRIMARY KEY,
    topic           TEXT,
    sentiment       TEXT,
    is_pain         INTEGER DEFAULT 0,
    pain_summary    TEXT,
    analyzed_at     INTEGER
);
"""


class DB:
    def __init__(self, path="data/douyin.db"):
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(path)
        self.conn.row_factory = sqlite3.Row
        self.conn.executescript(SCHEMA)
        self.conn.commit()

    # ---------- 视频 ----------

    def upsert_video(self, v: dict):
        self.conn.execute(
            """INSERT INTO videos
               (video_id, keyword, title, author, publish_time,
                digg_count, comment_count, share_count, collect_count, url, crawled_at)
               VALUES (:video_id, :keyword, :title, :author, :publish_time,
                       :digg_count, :comment_count, :share_count, :collect_count, :url, :crawled_at)
               ON CONFLICT(video_id) DO UPDATE SET
                 digg_count=excluded.digg_count,
                 comment_count=excluded.comment_count,
                 share_count=excluded.share_count,
                 collect_count=excluded.collect_count""",
            {**v, "crawled_at": int(time.time())},
        )
        self.conn.commit()

    def videos_pending_comments(self, min_digg: int, limit: int):
        """还没采集过评论、且点赞达标的视频，按点赞数从高到低。"""
        return self.conn.execute(
            """SELECT * FROM videos
               WHERE comments_crawled = 0 AND digg_count >= ?
               ORDER BY digg_count DESC LIMIT ?""",
            (min_digg, limit),
        ).fetchall()

    def mark_comments_crawled(self, video_id: str, n: int):
        self.conn.execute(
            "UPDATE videos SET comments_crawled = 1 WHERE video_id = ?", (video_id,)
        )
        self.conn.commit()

    # ---------- 评论 ----------

    def upsert_comment(self, c: dict):
        self.conn.execute(
            """INSERT OR IGNORE INTO comments
               (comment_id, video_id, content, digg_count, ip_location, publish_time, crawled_at)
               VALUES (:comment_id, :video_id, :content, :digg_count, :ip_location,
                       :publish_time, :crawled_at)""",
            {**c, "crawled_at": int(time.time())},
        )

    def commit(self):
        self.conn.commit()

    def mark_comment_invalid(self, comment_id: str, reason: str):
        self.conn.execute(
            "UPDATE comments SET is_valid = 0, invalid_reason = ? WHERE comment_id = ?",
            (reason, comment_id),
        )

    def valid_unanalyzed_comments(self, only_local_provinces=None):
        """有效且尚未分析的评论，带视频标题。"""
        sql = """SELECT c.comment_id, c.content, c.digg_count, c.ip_location, v.title
                 FROM comments c
                 JOIN videos v ON v.video_id = c.video_id
                 LEFT JOIN analysis a ON a.comment_id = c.comment_id
                 WHERE c.is_valid = 1 AND a.comment_id IS NULL"""
        rows = self.conn.execute(sql).fetchall()
        if only_local_provinces:
            rows = [
                r for r in rows
                if any(p in (r["ip_location"] or "") for p in only_local_provinces)
            ]
        return rows

    def save_analysis(self, comment_id, topic, sentiment, is_pain, pain_summary):
        self.conn.execute(
            """INSERT OR REPLACE INTO analysis
               (comment_id, topic, sentiment, is_pain, pain_summary, analyzed_at)
               VALUES (?, ?, ?, ?, ?, ?)""",
            (comment_id, topic, sentiment, int(is_pain), pain_summary, int(time.time())),
        )

    # ---------- 统计 ----------

    def stats(self) -> dict:
        q = lambda sql, args=(): self.conn.execute(sql, args).fetchone()[0]
        return {
            "videos": q("SELECT COUNT(*) FROM videos"),
            "videos_with_comments": q(
                "SELECT COUNT(*) FROM videos WHERE comments_crawled = 1"
            ),
            "comments": q("SELECT COUNT(*) FROM comments"),
            "valid_comments": q("SELECT COUNT(*) FROM comments WHERE is_valid = 1"),
            "analyzed": q("SELECT COUNT(*) FROM analysis"),
            "pain_comments": q("SELECT COUNT(*) FROM analysis WHERE is_pain = 1"),
        }
