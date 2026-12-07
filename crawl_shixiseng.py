# -*- coding: utf-8 -*-
"""实习僧公开页面采集（Playwright 驱动本机 Chrome，两段式）。

第一段：搜索列表页，拿到岗位标题 / 公司 / 详情链接。
第二段：逐个打开详情页，拿薪资 / 城市 / 学历 / 周天数 / 实习月数 / JD 正文。

列表页的薪资是图标字体（私用区字符），所以必须进详情页读 `.job_money`。

用法：
    python crawl_shixiseng.py --keyword Python --pages 1 --limit 3   # 试抓
    python crawl_shixiseng.py --pages 3                              # 按默认词表抓
输出：
    data/raw_shixiseng.json   逐条累积（可断点续抓，按 link 去重）
"""
from __future__ import annotations

import argparse
import json
import logging
import os
import random
import re
import sys
import time
from datetime import datetime, timezone
from urllib.parse import quote

from playwright.sync_api import sync_playwright

BASE = "https://www.shixiseng.com/interns"
DETAIL = "https://www.shixiseng.com"
OUT_DIR = os.path.join(os.path.dirname(__file__), "data")
OUT_FILE = os.path.join(OUT_DIR, "raw_shixiseng.json")

DEFAULT_KEYWORDS = ["Python", "后端", "开发", "测试", "数据", "爬虫", "算法", "运维"]
DEFAULT_CITY = "杭州"
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")

PUA = re.compile(r"[\ue000-\uf8ff]")

LOG_DIR = os.path.join(os.path.dirname(__file__), "logs")
os.makedirs(LOG_DIR, exist_ok=True)
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(message)s",
    handlers=[logging.FileHandler(os.path.join(LOG_DIR, "crawl.log"), encoding="utf-8"),
              logging.StreamHandler()],
)
log = logging.getLogger("crawl")


def clean(text: str) -> str:
    """去掉图标字体的私用区字符和多余空白。"""
    return re.sub(r"\s+", " ", PUA.sub("", text or "")).strip()


def load_existing() -> list[dict]:
    if not os.path.exists(OUT_FILE):
        return []
    with open(OUT_FILE, encoding="utf-8") as f:
        return json.load(f)


def save(rows: list[dict]) -> None:
    os.makedirs(OUT_DIR, exist_ok=True)
    tmp = OUT_FILE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(rows, f, ensure_ascii=False, indent=1)
    os.replace(tmp, OUT_FILE)


def collect_links(page, keywords: list[str], city: str, pages: int) -> list[dict]:
    """第一段：列表页 → [{title, company, link, keyword}]。"""
    found: list[dict] = []
    for kw in keywords:
        for no in range(1, pages + 1):
            url = f"{BASE}?keyword={quote(kw)}&city={quote(city)}&page={no}"
            try:
                page.goto(url, timeout=30000, wait_until="domcontentloaded")
                page.wait_for_timeout(random.randint(1200, 2200))
                page.mouse.wheel(0, random.randint(600, 1200))
                page.wait_for_timeout(random.randint(400, 800))
                cards = page.query_selector_all(".intern-item")
            except Exception as exc:
                log.info(f"[warn] 列表 {kw} p{no} 失败: {type(exc).__name__}: {exc}")
                continue

            got = 0
            for card in cards:
                a = card.query_selector(".intern-detail__job a.title, a.title")
                if not a:
                    continue
                link = a.get_attribute("href") or ""
                if link.startswith("/"):
                    link = DETAIL + link
                title = clean(a.inner_text())
                comp_el = card.query_selector(".intern-detail__company .title, .intern-detail__company a")
                company = clean(comp_el.inner_text()) if comp_el else ""
                if title and link:
                    found.append({"title": title, "company": company, "link": link, "keyword": kw})
                    got += 1
            log.info(f"[list] {kw} p{no}: {got} 条")
            time.sleep(random.uniform(1.0, 2.2))
    return found


def parse_detail(page) -> dict:
    """第二段：详情页 → 薪资/城市/学历/周天/月数/JD。"""
    def text(sel: str) -> str:
        el = page.query_selector(sel)
        return clean(el.inner_text()) if el else ""

    h1 = page.query_selector("h1")
    title = clean(h1.inner_text()) if h1 else ""
    if not title:
        title = clean(page.title()).split("实习招聘")[0]

    return {
        "title": title,
        "salary_raw": text(".job_money"),
        "city": text(".job_position"),
        "degree": text(".job_academic"),
        "weeks": text(".job_week"),
        "months": text(".job_time"),
        "jd": text(".job_detail .job_detail_content") or text(".job_detail"),
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--keyword", action="append")
    ap.add_argument("--city", default=DEFAULT_CITY)
    ap.add_argument("--pages", type=int, default=2)
    ap.add_argument("--limit", type=int, default=0, help="只抓前 N 条详情（调试用）")
    ap.add_argument("--headed", action="store_true")
    args = ap.parse_args()

    keywords = args.keyword or DEFAULT_KEYWORDS
    rows = load_existing()
    seen = {r["link"] for r in rows}
    log.info(f"[start] 已有 {len(rows)} 条")

    with sync_playwright() as p:
        browser = p.chromium.launch(channel="chrome", headless=not args.headed)
        ctx = browser.new_context(user_agent=UA, locale="zh-CN",
                                  viewport={"width": 1440, "height": 900})
        page = ctx.new_page()

        links = collect_links(page, keywords, args.city, args.pages)
        todo = [x for x in links if x["link"] not in seen]
        if args.limit:
            todo = todo[: args.limit]
        log.info(f"[plan] 列表拿到 {len(links)}，待抓详情 {len(todo)}")

        added = 0
        for i, item in enumerate(todo, 1):
            try:
                page.goto(item["link"], timeout=30000, wait_until="domcontentloaded")
                page.wait_for_timeout(random.randint(700, 1400))
                detail = parse_detail(page)
                if not detail["salary_raw"]:
                    log.info(f"[skip] {i}/{len(todo)} 无薪资字段（可能要求登录）: {item['title'][:20]}")
                    continue
                row = {**item, **detail,
                       "crawled_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                       "source": "shixiseng"}
                rows.append(row)
                seen.add(item["link"])
                added += 1
                if added % 20 == 0:
                    save(rows)
                    log.info(f"[save] {i}/{len(todo)} 已累积 {len(rows)}")
            except Exception as exc:
                log.info(f"[warn] 详情 {i} 失败 {type(exc).__name__}: {exc}")
            time.sleep(random.uniform(0.6, 1.4))

        save(rows)
        browser.close()

    log.info(f"[done] 本次新增 {added}，累计 {len(rows)} → {OUT_FILE}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
