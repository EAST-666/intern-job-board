# -*- coding: utf-8 -*-
"""接口测试：用 FastAPI TestClient，直接打接口，不启 uvicorn。

跑：
    .venv\\Scripts\\python.exe -m pytest -q
"""
import json
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import db  # noqa: E402
import pipeline  # noqa: E402


@pytest.fixture()
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "api.db")
    sample = [
        {"title": "Python后端开发实习生", "company": "A 公司", "city": "杭州",
         "salary_raw": "150-200元/天", "degree": "本科", "jd": "Python FastAPI MySQL",
         "link": "https://x/aaa"},
        {"title": "后端开发实习生", "company": "B 公司", "city": "上海",
         "salary_raw": "200-300/天", "degree": "本科", "jd": "Django Redis",
         "link": "https://x/bbb"},
        {"title": "软件测试实习生", "company": "C 公司", "city": "杭州",
         "salary_raw": "120-150/天", "degree": "大专", "jd": "pytest 测试用例",
         "link": "https://x/ccc"},
    ]
    p = tmp_path / "raw.json"
    p.write_text(json.dumps(sample, ensure_ascii=False), encoding="utf-8")
    pipeline.run_from_json(str(p))

    import app  # 必须在 DB_PATH 改完之后再导入，导入时 app 用的是同一份 db 模块
    return TestClient(app.app)


def test_health(client):
    assert client.get("/api/health").json() == {"status": "ok"}


def test_jobs_pagination(client):
    r = client.get("/api/jobs", params={"limit": 2, "offset": 0}).json()
    assert r["total"] == 3 and len(r["items"]) == 2
    r2 = client.get("/api/jobs", params={"limit": 2, "offset": 2}).json()
    assert len(r2["items"]) == 1
    # 两页的 id 不重复，说明 offset 真的生效
    assert {i["id"] for i in r["items"]}.isdisjoint({i["id"] for i in r2["items"]})


def test_jobs_filter_by_city_and_direction(client):
    hz = client.get("/api/jobs", params={"city": "杭州"}).json()
    assert hz["total"] == 2
    test_dir = client.get("/api/jobs", params={"direction": "测试"}).json()
    assert test_dir["total"] == 1
    kw = client.get("/api/jobs", params={"keyword": "A 公司"}).json()
    assert kw["total"] == 1


def test_jobs_rejects_bad_params(client):
    assert client.get("/api/jobs", params={"limit": 0}).status_code == 422
    assert client.get("/api/jobs", params={"limit": 101}).status_code == 422
    assert client.get("/api/jobs", params={"offset": -1}).status_code == 422


def test_stats_endpoints(client):
    by_dir = {row["direction"]: row["count"] for row in client.get("/api/stats/by-direction").json()}
    assert by_dir["后端"] == 2 and by_dir["测试"] == 1

    by_city = {row["city"]: row["count"] for row in client.get("/api/stats/by-city").json()}
    assert by_city["杭州"] == 2 and by_city["上海"] == 1

    sal = client.get("/api/stats/salary").json()
    assert sal["day"]["count"] == 3
    assert sal["day"]["min"] == 120 and sal["day"]["max"] == 300

    skills = client.get("/api/stats/skills").json()
    names = [s["skill"] for s in skills]
    assert "python" in names  # 大小写不敏感地命中了 jd


def test_job_detail_and_404(client):
    first_id = client.get("/api/jobs").json()["items"][0]["id"]
    assert client.get(f"/api/jobs/{first_id}").json()["id"] == first_id
    assert client.get("/api/jobs/999999").status_code == 404
