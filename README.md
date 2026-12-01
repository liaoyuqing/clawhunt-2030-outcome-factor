# 历史成效因子（成交率与满意度平滑）

会员空间平台「供需、匹配与商机」模块的打分因子实现：给定一家候选会员企业近 365 天作为一方参与且已结项的商机，算出 0–1 的历史成效因子，写入 `company_match_stats`，支持每晚全量重算与商机结项事件的增量更新。

## 交付物

| 交付物 | 位置 |
| --- | --- |
| 因子纯函数（无数据库依赖） | `app/factors/outcome.py` |
| `company_match_stats` 模型 | `app/models/company_match_stats.py` |
| Alembic 迁移（upgrade / downgrade 双向） | `alembic/versions/0001_initial.py` |
| 每晚全量重算任务 | `app/tasks/recompute.py` + `app/services/outcome_stats.py` |
| 商机结项事件处理（增量更新单企业） | `app/events/handlers.py` |
| 测试 | `tests/`（76 个用例） |
| 可复算证据 | `docs/checks/` |

## 因子口径

```
成交率原值   = 成交数 / 结项数
成交率平滑   = (成交数 + 0.3 * 5) / (结项数 + 5)        # 先验 0.3，强度 5
满意度归一   = (对方评分均值 - 1) / 4                    # 1–5 分映射到 0–1
因子值       = 0.6 * 成交率平滑 + 0.4 * 满意度归一
无结项记录   = 0.5（中性值），且不生成理由文本
```

- 分母只含**已结项**商机（`closed_won` / `closed_lost`），`on_hold`（搁置）与 `open` 不计入；软删除记录不计入。
- 窗口为近 365 天（`window_days = 365`），按 `closed_at` 过滤。
- 无评分时满意度取中性 0.5，理由文本写「暂无满意度评价」。
- 因子用未取整的中间量计算，只对落库/展示值取 6 位小数，因此数值表可离线复算。
- 需求原文只要求成交率平滑；`satisfaction_shrunk`（满意度向 0.5 收缩，先验 0.5、强度 5）作为可选模式同时落库，`compute_outcome_factor(..., satisfaction_mode="shrunk")` 可切换，默认 `raw` 与需求原文一致。

证据示例（`closed_count=4, won_count=2, ratings=(4,4,5,5)`）：

```
过往 4 次对接成交 2 次，平均满意度 4.5（来源：商机结项记录）
```

## 目录

```
app/factors/outcome.py          纯函数：平滑、归一、因子、理由文本
app/models/                      SQLAlchemy 2 模型（含 opportunities 接口桩）
app/services/outcome_stats.py    读库、聚合、upsert company_match_stats
app/events/                      结项事件契约与增量处理器
app/tasks/recompute.py           每晚全量重算 CLI
alembic/                         迁移环境与 0001_initial
scripts/                         证据生成、反向对照、PG16 迁移校验、一键复跑
tests/                           pytest 用例（纯函数 + SQLite + PostgreSQL 16）
docs/checks/                     机读证据、原始输出、结论表
```

## 环境与安装

- Python 3.11+（实测 3.11.9）
- 依赖：SQLAlchemy 2.0、Alembic 1.13、pytest 8；连 PostgreSQL 时另需 `psycopg` 3.x

```bash
python -m pip install -r requirements.txt
```

## 测试

```bash
python -m pytest -q
```

预期输出（无 PostgreSQL 16 连接时）：

```
75 passed, 1 skipped
```

跳过的是 `tests/test_migration_pg16.py`：该用例在真实 PostgreSQL 16 上跑迁移往返，需要把一次性 DSN 放进环境变量 `CLAWHUNT_PG16_DSN` 才会执行，未设置时自动 skip（不会静默通过）：

```bash
export CLAWHUNT_PG16_DSN="postgresql+psycopg://<user>:<password>@<host>:<port>/<database>"
python -m pytest -q
```

预期输出（带 `CLAWHUNT_PG16_DSN`）：

```
76 passed
```

### 一键复跑全部检查

```bash
python scripts/run_checks.py
```

按顺序执行 PostgreSQL 16 迁移往返（仅当 `CLAWHUNT_PG16_DSN` 存在）、pytest、用例统计、数值表生成、反向对照，逐步打印退出码并把原始输出写进 `docs/checks/raw/`，汇总表为 `docs/checks/run-summary.tsv`。

## 数据库与迁移

连接串只从环境变量读取，代码与仓库里没有任何凭据：

```bash
export CLAWHUNT_DB_URL="postgresql+psycopg://<user>:<password>@<host>:<port>/<database>"
```

Windows PowerShell 用 `$env:CLAWHUNT_DB_URL = "..."`。

```bash
python -m alembic upgrade head
python -m alembic downgrade base
python -m alembic upgrade head
```

迁移只创建 `opportunities`（接口桩）与 `company_match_stats` 两张表及其索引、约束；`downgrade base` 全部回滚。PostgreSQL 16.16 上实测三次往返均成功，见 `docs/checks/migration-pg16.tsv`。

SQLite 也可直接跑（测试默认用它），迁移脚本对两种方言都适用。

## 每晚全量重算

```bash
python -m app.tasks.recompute --as-of 2026-12-01T12:00:00+00:00
```

输出一行 JSON 汇总，例如：

```
{"as_of": "2026-12-01T12:00:00+00:00", "companies": 2, "neutral_companies": 1, "with_satisfaction": 1}
```

全量重算覆盖两类企业：商机表里出现过的企业，以及 `company_match_stats` 里已有行的企业（窗口内记录全部过期时会被重置为中性 0.5、理由清空）。

## 事件处理（增量更新）

```python
from app.events import OpportunityClosedEvent, handle_opportunity_closed

event = OpportunityClosedEvent(
    opportunity_id=opportunity_id,
    org_id=org_id,
    company_id=company_id,
    outcome="won",              # 或 "lost"
    closed_at=closed_at,        # 必须带时区
    counterparty_rating=5,      # 可选，1–5
)
stats = handle_opportunity_closed(session, event)
```

处理器把事件幂等写入 `opportunities` 行（按 `opportunity_id` upsert），再只重算该企业的统计行；同一事件重投不会重复计数，其它企业的统计行不受影响。

## 与其它工单的对接点

- `opportunities` 在本单是**接口桩**：真实商机表由「商机流转」工单提供，字段口径为 `id / org_id / company_id / status / closed_at / counterparty_rating`，`status` 取值 `open / on_hold / closed_won / closed_lost`。接入时把 `app/models/opportunity.py` 换成真实模型（或映射到同名视图）即可，`app/services/outcome_stats.py` 的查询与事件处理器不用改。
- 结项事件由商机模块在状态流转到 `closed_won` / `closed_lost` 时发布，最小字段见 `app/events/types.py`。
- 因子消费方（匹配打分）读 `company_match_stats.outcome_factor`；无行的企业按 0.5 处理（见 `compute_outcome_factor` 中性分支）。
- 本单不新增 HTTP 接口：因子由服务层被匹配服务调用，未引入 FastAPI 路由。

## 配置与保密

- 数据库口令只从环境变量读取，仓库内无凭据、无客户名称、无真实企业或个人数据，测试数据全部为虚构。
- 时间统一用带时区的 UTC 时间；金额相关字段本单不涉及。

## 证据

见 `docs/checks/README.md`（格式与复现方式）与 `docs/checks/conclusions.md`（逐条验收结论）。
