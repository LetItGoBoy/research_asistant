"""痛点分析：两步走。

第一步 annotate：评论分批送入豆包，逐条打标（话题/情感/是否痛点/痛点摘要）。
第二步 summarize：汇总所有痛点，按「本地(内蒙古IP) vs 游客」两组，
让 LLM 输出痛点排行榜 + 典型评论佐证，保存为 data/pain_summary.json。
"""
import json
from pathlib import Path

from .llm import LLMClient, extract_json

TOPICS = [
    "旅游体验", "物价消费", "交通出行", "供暖与基础设施",
    "就业收入", "医疗教育", "政务服务", "环境治理", "其他",
]

ANNOTATE_SYSTEM = f"""你是一名舆情分析师，分析抖音上呼伦贝尔相关视频的评论。
对输入的每条评论，输出以下字段：
- i: 评论序号（与输入一致）
- topic: 话题分类，必须从以下选项中选一个：{"、".join(TOPICS)}
- senti: 情感倾向，"正面"/"中性"/"负面" 之一
- pain: 是否反映了用户的真实痛点/抱怨/未被满足的需求（true/false）。
  注意：单纯骂人、玩梗、与呼伦贝尔无关的内容不算痛点
- summary: 若 pain 为 true，用一句话概括这个痛点（15字以内，如"景区物价过高"）；否则为空字符串

只输出 JSON 数组，不要任何其他文字。示例：
[{{"i": 1, "topic": "旅游体验", "senti": "负面", "pain": true, "summary": "景区厕所太少"}}]"""

SUMMARIZE_SYSTEM = """你是一名资深舆情分析师。下面是从呼伦贝尔相关抖音视频评论中
提取的痛点数据（已按"本地用户(内蒙古IP)"和"游客(外地IP)"分组，附带话题分布统计
和高赞痛点评论样本）。请综合归纳，输出 JSON（不要其他文字）：

{
  "overview": "整体情况概述（200字以内）",
  "pain_points": [
    {
      "title": "痛点名称（10字以内）",
      "topic": "所属话题",
      "severity": "高/中/低",
      "group": "本地/游客/两者",
      "mentions": 估算提及条数(整数),
      "description": "痛点详细描述（100字以内）",
      "evidence": ["原样引用的典型评论1", "典型评论2", "典型评论3"],
      "suggestion": "针对性建议（60字以内）"
    }
  ],
  "local_vs_tourist": "本地用户与游客关注点差异分析（200字以内）"
}

要求：pain_points 按严重程度和提及量综合排序，最多 15 个；
evidence 必须来自输入中的真实评论原文，不得编造。"""


def _batch(lst, n):
    for i in range(0, len(lst), n):
        yield lst[i:i + n]


def annotate(db, config: dict):
    llm_cfg = config["llm"]
    only_local = (config.get("analysis") or {}).get("only_local_ip", False)
    provinces = (config.get("clean") or {}).get("local_provinces") or ["内蒙古"]
    rows = db.valid_unanalyzed_comments(provinces if only_local else None)
    if not rows:
        print("[分析] 没有待分析的评论（可能已全部分析过）")
        return
    total_chars = sum(len(r["content"] or "") for r in rows)
    print(f"[分析] 待标注评论 {len(rows)} 条，约 {total_chars // 500 + 1} 万字符，"
          f"预计消耗 token 约 {total_chars * 2 // 10000 + 1} 万（输入+输出）")

    client = LLMClient(llm_cfg)
    batch_size = int(llm_cfg.get("batch_size", 60))
    done = 0
    for batch in _batch(rows, batch_size):
        payload = [
            {"i": idx, "评论": (r["content"] or "")[:200],
             "视频": (r["title"] or "")[:40], "IP": r["ip_location"] or "未知"}
            for idx, r in enumerate(batch, 1)
        ]
        reply = client.chat(
            ANNOTATE_SYSTEM,
            json.dumps(payload, ensure_ascii=False),
        )
        try:
            results = extract_json(reply)
        except ValueError as e:
            print(f"[分析] 跳过一批（解析失败）：{e}")
            continue
        by_i = {int(r.get("i", -1)): r for r in results if isinstance(r, dict)}
        for idx, row in enumerate(batch, 1):
            r = by_i.get(idx)
            if not r:
                continue
            topic = r.get("topic") if r.get("topic") in TOPICS else "其他"
            db.save_analysis(
                row["comment_id"], topic,
                r.get("senti") or "中性",
                bool(r.get("pain")),
                (r.get("summary") or "")[:50],
            )
        db.commit()
        done += len(batch)
        print(f"[分析] 进度 {done}/{len(rows)}")
    s = db.stats()
    print(f"[分析] 标注完成：{s['analyzed']} 条已分析，"
          f"其中痛点评论 {s['pain_comments']} 条")


def _group_of(ip_location: str, provinces) -> str:
    return "本地" if any(p in (ip_location or "") for p in provinces) else "游客"


def summarize(db, config: dict, out_path="data/pain_summary.json"):
    provinces = (config.get("clean") or {}).get("local_provinces") or ["内蒙古"]
    rows = db.conn.execute(
        """SELECT c.content, c.digg_count, c.ip_location,
                  a.topic, a.sentiment, a.is_pain, a.pain_summary, v.title
           FROM analysis a
           JOIN comments c ON c.comment_id = a.comment_id
           JOIN videos v ON v.video_id = c.video_id"""
    ).fetchall()
    if not rows:
        print("[汇总] 没有分析数据，请先运行 python main.py analyze")
        return

    # 话题 x 分组 统计
    topic_stats: dict = {}
    pains = []
    for r in rows:
        grp = _group_of(r["ip_location"], provinces)
        key = (r["topic"], grp)
        st = topic_stats.setdefault(key, {"total": 0, "negative": 0, "pain": 0})
        st["total"] += 1
        if r["sentiment"] == "负面":
            st["negative"] += 1
        if r["is_pain"]:
            st["pain"] += 1
            pains.append({
                "评论": (r["content"] or "")[:100],
                "点赞": r["digg_count"],
                "组": grp,
                "话题": r["topic"],
                "痛点": r["pain_summary"],
                "视频": (r["title"] or "")[:40],
            })

    pains.sort(key=lambda x: x["点赞"], reverse=True)
    stats_view = [
        {"话题": t, "组": g, **v}
        for (t, g), v in sorted(topic_stats.items(), key=lambda kv: -kv[1]["pain"])
    ]
    user_input = json.dumps(
        {"话题分布统计": stats_view, "高赞痛点评论样本": pains[:400]},
        ensure_ascii=False,
    )

    client = LLMClient(config["llm"])
    print(f"[汇总] 痛点评论共 {len(pains)} 条，取高赞前 400 条送入 LLM 归纳…")
    reply = client.chat(SUMMARIZE_SYSTEM, user_input)
    summary = extract_json(reply)
    summary["_topic_stats"] = stats_view
    summary["_pain_total"] = len(pains)

    Path(out_path).parent.mkdir(parents=True, exist_ok=True)
    Path(out_path).write_text(
        json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(f"[汇总] 痛点归纳完成，已保存 {out_path}，"
          f"共 {len(summary.get('pain_points', []))} 个痛点")
