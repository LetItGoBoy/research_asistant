"""报告生成：读取 pain_summary.json 与数据库统计，输出 Markdown 与 HTML 报告。"""
import html
import json
import time
from pathlib import Path


def _load_summary(path="data/pain_summary.json"):
    p = Path(path)
    if not p.exists():
        raise SystemExit("缺少 data/pain_summary.json，请先运行 python main.py analyze")
    return json.loads(p.read_text(encoding="utf-8"))


def _markdown(summary, stats) -> str:
    lines = [
        "# 呼伦贝尔抖音用户痛点分析报告",
        f"\n生成时间：{time.strftime('%Y-%m-%d %H:%M')}",
        "\n## 一、数据概览\n",
        f"- 采集视频：{stats['videos']} 条（已采评论 {stats['videos_with_comments']} 条）",
        f"- 采集评论：{stats['comments']} 条，清洗后有效 {stats['valid_comments']} 条",
        f"- 完成标注：{stats['analyzed']} 条，其中痛点评论 {stats['pain_comments']} 条",
        "\n## 二、整体概述\n",
        summary.get("overview", ""),
        "\n## 三、痛点排行榜\n",
    ]
    for i, p in enumerate(summary.get("pain_points", []), 1):
        lines += [
            f"### {i}. {p.get('title', '')}（严重程度：{p.get('severity', '-')}）\n",
            f"- **话题**：{p.get('topic', '-')} | **人群**：{p.get('group', '-')}"
            f" | **估算提及**：{p.get('mentions', '-')} 条",
            f"- **描述**：{p.get('description', '')}",
            "- **典型评论**：",
        ]
        lines += [f"  > {e}" for e in p.get("evidence", [])]
        if p.get("suggestion"):
            lines.append(f"- **建议**：{p['suggestion']}")
        lines.append("")
    lines += [
        "## 四、本地用户 vs 游客\n",
        summary.get("local_vs_tourist", ""),
        "\n## 五、话题分布明细\n",
        "| 话题 | 人群 | 评论数 | 负面数 | 痛点数 |",
        "|---|---|---|---|---|",
    ]
    for s in summary.get("_topic_stats", []):
        lines.append(
            f"| {s['话题']} | {s['组']} | {s['total']} | {s['negative']} | {s['pain']} |"
        )
    lines += [
        "\n---\n",
        "*数据来源：抖音公开评论，仅供研究参考。评论引用已去除个人身份信息。*",
    ]
    return "\n".join(lines)


