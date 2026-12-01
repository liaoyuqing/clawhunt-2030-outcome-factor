# 逐条验收结论

| AC | 验收原文 | 结论 | 证据 |
| --- | --- | --- | --- |
| AC1 | 平滑计算在不同样本量下结果正确（测试） | 通过 | `factor-numbers.tsv`（10 个场景）、`ac1-smoothing.tsv`（13 行断言）、`tests/test_outcome_pure.py::TestSmoothDealRate` 14 例 |
| AC2 | 无结项记录时取 0.5 且不生成理由（测试） | 通过 | `ac2-neutral.tsv`（5 行断言，纯函数 + 落库两处）、`tests/test_outcome_pure.py::TestOutcomeFactor` 18 例、`tests/test_service_sqlite.py` 13 例 |
| AC3 | 商机结项事件到达后该企业统计被更新（测试） | 通过 | `ac3-event.tsv`（7 行断言）、`tests/test_event_incremental.py` 9 例 |
| AC4 | 搁置的商机不计入分母（测试） | 通过 | `ac4-onhold.tsv`（5 行断言，含反向对照 0.35 与差值 0.064286）、`negative-control.tsv`、`tests/test_service_sqlite.py::TestCollectRecords` 5 例 |

## 数值要点

- 先验 0.3、强度 5：`(won + 1.5) / (closed + 5)`。
- 4 次结项成交 2 次：原值 0.5 → 平滑 0.388889；配合评分均值 4.5（归一 0.875）得因子 0.583333。
- 1000 次结项成交 600 次：平滑 0.598507，与实测 0.6 只差 0.001493。
- 无结项记录：0.5，`reason` 为 NULL，`deal_rate_smoothed` 为 NULL（中性值不被解释成收缩结果）。
- 2 条结项（1 成交 1 未成交）+ 3 条搁置 + 1 条进行中：分母为 2，因子 0.414286；若把搁置计入分母会变成 0.35。

## 测试与迁移

- pytest 全量 76 用例通过（含 PostgreSQL 16 迁移用例 1 例），退出码 0，见 `test-run.tsv` 与 `raw/pytest.log`。
- 分模块：test_outcome_pure 44、test_service_sqlite 13、test_event_incremental 9、test_nightly_recompute 6、test_migration_sqlite 3、test_migration_pg16 1。
- PostgreSQL 16.16 上 `upgrade head` → `downgrade base` → `upgrade head` 三次均成功，见 `migration-pg16.tsv` 与 `raw/pg16_migration_check.log`。
