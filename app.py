# -*- coding: utf-8 -*-
"""接口层：FastAPI 提供 5 个只读接口 + 托管看板页面。

启动：
    uvicorn app:app --reload --port 8000
    浏览器打开 http://127.0.0.1:8000

接口设计要点（面试会问）：
- 全部只读：数据由 pipeline.py 写，接口只查，不会互相打架。
- 分页用 limit/offset（不是 page），前端算 offset = (page-1)*size，简单可靠。
- 统计一律用 SQL 的 GROUP BY / 聚合算，不要把全表拉到 Python 里再数。
- 参数校验交给 FastAPI 的类型注解，非法输入自动 422，不用手写 if。
"""
from pathlib import Path

from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

import db

BASE = Path(__file__).resolve().parent
app = FastAPI(title="实习岗位数据看板", version="1.0.0")


def rows_to_dicts(rows):
    return [dict(r) for r in rows]


@app.get("/api/health")
def health():
    return {"status": "ok"}


@app.get("/api/jobs")
def list_jobs(
    city: str | None = None,
    direction: str | None = None,
    keyword: str | None = None,
    limit: int = Query(20, ge=1, le=100),
    offset: int = Query(0, ge=0),
):
    """岗位列表（分页）。返回 total 和当日这一页的 items。"""
    where, args = [], []
    if city:
        where.append("city = ?")
        args.append(city)
    if direction:
        where.append("direction = ?")
        args.append(direction)
    if keyword:
        where.append("(title LIKE ? OR company LIKE ?)")
        args += [f"%{keyword}%", f"%{keyword}%"]
    sql_where = ("WHERE " + " AND ".join(where)) if where else ""

    conn = db.get_conn()
    try:
        total = conn.execute(f"SELECT COUNT(*) c FROM jobs {sql_where}", args).fetchone()["c"]
        rows = conn.execute(
            f"""SELECT id, company, title, city, salary_min, salary_max, salary_unit,
                       salary_text, direction, degree, url, first_seen, last_seen
                FROM jobs {sql_where}
                ORDER BY id DESC LIMIT ? OFFSET ?""",
            args + [limit, offset],
        ).fetchall()
    finally:
        conn.close()
    return {"total": total, "limit": limit, "offset": offset, "items": rows_to_dicts(rows)}


@app.get("/api/stats/by-direction")
def stats_by_direction():
    conn = db.get_conn()
    rows = conn.execute(
        "SELECT direction, COUNT(*) AS count FROM jobs GROUP BY direction ORDER BY count DESC"
    ).fetchall()
    conn.close()
    return rows_to_dicts(rows)


@app.get("/api/stats/by-city")
def stats_by_city():
    conn = db.get_conn()
    rows = conn.execute(
        "SELECT COALESCE(NULLIF(city,''),'未知') AS city, COUNT(*) AS count "
        "FROM jobs GROUP BY city ORDER BY count DESC"
    ).fetchall()
    conn.close()
    return rows_to_dicts(rows)


@app.get("/api/stats/salary")
def stats_salary():
    """日薪 / 月薪分开统计，因为单位不同不能混。"""
    conn = db.get_conn()
    out = {"day": None, "month": None}
    for unit in ("day", "month"):
        row = conn.execute(
            "SELECT COUNT(*) c, MIN(salary_min) lo, MAX(salary_max) hi, "
            "       ROUND(AVG((salary_min+salary_max)/2.0), 1) avg "
            "FROM jobs WHERE salary_unit = ? AND salary_min IS NOT NULL",
            (unit,),
        ).fetchone()
        if row and row["c"]:
            out[unit] = {"count": row["c"], "min": row["lo"], "max": row["hi"], "avg": row["avg"]}
    conn.close()
    return out


@app.get("/api/stats/skills")
def stats_skills(top: int = Query(15, ge=1, le=50)):
    """从 jd_text 里数技术关键词出现次数（SQL 算不了的词频，Python 里数）。"""
    kws = ["python", "java", "go", "mysql", "redis", "linux", "docker", "git",
           "fastapi", "django", "flask", "springboot", "vue", "pytest", "sqlite",
           "爬虫", "自动化", "接口", "并发", "kafka", "测试用例", "rag", "agent"]
    conn = db.get_conn()
    try:
        texts = [r["jd_text"] or "" for r in conn.execute("SELECT jd_text FROM jobs")]
    finally:
        conn.close()
    low = [t.lower() for t in texts]
    counts = {k: sum(1 for t in low if k in t) for k in kws if any(k in t for t in low)}
    ordered = sorted(counts.items(), key=lambda kv: -kv[1])[:top]
    return [{"skill": k, "count": v} for k, v in ordered]


@app.get("/api/jobs/{job_id}")
def job_detail(job_id: int):
    conn = db.get_conn()
    row = conn.execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone()
    conn.close()
    if not row:
        raise HTTPException(status_code=404, detail="岗位不存在")
    return dict(row)


@app.get("/")
def index():
    return FileResponse(BASE / "static" / "index.html")


# 静态文件（JS/CSS）用 StaticFiles 托管；必须在路由定义之后挂，避免抢走 /api
app.mount("/static", StaticFiles(directory=str(BASE / "static")), name="static")
