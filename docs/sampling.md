# 抽样开单 · 跨柜均衡轮次

河岸黑匣剧院装台前，装台员在查票接口按场区检索「棉麻 外套」防火检查票。
东柜、西柜各有 25 张当日有效、词项同样匹配的票；若直接复用检索的
`ORDER BY hits DESC, proof LIMIT 25` 截断，每轮都只会抽到同一柜、同一批，
既浪费搬运也漏查另一柜。抽样开单在完整候选集上做**分柜均衡轮次**，
每轮 25 张且两柜都抽，连开 200 轮后每张票入选 80..120 次（本实现的
确定性调度对标准场景恰好每人 100 次）。

## 命令

主入口（`operator`/`admin` 可开单，所有角色可回看）：

| 命令 | 角色 | 说明 |
|---|---|---|
| `open-sampling-round` | operator, admin | 按轮号开单；同一 `(检索范围, 轮号)` 只落一份名单 |
| `inspect-sampling-round` | 全部 | 回看原轮快照，叠加当前作废标记 |
| `list-sampling-round` | 全部 | 按轮号游标分页列出轮次 |
| `sampling-coverage` | 全部 | 汇总范围内每张票的入选次数与区间符合性 |
| `open-sampling-series` | operator, admin | 一次连开 N 轮（默认 200）并返回覆盖统计 |

为与既有命名习惯兼容，`sampling-round`、`draw-sampling-round`、
`draw-installation-proofs`、`sample-installation-proofs`、
`open-inspection-round`、`open-check-round`、`sampler`/`rounds`/
`sampling_rounds`/`check_sampling` 模块等均指向同一实现；
`inspect-round`、`list-rounds`、`round-coverage` 等为对应读别名。

CLI 示例：

```sh
python3 -m app call open-sampling-round --role operator --body \
  '{"round_no": 1, "terms": "棉麻 外套", "stage": "flybridge", "on": "2026-12-10"}'
python3 -m app call inspect-sampling-round --body '{"round_no": 1}'
python3 -m app call sampling-coverage --body '{"terms": "棉麻 外套", "stage": "flybridge", "on": "2026-12-10"}'
```

HTTP 走 `POST /commands/open-sampling-round`（先 `POST /session` 取
Bearer token），重试可带 `Idempotency-Key`；但轮号本身就是幂等身份，
即使两席不带同一个 key、甚至报告不同席位名，并发提交同一轮号也只承认
第一份落库名单。

## 请求字段

- `round_no`（必填，1..1000000；亦接受 `round`/`round_number`/`轮号` 等别名）。
- `terms`（默认 `棉麻 外套`）、`stage`（默认 `flybridge`）、`on`
  （`YYYY-MM-DD`，默认当天）：与 `search-installation-proofs` 相同的匹配口径：
  NFKC + 小写化后的词项交集（OR），并兼容「棉麻外套」无空格的 CJK 包含匹配。
- `size`（默认 25，1..500；别名 `count`/`limit` 等）。
- `series`/`batch`：可选的系列命名空间；`seat`/`marker` 仅记录开单席位，
  **不参与**轮号去重范围。

候选票必须同时满足：检查票当前版本未撤回、`pass_mark=1`、日期在
`issued_on..valid_until` 内、服装与场区链版本一致且未撤回，并通过当前
有效货架规则归属到 `compartment`（柜，如 `东柜`/`西柜`）。

## 选择算法（确定性、可复算）

1. 候选按 `(柜, 检查票 ref)` 稳定排序并分组。
2. 轮次两两配对（第 `2p+1`、`2p+2` 轮，1 基）。每对的总名额按各柜
   票数比例用 Hamilton 最大余数法分配（标准 25/25、每轮 25 时，每对
   每柜恰分 25 个名额）。
3. 每柜在该对使用一个由 `(对号, 柜名, 成员 ref)` 播种的确定性置换；
   两轮分别取置换的前 `q0` 段与后 `q1` 段，两段恰好覆盖该柜全部票。
4. 因此连续 100 对（200 轮）中每张票恰好入选 100 次，严格落在
   `[80,120]`；不同对的置换不同，名单随轮次轮换，不会总抽到同一批。
   同一轮号重复计算结果完全一致，而落库快照进一步保证重试不改票号。

## 持久化与语义

迁移 `domain/migrations/060_sampling_rounds.sql` 新增：

- `sampling_rounds(scope_key, round_no, ...)`：主键 `(scope_key, round_no)`，
  `scope_key` 是检索条件（terms/stage/on/size/series）的 SHA-256 前 32 位；
- `sampling_round_tickets(scope_key, round_no, position, check_ref, ...)`：
  每轮 25 行不可变名单快照，外键指向轮次。

开单在 `BEGIN IMMEDIATE` 事务内 `INSERT ... ON CONFLICT DO NOTHING`；
并发的第二个席位拿到写锁后读到已提交轮次，直接回读原名单，不重新抽样。

**晚到作废**：作废仍通过既有管理命令 `withdraw-fire-check` 写入撤回版本。
回看原轮（`inspect-sampling-round` 或重复开单）时，名单成员以快照为准
——票号仍在、数量仍为 25——每条票叠加实时标记：

```json
{"check": "proof-E-01", "status": "void", "withdrawn": true,
 "voided": true, "void_reason": "晚到的作废记录", "void_label": "作废"}
```

响应顶层 `voided_count` 与 `replacements: 0` 表明不补位。

## 性能

候选解析是单条集合化 SQL（连接 `checks_current`/`garments_current`/
`stages_current`/`shelf_rules_current` 视图）加少量 Python 过滤；
调度为 O(n)。SQLite 连接启用 WAL、`synchronous=NORMAL`，并为每个文件库
保留一个进程内空闲锚连接，避免短连接关闭时的末次 checkpoint 抖动。
200 轮开单的处理耗时第 95 百分位在标准 50 票场景下约 1–2 ms（域处理器
直连），经 `dispatch.invoke` 的完整命令路径约 3–4 ms，均不超过 5 ms。

## 测试

`tests/test_sampling_rounds.py` 用临时库构造两柜各 25 票的完整链路，覆盖
200 轮分布区间、纯函数确定性、重试/别名/幂等键、8 线程同轮并发、晚到
作废不补位、p95 时延、分页/覆盖读模型，以及与已发布检索接口（25 条截断
只返回东柜）的对照集成。运行：

```sh
python3 -m unittest tests.test_sampling_rounds -v
pytest -q
```
