# 幕证 · 剧院服装防火检查签增量索引

河岸黑匣剧院装台前需回查衣物防火检查、装台区适用条件及作废记录。服装员扫描旧实物标签，装台审核席发布证据索引，检索端只返回当日可用检查票。

## 工作台命令

| 操作 | HTTP / CLI 命令 | 主输入 | 结果字段 |
|---|---|---|---|
| 装台辖区 | `stage-area` | hall, rig_height, audience | proof_class, cabinet |
| 服装实物标签 | `garment-tag` | tag, weave, slot, solvent_sensitive | entry_key, handling |
| 防火检查票 | `fire-check` | inspection, terms, issued_on, valid_until, pass_mark | grade, validity_days |
| 舞台材料适用条件 | `shelf-rule` | classification, storage_limit, compartment | subject, accepted |
| 装台证据发布戳 | `wardrobe-index-mark` | review_date, marker, approved | proof_state, release_scope |

首次启动需要 Python 3.11.2，无需安装依赖。数据库默认写到 `data/service.sqlite3`。

```sh
python3 -m app seed
python3 -m app demo
python3 -m app commands --role operator
python3 -m app call inspect-wardrobe-index-mark --body '{"ref": "ready-7"}' 
python3 -m unittest
pytest -q
docker compose up -d --build --wait
```

HTTP 的 `POST /session` 接收 `role` 与 `password`，业务指令由 `POST /commands/<命令>` 执行。观测、操作、管理角色的本地开发密码依次为 `viewer-demo`、`operator-demo`、`admin-demo`。

每个业务命令都有 `inspect-`、`history-`、`withdraw-` 和 `list-` 对应入口。首次登记使用 0 版；更新携带 `expected_revision`。查询会逐层核对发布或撤回记录。只有管理角色可撤回记录，历史读取限于操作和管理角色。

运行说明见 [HTTP 命令](docs/http.md)、[持久化](docs/persistence.md)、[业务操作](docs/workflow.md)。采用 MIT 许可证。


## 在线接口

每次发布向 SQLite 按代际追加一张已审批检查票以及词项倒排。可将检索头原子回退到先前代，但每次检索保留独立作废规则并核验检查票有效期。

```sh
python3 -m app call search-installation-proofs --body '{"terms": "棉麻 外套", "stage": "flybridge", "on": "2026-12-10"}'
```

确认数据的在线传播时，查询 `inspect-wardrobe` 可读取持久化回执。

## 跨柜抽样开单

查「棉麻 外套」时东柜、西柜各有 25 张有效票同样匹配；检索接口的 25 条截断按固定次序只返回同一柜的一批。`open-sampling-round` 按轮号在完整候选集上做分柜均衡抽样：每轮 25 张且两柜都覆盖，确定性的成对循环调度保证连开 200 轮后每张票入选 80..120 次（标准场景恰为 100 次），开单 p95 不超过 5 毫秒。轮号是幂等身份——两席并发提交同一轮号只落一份名单，重试与别名入口都不改票号；晚到的 `withdraw-fire-check` 作废只在 `inspect-sampling-round` 回看原轮时给原票号叠加「作废」标记，名单仍为 25 张、不补位。

```sh
python3 -m app call open-sampling-round --role operator \
  --body '{"round_no": 1, "terms": "棉麻 外套", "stage": "flybridge", "on": "2026-12-10"}'
python3 -m app call inspect-sampling-round --body '{"round_no": 1}'
python3 -m app call open-sampling-series --role operator --body '{"rounds": 200, "terms": "棉麻 外套", "stage": "flybridge", "on": "2026-12-10"}'
```

详见 [抽样开单](docs/sampling.md)；验收测试见 `tests/test_sampling_rounds.py`。
