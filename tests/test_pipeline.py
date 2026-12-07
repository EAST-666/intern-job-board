# -*- coding: utf-8 -*-
"""管道测试：入库、去重、原始快照，用临时库跑，不碰 data/jobs.db。"""
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import db  # noqa: E402
import pipeline  # noqa: E402


@pytest.fixture()
def tmp_env(tmp_path, monkeypatch):
    """把 DB_PATH 指到临时文件，并造一份 3 条的小样本。"""
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "tests.db")
    sample = [
        {"title": "Python后端开发实习生", "company": "A 公司", "city": "杭州",
         "salary_raw": "150-200元/天", "degree": "本科", "jd": "写 FastAPI 接口，用 MySQL",
         "link": "https://www.shixiseng.com/intern/aaa", "keyword": "Python"},
        {"title": "软件测试实习生", "company": "B 公司", "city": "杭州",
         "salary_raw": "120-150/天", "degree": "大专", "jd": "写 pytest 用例",
         "link": "https://www.shixiseng.com/intern/bbb", "keyword": "测试"},
        {"title": "数据开发实习生", "company": "C 公司", "city": "上海",
         "salary_raw": "面议", "degree": "硕士", "jd": "ETL 清洗",
         "link": "https://www.shixiseng.com/intern/ccc", "keyword": "数据"},
    ]
    p = tmp_path / "raw.json"
    p.write_text(json.dumps(sample, ensure_ascii=False), encoding="utf-8")
    return p


def test_run_from_json_inserts_and_dedupes(tmp_env):
    st = pipeline.run_from_json(str(tmp_env))
    assert st["fetched"] == 3 and st["inserted"] == 3 and st["updated"] == 0

    # 同一份数据再跑一次：唯一索引拦住重复，只更新 last_seen
    st2 = pipeline.run_from_json(str(tmp_env))
    assert st2["inserted"] == 0 and st2["updated"] == 3

    conn = db.get_conn()
    assert conn.execute("SELECT COUNT(*) c FROM jobs").fetchone()["c"] == 3
    # 原始快照也各存一份，方便以后按 payload 重放清洗规则
    assert conn.execute("SELECT COUNT(*) c FROM raw_jobs").fetchone()["c"] == 3
    row = conn.execute("SELECT * FROM jobs WHERE source_id='aaa'").fetchone()
    assert row["salary_min"] == 150 and row["salary_unit"] == "day"
    assert row["direction"] == "后端" and row["degree"] == "本科"
    conn.close()


def test_run_from_json_skips_bad_rows(tmp_env, tmp_path):
    p = tmp_path / "bad.json"
    p.write_text(json.dumps([{"title": "", "company": "X", "link": "u"}], ensure_ascii=False),
                 encoding="utf-8")
    st = pipeline.run_from_json(str(p))
    assert st["skipped"] == 1 and st["inserted"] == 0


def test_source_id_from_link():
    assert pipeline.source_id_of("https://www.shixiseng.com/intern/abcdef/") == "abcdef"
    assert pipeline.source_id_of("") == ""
