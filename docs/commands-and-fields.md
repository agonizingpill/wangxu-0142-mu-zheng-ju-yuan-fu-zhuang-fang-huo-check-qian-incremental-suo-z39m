# 请求字段和参照关系

- `stage-area` 读取 hall, rig_height, audience，关联 无外部记录。示例请求 `{"ref": "flybridge", "hall": "河岸黑匣", "rig_height": 8, "audience": true}`。
- `garment-tag` 读取 tag, weave, slot, solvent_sensitive，关联 stages。示例请求 `{"ref": "g-blue", "tag": "BLUE-4", "weave": "棉麻", "slot": "左前", "solvent_sensitive": true, "stages": "flybridge"}`。
- `fire-check` 读取 inspection, terms, issued_on, valid_until, pass_mark，关联 garments。示例请求 `{"ref": "proof-blue", "inspection": "2026-4-A", "terms": "棉麻 外套 干式", "issued_on": "2026-12-09", "valid_until": "2027-01-09", "pass_mark": true, "garments": "g-blue"}`。
- `shelf-rule` 读取 classification, storage_limit, compartment，关联 checks, stages。示例请求 `{"ref": "rule-7", "classification": "front", "storage_limit": 30, "compartment": "东柜", "checks": "proof-blue", "stages": "flybridge"}`。
- `wardrobe-index-mark` 读取 review_date, marker, approved，关联 shelf_rules。示例请求 `{"ref": "ready-7", "review_date": "2026-12-10", "marker": "二号装台席", "approved": true, "shelf_rules": "rule-7"}`。
