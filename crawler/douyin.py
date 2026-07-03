"""抖音网页版采集器。

原理：用 Playwright 驱动真实 Chromium 浏览器打开抖音网页版，像普通用户一样
搜索、滚动页面，同时拦截页面自己发出的 XHR 接口响应（搜索结果、评论列表），
从中提取结构化数据。这样无需逆向接口签名，稳定性最好。

首次运行会弹出浏览器要求扫码登录，登录状态保存在 data/browser_profile/，
之后运行自动复用。
"""
import random
import time
import urllib.parse

from playwright.sync_api import sync_playwright

# 抖音网页版接口特征（出现在这些路径的响应会被拦截解析）
SEARCH_API_PARTS = (
    "/aweme/v1/web/general/search/",
    "/aweme/v1/web/search/item/",
)
COMMENT_API_PART = "/aweme/v1/web/comment/list/"

HOME_URL = "https://www.douyin.com"
# 风控保护：延时下限不可低于 2 秒（写死，配置改小无效）
HARD_MIN_DELAY = 2.0


class DouyinCrawler:
    def __init__(self, config: dict, db, profile_dir="data/browser_profile"):
        self.cfg = config["crawl"]
        self.keywords = config["keywords"]
        self.db = db
        self.profile_dir = profile_dir
        self._search_payloads = []
        self._comment_payloads = []

    # ---------------- 基础设施 ----------------

    def _sleep(self):
        lo = max(HARD_MIN_DELAY, float(self.cfg.get("delay_min_seconds", 2.0)))
        hi = max(lo, float(self.cfg.get("delay_max_seconds", 5.0)))
        time.sleep(random.uniform(lo, hi))

    def _on_response(self, resp):
        url = resp.url
        try:
            if any(p in url for p in SEARCH_API_PARTS):
                self._search_payloads.append(resp.json())
            elif COMMENT_API_PART in url and "/reply" not in url:
                self._comment_payloads.append(resp.json())
        except Exception:
            # 非 JSON 响应或已被浏览器丢弃，忽略
            pass

    def _launch(self, p):
        ctx = p.chromium.launch_persistent_context(
            self.profile_dir,
            headless=False,  # 必须有界面：需要扫码登录，且无头模式易被风控
            viewport={"width": 1440, "height": 900},
            locale="zh-CN",
            args=["--disable-blink-features=AutomationControlled"],
        )
        ctx.on("response", self._on_response)
        return ctx

    def _is_logged_in(self, ctx) -> bool:
        try:
            cookies = ctx.cookies(HOME_URL)
        except Exception:
            return False
        return any(c["name"] == "sessionid" and c.get("value") for c in cookies)

    def _ensure_login(self, ctx, page):
        page.goto(HOME_URL, wait_until="domcontentloaded", timeout=60000)
        time.sleep(5)
        if self._is_logged_in(ctx):
            print("[登录] 检测到已登录，复用上次登录状态")
            return
        print("=" * 60)
        print("[登录] 请在弹出的浏览器窗口中用抖音 App 扫码登录")
        print("       （建议使用小号；最长等待 5 分钟）")
        print("=" * 60)
        deadline = time.time() + 300
        while time.time() < deadline:
            if self._is_logged_in(ctx):
                print("[登录] 登录成功，开始采集")
                time.sleep(3)
                return
            time.sleep(3)
        raise RuntimeError("等待扫码登录超时（5 分钟），请重新运行 python main.py crawl")

    # ---------------- 数据解析 ----------------

    @staticmethod
    def _extract_videos(payload, keyword):
        out = []
        for item in payload.get("data") or []:
            info = item.get("aweme_info")
            if not info or not info.get("aweme_id"):
                continue
            stats = info.get("statistics") or {}
            author = (info.get("author") or {}).get("nickname") or ""
            vid = str(info["aweme_id"])
            out.append({
                "video_id": vid,
                "keyword": keyword,
                "title": (info.get("desc") or "").strip(),
                "author": author,
                "publish_time": info.get("create_time") or 0,
                "digg_count": stats.get("digg_count") or 0,
                "comment_count": stats.get("comment_count") or 0,
                "share_count": stats.get("share_count") or 0,
                "collect_count": stats.get("collect_count") or 0,
                "url": f"https://www.douyin.com/video/{vid}",
            })
        return out

    @staticmethod
    def _extract_comments(payload, video_id):
        out = []
        for c in payload.get("comments") or []:
            if not c.get("cid"):
                continue
            # 合规：只保留评论文本与统计信息，不入库昵称/头像/用户主页
            out.append({
                "comment_id": str(c["cid"]),
                "video_id": video_id,
                "content": (c.get("text") or "").strip(),
                "digg_count": c.get("digg_count") or 0,
                "ip_location": c.get("ip_label") or "",
                "publish_time": c.get("create_time") or 0,
            })
        return out

    # ---------------- 采集流程 ----------------

    def _scroll_and_collect(self, page, payloads, extract, done, max_stagnant=6):
        """反复滚动页面，直到 done() 为真或连续多轮没有新数据。"""
        collected, stagnant, seen_payloads = [], 0, 0
        no_more = False
        while not done(collected) and stagnant < max_stagnant and not no_more:
            page.mouse.wheel(0, 2500)
            self._sleep()
            new = payloads[seen_payloads:]
            seen_payloads = len(payloads)
            got_new = False
            for pl in new:
                items = extract(pl)
                if items:
                    got_new = True
                    collected.extend(items)
                # 接口明确返回 has_more=0 表示后面没有了，提前结束
                if pl.get("has_more") == 0:
                    no_more = True
            stagnant = 0 if got_new else stagnant + 1
        return collected

    def _search_keyword(self, page, keyword):
        scan_limit = int(self.cfg.get("scan_limit_per_keyword", 300))
        min_digg = int(self.cfg.get("min_digg", 5000))
        self._search_payloads.clear()
        url = f"{HOME_URL}/search/{urllib.parse.quote(keyword)}?type=video"
        page.goto(url, wait_until="domcontentloaded", timeout=60000)
        self._sleep()
        videos = self._scroll_and_collect(
            page,
            self._search_payloads,
            lambda pl: self._extract_videos(pl, keyword),
            done=lambda got: len(got) >= scan_limit,
        )
        # 去重 + 过滤热度阈值
        uniq = {v["video_id"]: v for v in videos}
        hot = [v for v in uniq.values() if v["digg_count"] >= min_digg]
        for v in hot:
            self.db.upsert_video(v)
        print(f"[搜索] {keyword}: 浏览 {len(uniq)} 条结果，"
              f"点赞≥{min_digg} 的 {len(hot)} 条已入库")

    def _crawl_video_comments(self, page, video):
        max_n = int(self.cfg.get("max_comments_per_video", 500))
        self._comment_payloads.clear()
        vid = video["video_id"]
        try:
            page.goto(video["url"], wait_until="domcontentloaded", timeout=60000)
        except Exception as e:
            print(f"[评论] 打开视频失败 {vid}: {e}")
            self.db.mark_comments_crawled(vid, 0)
            return
        self._sleep()
        comments = self._scroll_and_collect(
            page,
            self._comment_payloads,
            lambda pl: self._extract_comments(pl, vid),
            done=lambda got: len(got) >= max_n,
        )
        uniq = {c["comment_id"]: c for c in comments}
        for c in list(uniq.values())[:max_n]:
            self.db.upsert_comment(c)
        self.db.commit()
        self.db.mark_comments_crawled(vid, len(uniq))
        title = (video["title"] or "")[:30]
        print(f"[评论] {title}... 采集 {len(uniq)} 条")

    def run(self, skip_search=False):
        with sync_playwright() as p:
            ctx = self._launch(p)
            page = ctx.pages[0] if ctx.pages else ctx.new_page()
            try:
                self._ensure_login(ctx, page)

                if not skip_search:
                    print(f"\n===== 第一步：搜索 {len(self.keywords)} 个关键词 =====")
                    for kw in self.keywords:
                        self._search_keyword(page, kw)

                print("\n===== 第二步：采集热门视频评论 =====")
                per_kw = int(self.cfg.get("top_videos_per_keyword", 100))
                run_cap = int(self.cfg.get("max_videos_per_run", 200))
                pending = self.db.videos_pending_comments(
                    int(self.cfg.get("min_digg", 5000)),
                    limit=per_kw * len(self.keywords),
                )[:run_cap]
                print(f"待采集评论的视频：{len(pending)} 条（断点续爬，已采集的自动跳过）")
                for i, v in enumerate(pending, 1):
                    print(f"({i}/{len(pending)}) ", end="")
                    self._crawl_video_comments(page, dict(v))

                s = self.db.stats()
                print(f"\n[完成] 累计视频 {s['videos']} 条 / 评论 {s['comments']} 条")
                if len(pending) >= run_cap:
                    print("[提示] 已达单次运行上限，再次运行 python main.py crawl "
                          "--skip-search 可继续采集剩余视频的评论")
            finally:
                ctx.close()
