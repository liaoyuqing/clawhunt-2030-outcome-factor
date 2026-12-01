# 机读证据目录

所有表格由脚本从真实代码路径生成，不手写数字。每行固定 5 个字段，以 `|` 分隔：

```
AC编号|状态项|期望值|实测值|证据文件
```

`AC编号` 取值 `AC1`–`AC4`；`ALL` 表示交付项/全量用例这类非单条验收的行。

| 文件 | 内容 | 生成方式 |
| --- | --- | --- |
| `factor-numbers.tsv` | 数值表：输入 → 中间量（平滑成交率、满意度归一）→ 因子值，10 个样本量场景 | `scripts/generate_evidence.py` |
| `ac1-smoothing.tsv` | AC1 平滑计算在不同样本量下的正确性 | `scripts/generate_evidence.py` |
| `ac2-neutral.tsv` | AC2 无结项记录取 0.5 且不生成理由（纯函数 + 落库两处） | `scripts/generate_evidence.py` |
| `ac3-event.tsv` | AC3 结项事件到达后该企业统计被更新 | `scripts/generate_evidence.py` |
| `ac4-onhold.tsv` | AC4 搁置商机不计入分母（含反向对照） | `scripts/generate_evidence.py` |
| `negative-control.tsv` | 反向对照：错误实现与正确实现的数值差异必须可分辨 | `scripts/negative_control.py` |
| `test-run.tsv` | pytest 全量与分模块用例统计 | `scripts/collect_test_summary.py` |
| `migration-pg16.tsv` | PostgreSQL 16 上 upgrade / downgrade / upgrade 往返 | `scripts/pg16_migration_check.py` |
| `run-summary.tsv` | 复跑步骤与退出码 | `scripts/run_checks.py` |
| `raw/` | 各步骤的原始输出与 pytest JUnit 报告 | `scripts/run_checks.py` |

## 复现

```bash
python scripts/run_checks.py
```

`generate_evidence.py` 的期望值用 `fractions.Fraction` 独立算一遍（不调用被测函数），实测值来自 `app.factors.outcome`，两者逐行比对，不一致时脚本退出码为 1。

`negative-control.tsv` 是故意做错的对照：无平滑实现、`mean/5` 归一、把搁置计入分母、无记录返回 0，四种错误实现与正确实现的差值都必须超过阈值，否则说明测试区分不出来。

