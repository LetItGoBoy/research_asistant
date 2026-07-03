"""呼伦贝尔抖音痛点分析助手 — 命令行入口。

用法：
  python main.py crawl                # 采集（首次会弹浏览器扫码登录）
  python main.py crawl --skip-search  # 跳过搜索，只继续采集剩余视频的评论
  python main.py clean                # 清洗评论
  python main.py analyze              # LLM 痛点标注 + 归纳（需 ARK_API_KEY）
  python main.py report               # 生成 Markdown/HTML 报告
  python main.py export               # 导出 Excel
  python main.py all                  # clean + analyze + report 一条龙
"""
import argparse
import sys

import yaml

from storage.db import DB

# Windows 控制台默认 GBK，强制 UTF-8 避免中文输出乱码
if sys.stdout.encoding and sys.stdout.encoding.lower() not in ("utf-8", "utf8"):
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")


def load_config(path="config.yaml") -> dict:
    with open(path, encoding="utf-8") as f:
        return yaml.safe_load(f)


def main():
    parser = argparse.ArgumentParser(description="呼伦贝尔抖音痛点分析助手")
    sub = parser.add_subparsers(dest="cmd", required=True)
    p_crawl = sub.add_parser("crawl", help="采集视频与评论")
    p_crawl.add_argument("--skip-search", action="store_true",
                         help="跳过关键词搜索，只继续采集评论（断点续爬）")
    sub.add_parser("clean", help="清洗评论")
    sub.add_parser("analyze", help="LLM 痛点标注与归纳")
    sub.add_parser("report", help="生成报告")
    sub.add_parser("export", help="导出 Excel")
    sub.add_parser("all", help="clean + analyze + report")
    args = parser.parse_args()

    config = load_config()
    db = DB()

    if args.cmd == "crawl":
        from crawler.douyin import DouyinCrawler
        DouyinCrawler(config, db).run(skip_search=args.skip_search)
    elif args.cmd == "clean":
        from cleaner import clean
        clean.run(db, config)
    elif args.cmd == "analyze":
        from analyzer import pain_points
        pain_points.annotate(db, config)
        pain_points.summarize(db, config)
    elif args.cmd == "report":
        from report import generate
        generate.run(db)
    elif args.cmd == "export":
        from report import generate
        generate.export_excel(db)
    elif args.cmd == "all":
        from cleaner import clean
        from analyzer import pain_points
        from report import generate
        clean.run(db, config)
        pain_points.annotate(db, config)
        pain_points.summarize(db, config)
        generate.run(db)
        generate.export_excel(db)


if __name__ == "__main__":
    main()
