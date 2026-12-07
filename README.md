# 实习岗位数据看板（采集 → 清洗 → 入库 → 接口 → 前端）

从实习僧公开页面抓岗位，清洗成结构化字段入 SQLite，用 FastAPI 提供查询接口，前端一个页面做统计看板。
当前库里有 **142 个岗位**（抓了 8 个关键词 × 3 页共 187 条岗位链接，按岗位 id 去重后 142 条），杭州 121 条、全国 21 条。

![看板截图](docs/dashboard.png)

## 技术栈

Python 3.12 · Playwright（驱动本机 Chrome）· BeautifulSoup 思路的 CSS 选择器解析 · SQLite · FastAPI · Chart.js · pytest

## 快速开始

```bash
# 0) 装依赖（建议在项目目录下建虚拟环境）
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
.venv\Scripts\python.exe -m playwright install chromium   # 首次跑采集才需要

# 1) 直接演示：仓库里自带一份 187 条真实抓取样本，入库即可
.venv\Scripts\python.exe pipeline.py --from-json data\sample_raw.json

# 2) 想自己重新抓（Playwright 驱动本机 Chrome，两段式：列表页取链接 → 详情页取薪资/JD）
.venv\Scripts\python.exe crawl_shixiseng.py --keyword Python --keyword 后端 --pages 3

# 3) 起服务
.venv\Scripts\python.exe -m uvicorn app:app --port 8000
```

浏览器打开 <http://127.0.0.1:8000>。`data/sample_raw.json` 是提交进仓库的样本，`data/raw_shixiseng.json` 是爬虫每次运行覆盖的工作文件（已 gitignore）。

## 目录

| 文件 | 干什么 |
|---|---|
| `crawl_shixiseng.py` | 采集：列表页拿链接，详情页拿薪资/城市/学历/JD，写 `data/raw_shixiseng.json` |
| `clean.py` | 清洗：`parse_salary` / `classify` / `classify_degree` |
| `pipeline.py` | 入库：原始快照 → 清洗 → `jobs`（唯一索引去重）+ 每次采集写一条 `runs` |
| `db.py` | 建表：`raw_jobs` / `jobs` / `runs`、唯一索引 |
| `app.py` | 接口：岗位分页查询、方向/城市/薪资/技能词频统计 |
| `static/index.html` | 看板：4 个指标卡 + 3 张图 + 表格筛选分页 |
| `tests/` | 34 个用例：清洗规则、入库去重、接口分页/过滤/参数校验 |
| `.github/workflows/tests.yml` | CI：push 后跑 pytest |

## 接口

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/api/jobs?city=&direction=&keyword=&limit=&offset=` | 岗位列表（分页） |
| GET | `/api/jobs/{id}` | 单条详情 |
| GET | `/api/stats/by-direction` | 各方向岗位数 |
| GET | `/api/stats/by-city` | 各城市岗位数 |
| GET | `/api/stats/salary` | 日薪/月薪分开统计（均值、极值） |
| GET | `/api/stats/skills?top=10` | JD 技术词频 |
| GET | `/api/health` | 健康检查 |

## 三个面试必答点

**1. 为什么有 `raw_jobs` 和 `jobs` 两张表？**
`raw_jobs` 存抓下来那一刻的原始 JSON，`jobs` 存清洗后的结构化字段。清洗规则改了（比如薪资单位判错）可以不重抓，直接拿原始快照重放。这是数据工程里的「原始层 / 清洗层」。

**2. 怎么去重？**
数据库唯一索引 `(source, source_id)` + `INSERT OR IGNORE`。`source_id` 取岗位详情链接的最后一段，比用「公司+岗位」拼接可靠。同一份数据重复跑，只有 `last_seen` 变化，不会产生重复行（`tests/test_pipeline.py` 里就是这么测的）。

**3. 薪资怎么统一？**
站点上「150-200元/天」「200-300/天」「面议」混着出现。`parse_salary` 先判断单位（天/月），「K」乘 1000，`面议` 返回 `None` 而不是 0（否则会把均值拉低）；统计时天薪和月薪分开算。

## 工程细节

- **两段式采集**：列表页的薪资是图标字体（私用区字符，抓下来是乱码），所以必须进详情页读 `.job_money`；列表页只拿来收链接。抓取时去掉 `\ue000-\uf8ff` 私用区字符。
- **可断点续抓**：每 20 条落一次盘，按链接去重，中途 Ctrl+C 再跑不会重复抓。
- **限速**：每条之间随机 sleep 0.6–1.4 秒，翻页 1–2 秒，避免把对方站点打疼。
- **可解释的分类规则**：方向用关键词表按顺序匹配（测试→爬虫→数据→算法→前端→实施→后端→运营），不用模型——免费、可回滚、面试讲得清；规则在 `clean.py` 的 `DIRECTION_RULES` 里，改完跑 `pytest` 有回归网。
- **统计走 SQL**：`GROUP BY / AVG / MIN / MAX`，不把全表拉到 Python 里再算；只有「JD 词频」这种 SQL 不方便做的才用 Python 数。

## 已知限制（诚实写，面试是加分项）

- 只抓了 187 条岗位链接（8 个关键词，每个 3 页），去重后 142 条；扩关键词和页数能继续加。
- `data/raw_shixiseng.json` 里的岗位是 2026-12-07 抓的，站点改版 CSS 选择器会失效，改 `crawl_shixiseng.py` 的 `query_selector` 即可。
- 技能词频是子串匹配，`go` 会命中 `django`；改成 `\b` 词边界正则更准（写进「还可以做」）。
- 单机 SQLite，几千条以内够用；数据量大了换 PostgreSQL。
- 没有定时任务，靠唯一索引保证幂等。

## 还可以做

1. 定时采集（Windows 计划任务 / APScheduler），加 `crawled_at` 增量。
2. 词频改词边界正则，把 hit 率再提一档。
3. `source` 字段支持多站点（BOSS/拉勾），同一张 `jobs` 表汇总。

## 测试

```bash
.venv\Scripts\python.exe -m pytest -q      # 34 passed
```

覆盖：薪资 8 种写法、方向分类 12 条、学历归一 5 条、入库去重与原始快照、接口分页/过滤/参数校验（limit 越界返 422）/详情 404。


