# -*- coding: utf-8 -*-
"""抓取层：拿 HTML -> 解析成 dict 列表。

两种数据源：
    MOCK  = 本地伪造的列表页（默认）。离线演示、单元测试、面试现场都能跑。
    REAL  = 真抓实习僧公共列表页。需要站点结构没变；抓不到就回退报错，不会瞎写库。

面试能讲的三个点：
1. 为什么要「先存 raw 再清洗」？—— 网页改版/规则写错时，能拿原始数据重放，不用重抓。
2. 翻页怎么翻？—— 用 page 参数逐页翻，翻到「本页 0 条新数据」就停（而不是固定抓 10 页）。
3. 反爬怎么办？—— 限速（每页间隔随机 1.5–3 秒）、只抓公开列表页、不登录、不绕验证码。
"""
import json
import random
import time

import requests
from bs4 import BeautifulSoup

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
    ),
    "Accept-Language": "zh-CN,zh;q=0.9",
}

# 实习僧岗位列表（城市/关键词）—— 只抓公开页，不碰需要登录的部分
SHIXISENG_SEARCH = "https://www.shixiseng.com/interns?keyword={kw}&city={city}&page={page}"


# ── MOCK 数据：模拟一份列表页 HTML ───────────────────────────────────
TITLES = [
    "Python后端开发实习生", "后端开发实习生(Java)", "软件测试实习生",
    "实施交付工程师（实习）", "爬虫工程师实习生", "数据开发实习生",
    "全栈开发实习生", "服务端开发实习生(Go)", "自动化测试实习生",
    "AI应用后端实习生", "接口开发实习生", "Python爬虫实习生",
]
COMPANIES = ["云智科技", "星舟网络", "禾木信息", "深蓝数据", "青柚软件",
             "数见科技", "轻舟互联", "矢量智能", "木星云", "橙链科技"]
CITIES = ["杭州", "杭州", "杭州", "上海"]
SALARIES = ["150-200元/天", "180元/天", "6-9K", "200-300元/天", "面议",
            "8000-12000/月", "120-150元/天", "5-7K"]
DEGREES = ["本科", "本科", "大专", "不限", "硕士"]
JD_POOL = [
    "负责 Python 后端接口开发，熟悉 FastAPI/Django，熟练使用 MySQL、Redis，了解 Linux 与 Git。",
    "参与测试用例编写与自动化脚本开发，熟悉 pytest，了解接口测试与性能测试。",
    "负责数据采集与清洗，熟悉 requests、BeautifulSoup、正则，能写爬虫调度脚本。",
    "参与实习岗位数据平台建设，熟悉 SQL 聚合查询与 ETL 流程。",
    "负责知识库问答接口开发，了解 RAG、向量检索、Prompt 工程。",
]


def mock_page(page: int = 1) -> str:
    """生成一页假的列表 HTML（结构固定，方便真实站点改版时只换 parse_page）。"""
    rnd = random.Random(page * 7 + 1)          # 固定种子：同一页每次生成一致，测试可复现
    cards = []
    for i in range(12):
        idx = (page - 1) * 5 + i
        title = TITLES[idx % len(TITLES)]
        comp = COMPANIES[idx % len(COMPANIES)]
        city = CITIES[idx % len(CITIES)]
        sal = SALARIES[idx % len(SALARIES)]
        deg = DEGREES[idx % len(DEGREES)]
        jd = JD_POOL[idx % len(JD_POOL)]
        cards.append(f"""
        <div class="intern-wrap intern-item" data-id="mock-{page}-{i}">
          <div class="f-l">
            <a href="https://www.shixiseng.com/intern/mock-{page}-{i}" class="title">{title}</a>
            <div class="city">{city}</div>
            <div class="day_salary">{sal}</div>
            <div class="degree">{deg}</div>
            <p class="jd">{jd}</p>
          </div>
          <div class="f-r">
            <a class="company-name">{comp}</a>
          </div>
        </div>""")
    html = f"<html><body><div class='intern-list'>{''.join(cards)}</div></body></html>"
    time.sleep(rnd.uniform(0.05, 0.15))        # 模拟网络延迟
    return html


# ── REAL 抓取 ────────────────────────────────────────────────────────
def fetch_page(page: int = 1, keyword: str = "Python后端", city: str = "杭州", source: str = "mock",
               timeout: int = 15) -> str:
    if source == "mock":
        return mock_page(page)

    url = SHIXISENG_SEARCH.format(kw=requests.utils.quote(keyword), city=requests.utils.quote(city), page=page)
    resp = requests.get(url, headers=HEADERS, timeout=timeout)
    resp.raise_for_status()
    if resp.status_code != 200 or not resp.text.strip():
        raise RuntimeError(f"抓取失败：status={resp.status_code}, 长度={len(resp.text)}")
    return resp.text


# ── 解析 ────────────────────────────────────────────────────────────
def _text(node) -> str:
    return node.get_text(strip=True) if node else ""


def parse_page(html: str, page: int = 1) -> list:
    """HTML -> [{source_id, title, company, city, salary_text, degree, url, jd_text, page}]"""
    soup = BeautifulSoup(html, "html.parser")
    cards = soup.select(".intern-wrap") or soup.select(".card") or soup.select("[data-id]")
    rows = []
    for card in cards:
        title_a = card.select_one(".f-l .title") or card.select_one("a.title") or card.select_one("h3 a")
        company_a = card.select_one(".f-r .company-name") or card.select_one(".company-name")
        url_a = card.select_one("a[href]")
        if not title_a:
            continue                                # 解析不到标题的卡片直接跳过，不要往库里塞垃圾
        rows.append({
            "source": "mock" if "mock-" in (card.get("data-id") or "") else "shixiseng",
            "source_id": card.get("data-id") or url_a.get("href", ""),
            "title": _text(title_a),
            "company": _text(company_a) or "未知公司",
            "city": _text(card.select_one(".city")),
            "salary_text": _text(card.select_one(".day_salary") or card.select_one(".salary")),
            "degree": _text(card.select_one(".degree")),
            "url": url_a.get("href", "") if url_a else "",
            "jd_text": _text(card.select_one(".jd") or card.select_one(".job-detail")),
            "page": page,
        })
    return rows


def save_raw(conn, rows) -> int:
    """原始数据整页落库（raw_jobs），便于以后改规则重放。"""
    n = 0
    for r in rows:
        conn.execute(
            "INSERT OR IGNORE INTO raw_jobs (source, source_id, page, payload) VALUES (?,?,?,?)",
            (r["source"], r["source_id"], r["page"], json.dumps(r, ensure_ascii=False)),
        )
        n += 1
    conn.commit()
    return n


if __name__ == "__main__":
    html = fetch_page(1, source="mock")
    rows = parse_page(html, 1)
    print(f"第 1 页解析到 {len(rows)} 条")
    for r in rows[:3]:
        print(" ", r["title"], "|", r["company"], "|", r["city"], "|", r["salary_text"])
