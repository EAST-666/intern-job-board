# -*- coding: utf-8 -*-
"""管道：抓取 -> 存原始 -> 清洗 -> 入库（去重靠唯一索引）。

运行：
    python pipeline.py                 # 抓 3 页 mock 数据
    python pipeline.py --pages 5
    python pipeline.py --source real --keyword Python后端 --city 杭州

面试要讲的三件事：
1. 去重为什么放数据库：`INSERT OR IGNORE` + 唯一索引(source, source_id)，
   并发下也不会插重；Python 里先 select 再 insert 在并发时会崩。
2. 为什么每页单独 commit：崩在第 5 页，前 4 页的数据还在，不用重抓。
3. 为什么「本页 0 条新数据」就停：翻到空页说明列表到底了，固定抓 10 页是浪费。
"""
import argparse
import time

import clean
import crawl
import db


def upsert_job(conn, r):
    """把一条原始行清洗后入库。返回 'inserted' / 'updated'。"""
    low, high, unit = clean.parse_salary(r.get("salary_text"))
    direction = clean.classify(r.get("title"))
    degree = clean.classify_degree(r.get("degree"))

    cur = conn.execute(
        """INSERT OR IGNORE INTO jobs
           (source, source_id, company, title, city, salary_min, salary_max, salary_unit,
            salary_text, direction, degree, url, jd_text)
           VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)""",
        (r["source"], r["source_id"], r["company"], r["title"], r.get("city"),
         low, high, unit, r.get("salary_text"), direction, degree,
         r.get("url"), r.get("jd_text")),
    )
    if cur.rowcount == 1:                      # 真的插进去了
        return "inserted"
    # 已存在：只更新「最近一次看到」的时间，别覆盖人工改过的字段
    conn.execute(
        "UPDATE jobs SET last_seen = datetime('now','localtime') WHERE source=? AND source_id=?",
        (r["source"], r["source_id"]),
    )
    return "updated"


def source_id_of(link: str) -> str:
    """实习僧详情链接的最后一段就是岗位 id；没有就退化成整条链接。"""
    tail = (link or "").rstrip("/").rsplit("/", 1)[-1]
    return tail or (link or "")


