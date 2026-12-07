# -*- coding: utf-8 -*-
"""清洗层：把「网页上抓到的字符串」变成「能查询、能统计的结构化字段」。

三个核心函数：
    parse_salary(text) -> (low, high, unit)   薪资字符串 -> 数字 + 单位
    classify(title)    -> direction          岗位标题 -> 方向标签
    classify_degree(t) -> degree             学历字符串 -> 标准值

面试常问的点都写在注释里，先看懂这几段，项目里其他都是重复劳动。
"""
import re

# ── 薪资 ────────────────────────────────────────────────────────────
# 实习僧上真实见过的几种写法：
#   "150-200元/天"   "180元/天"   "200-300/天"
#   "6-9K"           "6K-9K"     "8000-12000/月"
#   "面议"           "3000-5000元/月"   "150/天"
# 注意两个陷阱：
#   1. 有「元/天」的要按天存，有「/月」或 K 的要按月存，不能混着比大小；
#   2. 「面议」不能当 0，要存 None，否则统计均值会被拉低。
_RE_RANGE = re.compile(r"(\d+(?:\.\d+)?)\s*[-~—至到]\s*(\d+(?:\.\d+)?)")
_RE_SINGLE = re.compile(r"(\d+(?:\.\d+)?)")


def parse_salary(text):
    """返回 (low, high, unit)。解析不出来返回 (None, None, 'unknown')。"""
    if not text:
        return None, None, "unknown"

    s = str(text).strip().lower()
    if "面议" in s or "议" in s:
        return None, None, "unknown"

    # 先判单位：天 / 月
    if "天" in s or "/d" in s or "日" in s:
        unit = "day"
    elif "月" in s or "/m" in s or "k" in s:
        unit = "month"
    else:
        # 没写单位：数字很大（>=1000）当月薪，否则当天薪
        unit = "month"

    # 提取数字（先找区间，再找单值）
    m = _RE_RANGE.search(s)
    if m:
        low, high = float(m.group(1)), float(m.group(2))
    else:
        nums = _RE_SINGLE.findall(s)
        if not nums:
            return None, None, "unknown"
        low = high = float(nums[0])

    # 统一量纲：K -> *1000；月薪低于 1000 的多半是「元/天」漏了单位
    if "k" in s:
        low, high = low * 1000, high * 1000
    if unit == "month" and high < 1000:
        unit = "day"

    if low > high:
        low, high = high, low
    return low, high, unit


# ── 方向 ────────────────────────────────────────────────────────────
# 用「关键词命中的先后顺序」决定方向，写在列表里越靠前优先级越高。
# 为什么用 rules 而不是模型？—— 免费、可解释、可回滚，面试也讲得清。
DIRECTION_RULES = [
    ("测试", ["测试", "测开", "qa", "自动化测试"]),
    ("爬虫", ["爬虫", "采集", "scrapy"]),
    ("数据", ["数据开发", "数据工程", "etl", "数仓", "数据分析", "数据科学", "数据处理", "数据治理", "数据标注", "bi"]),
    ("算法", ["算法", "机器学习", "深度学习", "大模型", "模型训练", "nlp", "视觉", "语音", "slam", "推荐", "搜索", "llm", "aigc"]),
    ("前端", ["前端", "vue", "react", "小程序"]),
    ("实施", ["实施", "交付", "fde", "部署", "技术支持", "运维"]),
    ("后端", ["后端", "服务端", "java", "go开发", "golang", "python开发", "django", "flask", "fastapi", "php",
             "软件开发", "软件工程师", "研发", "开发", "工程师"]),
    ("运营", ["运营", "策略", "商业化", "增长", "编辑", "内容"]),
]


def classify(title):
    t = (title or "").lower()
    for name, kws in DIRECTION_RULES:
        if any(k in t for k in kws):
            return name
    return "其他"


# ── 学历 ────────────────────────────────────────────────────────────
def classify_degree(text):
    t = (text or "").lower()
    if "博士" in t:
        return "博士"
    if "硕士" in t or "研究生" in t:
        return "硕士"
    if "本科" in t:
        return "本科"
    if "大专" in t or "专科" in t:
        return "大专"
    if "不限" in t:
        return "不限"
    return "未写"


if __name__ == "__main__":
    # 手写几个断言，改规则时先跑这个，别直接改数据库
    cases = [
        ("150-200元/天", (150, 200, "day")),
        ("6-9K", (6000, 9000, "month")),
        ("面议", (None, None, "unknown")),
        ("8000-12000/月", (8000, 12000, "month")),
        ("180元/天", (180, 180, "day")),
    ]
    for text, want in cases:
        got = parse_salary(text)
        flag = "OK " if got == want else "BAD"
        print(flag, text, "->", got, "" if got == want else f"(want {want})")

    for t in ["Python后端开发实习生", "软件测试实习生", "爬虫工程师", "实施交付工程师"]:
        print("方向", t, "->", classify(t))
