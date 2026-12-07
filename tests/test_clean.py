# -*- coding: utf-8 -*-
"""clean.py 的单元测试：先把清洗规则钉死，后面改代码才有回归网。

跑：
    .venv\\Scripts\\python.exe -m pytest -q
"""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import clean  # noqa: E402


@pytest.mark.parametrize("text,want", [
    ("150-200元/天", (150, 200, "day")),
    ("200-300/天", (200, 300, "day")),
    ("180元/天", (180, 180, "day")),
    ("120-180/天", (120, 180, "day")),
    ("6-9K", (6000, 9000, "month")),
    ("8000-12000/月", (8000, 12000, "month")),
    ("面议", (None, None, "unknown")),
    ("", (None, None, "unknown")),
])
def test_parse_salary(text, want):
    assert clean.parse_salary(text) == want


def test_parse_salary_low_bigger_than_high():
    """脏数据里偶尔会写反，函数要自己纠正而不是把错值存进库。"""
    assert clean.parse_salary("300-200/天") == (200, 300, "day")


@pytest.mark.parametrize("title,want", [
    ("Python后端开发实习生", "后端"),
    ("服务端开发（Go）", "后端"),
    ("软件测试实习生", "测试"),
    ("自动化测试实习", "测试"),
    ("爬虫工程师实习生", "爬虫"),
    ("数据开发实习生", "数据"),
    ("实施交付工程师（实习）", "实施"),
    ("前端开发实习生", "前端"),
    ("产品运营实习生", "运营"),
    ("算法实习生", "算法"),
    ("软件开发实习生", "后端"),
])
def test_classify(title, want):
    assert clean.classify(title) == want


@pytest.mark.parametrize("text,want", [
    ("本科", "本科"),
    ("硕士", "硕士"),
    ("大专", "大专"),
    ("学历不限", "不限"),
    ("", "未写"),
])
def test_classify_degree(text, want):
    assert clean.classify_degree(text) == want