def run_from_json(path="data/raw_shixiseng.json", conn=None) -> dict:
    """把 crawl_shixiseng.py 抓下来的 JSON 清洗入库（可重复执行，靠唯一索引去重）。"""
    import json
    from pathlib import Path

    own_conn = conn is None
    conn = conn or db.get_conn()
    db.init_db()
    rows = json.loads(Path(path).read_text(encoding="utf-8"))

    stats = {"fetched": len(rows), "inserted": 0, "updated": 0, "skipped": 0}
    run_id = conn.execute("INSERT INTO runs (status, fetched) VALUES ('running', ?)",
                          (len(rows),)).lastrowid
    conn.commit()
    for r in rows:
        if not (r.get("title") and r.get("company") and r.get("link")):
            stats["skipped"] += 1
            continue
        sid = source_id_of(r["link"])
        payload = json.dumps(r, ensure_ascii=False)
        # 原始快照单独存一份，清洗规则以后再改，可以按 payload 重放
        conn.execute(
            "INSERT OR IGNORE INTO raw_jobs (source, source_id, payload) VALUES (?,?,?)",
            ("shixiseng", sid, payload),
        )
        low, high, unit = clean.parse_salary(r.get("salary_raw"))
        cur = conn.execute(
            """INSERT OR IGNORE INTO jobs
               (source, source_id, company, title, city, salary_min, salary_max, salary_unit,
                salary_text, direction, degree, url, jd_text)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            ("shixiseng", sid, r["company"].strip(), r["title"].strip(), r.get("city"),
             low, high, unit, r.get("salary_raw"), clean.classify(r.get("title")),
             clean.classify_degree(r.get("degree")), r["link"], r.get("jd")),
        )
        if cur.rowcount == 1:
            stats["inserted"] += 1
        else:
            stats["updated"] += 1
            conn.execute(
                "UPDATE jobs SET last_seen=datetime('now','localtime') WHERE source=? AND source_id=?",
                ("shixiseng", sid),
            )
    conn.execute(
        "UPDATE runs SET finished_at=datetime('now','localtime'), pages=?, inserted=?, "
        "updated=?, status='ok' WHERE id=?",
        (stats["fetched"], stats["inserted"], stats["updated"], run_id),
    )
    conn.commit()
    if own_conn:
        conn.close()
    return stats


def run(pages=3, source="mock", keyword="Python后端", city="杭州", delay=1.2, conn=None) -> dict:
    own_conn = conn is None
    conn = conn or db.get_conn()
    db.init_db()
    cur = conn.execute("INSERT INTO runs (status) VALUES ('running')")
    run_id = cur.lastrowid
    conn.commit()

    stats = {"pages": 0, "fetched": 0, "inserted": 0, "updated": 0, "status": "ok"}
    try:
        for page in range(1, pages + 1):
            html = crawl.fetch_page(page, keyword=keyword, city=city, source=source)
            rows = crawl.parse_page(html, page)
            if not rows:
                stats["status"] = "empty_page"
                break
            crawl.save_raw(conn, rows)
            new_in_page = 0
            for r in rows:
                res = upsert_job(conn, r)
                stats[res] += 1
                new_in_page += (res == "inserted")
            conn.commit()
            stats["pages"] = page
            stats["fetched"] += len(rows)
            print(f"  第 {page} 页：{len(rows)} 条，新增 {new_in_page}，累计新增 {stats['inserted']}")
            if new_in_page == 0:
                print("  本页没有新数据，提前结束（列表到底了）")
                stats["status"] = "no_new_jobs"
                break
            time.sleep(delay)                  # 限速，别把对方站点打疼
    except Exception as e:                     # 抓取失败也要把 runs 状态写清楚
        stats["status"] = f"error: {type(e).__name__}: {e}"
        raise
    finally:
        conn.execute(
            "UPDATE runs SET finished_at=datetime('now','localtime'), pages=?, fetched=?, "
            "inserted=?, updated=?, status=? WHERE id=?",
            (stats["pages"], stats["fetched"], stats["inserted"], stats["updated"],
             stats["status"], run_id),
        )
        conn.commit()
        if own_conn:
            conn.close()
    return stats


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--pages", type=int, default=3)
    ap.add_argument("--source", default="mock", choices=["mock", "real"])
    ap.add_argument("--keyword", default="Python后端")
    ap.add_argument("--city", default="杭州")
    ap.add_argument("--delay", type=float, default=1.2)
    ap.add_argument("--from-json", help="已抓好的 JSON（crawl_shixiseng.py 的输出）")
    args = ap.parse_args()

    if args.from_json:
        st = run_from_json(args.from_json)
        print(f"入库完成：{st}")
        conn = db.get_conn()
        n = conn.execute("SELECT COUNT(*) c FROM jobs").fetchone()["c"]
        print(f"库里现有岗位 {n} 条")
        for row in conn.execute("SELECT direction, COUNT(*) c FROM jobs GROUP BY direction ORDER BY c DESC"):
            print(f"  {row['direction']}: {row['c']}")
        conn.close()
        return

    db.init_db()
    print(f"开始采集：source={args.source}, 最多 {args.pages} 页")
    st = run(args.pages, args.source, args.keyword, args.city, args.delay)
    print(f"完成：{st}")

    conn = db.get_conn()
    n = conn.execute("SELECT COUNT(*) c FROM jobs").fetchone()["c"]
    print(f"库里现有岗位 {n} 条")
    for row in conn.execute(
        "SELECT direction, COUNT(*) c FROM jobs GROUP BY direction ORDER BY c DESC"
    ):
        print(f"  {row['direction']}: {row['c']}")
    conn.close()


if __name__ == "__main__":
    main()