def _html(summary, stats) -> str:
    esc = html.escape
    sev_color = {"高": "#d64541", "中": "#e08e0b", "低": "#7f8c8d"}
    cards = []
    for i, p in enumerate(summary.get("pain_points", []), 1):
        quotes = "".join(
            f"<blockquote>{esc(e)}</blockquote>" for e in p.get("evidence", [])
        )
        sev = p.get("severity", "-")
        cards.append(f"""
<div class="card">
  <h3>{i}. {esc(p.get('title', ''))}
    <span class="sev" style="background:{sev_color.get(sev, '#7f8c8d')}">{esc(sev)}</span></h3>
  <p class="meta">话题：{esc(p.get('topic', '-'))} ｜ 人群：{esc(p.get('group', '-'))}
     ｜ 估算提及：{esc(str(p.get('mentions', '-')))} 条</p>
  <p>{esc(p.get('description', ''))}</p>
  {quotes}
  <p class="sug">💡 {esc(p.get('suggestion', ''))}</p>
</div>""")

    # 话题分布条形图（纯 CSS）
    tstats = summary.get("_topic_stats", [])
    max_pain = max((s["pain"] for s in tstats), default=1) or 1
    bars = "".join(
        f"""<div class="bar-row"><span class="bar-label">{html.escape(s['话题'])}·{html.escape(s['组'])}</span>
<div class="bar-track"><div class="bar" style="width:{int(s['pain'] / max_pain * 100)}%"></div></div>
<span class="bar-num">{s['pain']}</span></div>"""
        for s in tstats if s["pain"] > 0
    )

    return f"""<meta charset="utf-8">
<title>呼伦贝尔抖音用户痛点分析报告</title>
<style>
body{{font-family:"Microsoft YaHei",system-ui,sans-serif;max-width:860px;margin:0 auto;
     padding:24px;line-height:1.7;color:#2c3e50;background:#f7f8fa}}
h1{{border-bottom:3px solid #3a7bd5;padding-bottom:8px}}
.card{{background:#fff;border-radius:10px;padding:16px 20px;margin:14px 0;
      box-shadow:0 1px 4px rgba(0,0,0,.08)}}
.card h3{{margin:0 0 6px}}
.sev{{color:#fff;font-size:12px;padding:2px 10px;border-radius:10px;margin-left:8px;vertical-align:middle}}
.meta{{color:#7f8c8d;font-size:13px;margin:4px 0}}
blockquote{{margin:6px 0;padding:6px 12px;background:#f0f4f8;border-left:3px solid #3a7bd5;
           border-radius:4px;font-size:14px;color:#555}}
.sug{{color:#1a7a4a;font-size:14px}}
.stats{{display:flex;gap:12px;flex-wrap:wrap;margin:16px 0}}
.stat{{background:#fff;border-radius:10px;padding:12px 18px;box-shadow:0 1px 4px rgba(0,0,0,.08)}}
.stat b{{font-size:22px;display:block;color:#3a7bd5}}
.bar-row{{display:flex;align-items:center;gap:8px;margin:4px 0;font-size:13px}}
.bar-label{{width:150px;text-align:right;color:#555;flex-shrink:0}}
.bar-track{{flex:1;background:#e8ecf1;border-radius:4px;height:16px}}
.bar{{background:#3a7bd5;height:16px;border-radius:4px}}
.bar-num{{width:44px;color:#7f8c8d}}
footer{{color:#95a5a6;font-size:12px;margin-top:28px}}
</style>
<h1>呼伦贝尔抖音用户痛点分析报告</h1>
<p>生成时间：{time.strftime('%Y-%m-%d %H:%M')}</p>
<div class="stats">
  <div class="stat"><b>{stats['videos']}</b>采集视频</div>
  <div class="stat"><b>{stats['valid_comments']}</b>有效评论</div>
  <div class="stat"><b>{stats['pain_comments']}</b>痛点评论</div>
  <div class="stat"><b>{len(summary.get('pain_points', []))}</b>归纳痛点</div>
</div>
<h2>整体概述</h2>
<div class="card"><p>{esc(summary.get('overview', ''))}</p></div>
<h2>痛点排行榜</h2>
{''.join(cards)}
<h2>本地用户 vs 游客</h2>
<div class="card"><p>{esc(summary.get('local_vs_tourist', ''))}</p></div>
<h2>痛点数量分布（按话题×人群）</h2>
<div class="card">{bars}</div>
<footer>数据来源：抖音公开评论，仅供研究参考。评论引用已去除个人身份信息。</footer>
"""


def run(db, out_dir="data"):
    summary = _load_summary()
    stats = db.stats()
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    (out / "report.md").write_text(_markdown(summary, stats), encoding="utf-8")
    (out / "report.html").write_text(_html(summary, stats), encoding="utf-8")
    print(f"[报告] 已生成 {out / 'report.md'} 和 {out / 'report.html'}"
          "（用浏览器打开 HTML 版查看）")


def export_excel(db, out_path="data/export.xlsx"):
    import pandas as pd

    videos = pd.read_sql("SELECT * FROM videos ORDER BY digg_count DESC", db.conn)
    comments = pd.read_sql(
        """SELECT c.*, a.topic, a.sentiment, a.is_pain, a.pain_summary
           FROM comments c LEFT JOIN analysis a ON a.comment_id = c.comment_id
           ORDER BY c.digg_count DESC""",
        db.conn,
    )
    with pd.ExcelWriter(out_path, engine="openpyxl") as w:
        videos.to_excel(w, sheet_name="视频", index=False)
        comments.to_excel(w, sheet_name="评论", index=False)
    print(f"[导出] 已导出 {out_path}（视频 {len(videos)} 条 / 评论 {len(comments)} 条）")
