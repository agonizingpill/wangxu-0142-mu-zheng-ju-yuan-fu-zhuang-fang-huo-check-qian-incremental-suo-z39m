# 业务操作路径

河岸黑匣剧院装台前需回查衣物防火检查、装台区适用条件及作废记录。服装员扫描旧实物标签，装台审核席发布证据索引，检索端只返回当日可用检查票。

| 接续来源 | 操作 | 可核验结果 |
|---|---|---|
| 上游登记 | `stage-area` | `{"proof_class": "front", "cabinet": "河岸黑匣/8m"}` |
| stages | `garment-tag` | `{"entry_key": "blue-4", "handling": "isolate-solvent"}` |
| garments | `fire-check` | `{"grade": "passed", "validity_days": 31}` |
| checks、stages | `shelf-rule` | `{"subject": "东柜", "accepted": 1}` |
| shelf_rules | `wardrobe-index-mark` | `{"proof_state": "ready", "release_scope": "东柜"}` |

先执行 `python3 -m app demo`。示例会在临时数据库内重放当前结果、传入脏输入、撤回源记录、重新读取下游结果。`fixtures/desk.json` 可作为真实输入格式示例。


`publish-wardrobe-index` 需要 `mark` 与上次写入游标 `previous`。`rollback-wardrobe-index` 需要线上 `expected` 与 `generation` 目标代。`withdraw-fire-check` 写入作废记录，之后任何代际都无权回显对应检查票。
