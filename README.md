# 实习岗位数据看板

从实习僧公开页面采集岗位信息，清洗成结构化字段存入 SQLite，通过 FastAPI 提供查询与统计接口，前端用 Chart.js 做一页数据看板。

当前数据集：**142 个岗位**（8 个关键词 × 3 页，共采集到 187 条岗位链接，按岗位去重后 142 条），其中杭州 128 条、全国 14 条。

![看板截图](docs/dashboard.png)

## 功能

- 采集：Playwright 驱动本机 Chrome，列表页取岗位链接、详情页取薪资 / 城市 / 学历 / 学历要求 / 实习时长 / 职位描述
- 清洗：解析 8 种薪资写法（区间、单值、K 单位、按月、面议等），按关键词表归类到 12 个方向，学历统一归一
- 入库：原始层 + 清洗层双表，唯一索引去重，重复采集幂等
- 接口：7 个只读接口，支持分页、按城市 / 方向 / 关键词过滤
- 看板：指标卡 + 方向分布 / 城市分布 / 技能词频三张图 + 可筛选分页表格

## 技术栈

Python 3.12 · Playwright · CSS 选择器解析 · SQLite · FastAPI · Chart.js（原生 JS，无前端框架）· pytest · GitHub Actions

## 快速开始

```bash
# 0) 建虚拟环境并装依赖
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
.venv\Scripts\python.exe -m playwright install chromium   # 仅首次运行采集需要

# 1) 用仓库自带的抓取样本入库（187 条真实数据）
.venv\Scripts\python.exe pipeline.py --from-json data\sample_raw.json

# 2) 重新采集（可选）
.venv\Scripts\python.exe crawl_shixiseng.py --keyword Python --keyword 后端 --pages 3

# 3) 启动服务
.venv\Scripts\python.exe -m uvicorn app:app --port 8000
```

打开 <http://127.0.0.1:8000> 查看看板，<http://127.0.0.1:8000/docs> 查看接口文档。

`data/sample_raw.json` 是提交进仓库的采集样本；`data/raw_shixiseng.json` 是采集脚本每次运行的工作文件（已在 `.gitignore` 中）。

## 目录结构

| 文件 | 说明 |
|---|---|
| `crawl_shixiseng.py` | 采集：列表页取链接，详情页取字段，输出 `data/raw_shixiseng.json` |
| `clean.py` | 清洗：`parse_salary` / `classify` / `classify_degree` |
| `pipeline.py` | 入库：原始快照 → 清洗 → `jobs`（唯一索引去重），每次采集写一条 `runs` |
| `db.py` | 建表：`raw_jobs` / `jobs` / `runs` 与唯一索引 |
| `app.py` | 接口：岗位分页查询、方向 / 城市 / 薪资 / 技能词频统计 |
| `static/index.html` | 看板页面 |
| `tests/` | 34 个用例：清洗规则、入库去重、接口分页 / 过滤 / 参数校验 |
| `.github/workflows/tests.yml` | CI：push 后自动跑 pytest |

## 接口

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/api/jobs?city=&direction=&keyword=&limit=&offset=` | 岗位列表（分页 + 过滤） |
| GET | `/api/jobs/{id}` | 岗位详情 |
| GET | `/api/stats/by-direction` | 各方向岗位数 |
| GET | `/api/stats/by-city` | 各城市岗位数 |
| GET | `/api/stats/salary` | 日薪 / 月薪分开统计（数量、均值、极值） |
| GET | `/api/stats/skills?top=10` | 职位描述中的技能词频 |
| GET | `/api/health` | 健康检查 |

## 数据分层与去重

**原始层 + 清洗层。** `raw_jobs` 保存抓取时刻的原始 JSON，`jobs` 保存清洗后的结构化字段。清洗规则调整后（例如薪资单位判断有误）可以直接用原始快照重放，不需要重新采集。`runs` 记录每次采集的页数、入库数、更新数与结束状态，便于排查某一轮采集是否正常。

**去重依据。** 唯一索引建在 `(source, source_id)` 上，`source_id` 取岗位详情链接的最后一段，比「公司 + 岗位」拼接更稳定。写入使用 `INSERT OR IGNORE`，命中已有记录时只更新 `last_seen`，因此重复执行不会产生重复行。去重放在数据库层完成，避免应用层「先查后插」在并发下的双写问题。

**薪资统一。** 站点上并存「150-200元/天」「200-300/天」「8-12K」「面议」等写法。解析时先判单位（天 / 月），`K` 乘以 1000，`面议` 记为 `NULL` 而不是 0，避免污染平均值；统计时按单位分开计算。

## 采集说明

- **两段式采集**：列表页的薪资字段使用图标字体渲染（DOM 中为私用区字符，直接读取是乱码），因此列表页只收集岗位链接，薪资、城市、学历、职位描述等全部从详情页读取，并对私用区字符 `\ue000-\uf8ff` 做清洗。
- **断点续抓**：按链接去重，每 20 条落盘一次，中断后重新运行不会重复抓取。
- **限速**：详情页之间随机等待 0.6–1.4 秒，翻页等待 1–2 秒。
- **容错**：单条详情抓取失败只记录并跳过，不影响整轮采集。

## 测试

```bash
.venv\Scripts\python.exe -m pytest -q      # 34 passed
```

覆盖范围：薪资 8 种写法（含反向区间、面议、K 单位、缺单位兜底）、方向分类 12 条规则、学历归一、入库幂等与原始快照、接口分页 / 过滤 / 参数校验（`limit` 越界返回 422）/ 详情 404。

## 已知限制

- 当前只采集了 187 条岗位链接（8 个关键词 × 3 页），去重后 142 条；扩充关键词与页数可以继续增加。
- 采集结果对应站点 2026-12 的页面结构，站点改版后需要更新 `crawl_shixiseng.py` 中的选择器。
- 技能词频为子串匹配，`go` 会命中 `django`；改为词边界正则会更准确。
- 单机 SQLite，数据量在几千条以内性能足够，更大规模需要迁移到 PostgreSQL。
- 尚未接入定时任务，重复采集依靠唯一索引保证幂等。

## 后续计划

1. 定时采集（Windows 计划任务或 APScheduler），增加 `crawled_at` 以支持增量更新。
2. 技能词频改为词边界正则，提高匹配准确度。
3. `source` 字段支持多站点，同表汇总不同来源的数据。

## 数据来源说明

采集对象为公开的职位列表页，仅用于学习与技术演示；采集时做了限速与失败重试控制，不涉及任何个人隐私数据，也不绕过登录或付费内容。
