"""评论清洗：过滤纯表情/@好友/过短/广告引流评论。"""
import re

# 抖音表情形如 [捂脸][大笑]
EMOJI_TAG = re.compile(r"\[[^\[\]]{1,8}\]")
# 有效字符：中文、英文字母、数字
MEANINGFUL = re.compile(r"[一-鿿A-Za-z0-9]")


def _reason(text: str, ad_keywords) -> str | None:
    """返回过滤原因；None 表示保留。"""
    t = (text or "").strip()
    if not t:
        return "空评论"
    stripped = EMOJI_TAG.sub("", t)
    stripped = re.sub(r"@\S+", "", stripped)  # 去掉 @好友
    meaningful = MEANINGFUL.findall(stripped)
    if len(meaningful) < 2:
        return "纯表情或过短"
    for kw in ad_keywords or []:
        if kw in t:
            return f"疑似广告({kw})"
    return None


def run(db, config: dict):
    ad_keywords = (config.get("clean") or {}).get("ad_keywords") or []
    rows = db.conn.execute(
        "SELECT comment_id, content FROM comments WHERE is_valid = 1"
    ).fetchall()
    removed = 0
    for r in rows:
        reason = _reason(r["content"], ad_keywords)
        if reason:
            db.mark_comment_invalid(r["comment_id"], reason)
            removed += 1
    db.commit()
    s = db.stats()
    print(f"[清洗] 检查 {len(rows)} 条评论，过滤 {removed} 条，"
          f"剩余有效评论 {s['valid_comments']} 条")
