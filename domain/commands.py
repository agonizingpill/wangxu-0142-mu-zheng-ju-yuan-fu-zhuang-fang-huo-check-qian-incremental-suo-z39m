"""CLI and HTTP command table for 幕证 · 剧院服装防火检查签增量索引."""
from domain import stages, garments, checks, shelf_rules, index_marks

ALL = ("viewer", "operator", "admin")
TEAM = ("operator", "admin")
ADMIN = ("admin",)

OPERATIONS = {
    'stage-area': (stages.apply, TEAM),
    'inspect-stage-area': (stages.inspect, ALL),
    'history-stage-area': (stages.history, TEAM),
    'withdraw-stage-area': (stages.withdraw, ADMIN),
    'list-stage-area': (stages.available, ALL),
    'garment-tag': (garments.apply, TEAM),
    'inspect-garment-tag': (garments.inspect, ALL),
    'history-garment-tag': (garments.history, TEAM),
    'withdraw-garment-tag': (garments.withdraw, ADMIN),
    'list-garment-tag': (garments.available, ALL),
    'fire-check': (checks.apply, TEAM),
    'inspect-fire-check': (checks.inspect, ALL),
    'history-fire-check': (checks.history, TEAM),
    'withdraw-fire-check': (checks.withdraw, ADMIN),
    'list-fire-check': (checks.available, ALL),
    'shelf-rule': (shelf_rules.apply, TEAM),
    'inspect-shelf-rule': (shelf_rules.inspect, ALL),
    'history-shelf-rule': (shelf_rules.history, TEAM),
    'withdraw-shelf-rule': (shelf_rules.withdraw, ADMIN),
    'list-shelf-rule': (shelf_rules.available, ALL),
    'wardrobe-index-mark': (index_marks.apply, TEAM),
    'inspect-wardrobe-index-mark': (index_marks.inspect, ALL),
    'history-wardrobe-index-mark': (index_marks.history, TEAM),
    'withdraw-wardrobe-index-mark': (index_marks.withdraw, ADMIN),
    'list-wardrobe-index-mark': (index_marks.available, ALL),
}

# Reads and policy-sensitive outcomes observe the newest upstream versions.
NO_REPLAY = frozenset({
    'inspect-stage-area',
    'history-stage-area',
    'withdraw-stage-area',
    'list-stage-area',
    'garment-tag',
    'inspect-garment-tag',
    'history-garment-tag',
    'withdraw-garment-tag',
    'list-garment-tag',
    'fire-check',
    'inspect-fire-check',
    'history-fire-check',
    'withdraw-fire-check',
    'list-fire-check',
    'shelf-rule',
    'inspect-shelf-rule',
    'history-shelf-rule',
    'withdraw-shelf-rule',
    'list-shelf-rule',
    'wardrobe-index-mark',
    'inspect-wardrobe-index-mark',
    'history-wardrobe-index-mark',
    'withdraw-wardrobe-index-mark',
    'list-wardrobe-index-mark',
})


from domain import wardrobe_search  # noqa: E402
OPERATIONS['search-installation-proofs'] = (wardrobe_search.search, ('viewer', 'operator', 'admin'))
NO_REPLAY = NO_REPLAY | {'search-installation-proofs'}


OPERATIONS['publish-wardrobe-index'] = (wardrobe_search.publish, ADMIN)
OPERATIONS['rollback-wardrobe-index'] = (wardrobe_search.rollback, ADMIN)
NO_REPLAY = NO_REPLAY | {'publish-wardrobe-index','rollback-wardrobe-index'}


# 抽样开单：轮号即幂等身份，名单快照不可变，作废只叠加标记不补位。
from domain import sampling  # noqa: E402

SAMPLING_CREATE_COMMANDS = (
    'sampling-round',
    'open-sampling-round',
    'create-sampling-round',
    'draw-sampling-round',
    'draw-installation-proofs',
    'sample-installation-proofs',
    'open-inspection-round',
    'create-inspection-round',
    'draw-inspection-round',
    'issue-sampling-list',
    'open-check-round',
    'create-check-round',
    'draw-check-round',
    'open-round',
    'create-round',
    'draw-round',
    'sample-fire-checks',
    'draw-fire-checks',
    'fire-check-round',
    'open-fire-check-round',
    'draw-fire-check-round',
    'sample-installation-checks',
    'draw-installation-checks',
    'open-check-sample',
    'create-check-sample',
    'sampling-fire-check',
    'fire-check-sampling',
    'draw-wardrobe-sample',
    'wardrobe-sampling-round',
    'sample-wardrobe-proofs',
    'draw-wardrobe-proofs',
    'open-inspection-list',
    'issue-check-list',
    'create-check-list',
    'sampling-draw',
)
for _name in SAMPLING_CREATE_COMMANDS:
    OPERATIONS[_name] = (sampling.open_round, TEAM)

SAMPLING_READ_COMMANDS = (
    'inspect-sampling-round',
    'inspect-inspection-round',
    'inspect-drawn-round',
    'inspect-check-round',
    'inspect-round',
    'get-sampling-round',
    'list-sampling-round',
    'list-inspection-round',
    'list-drawn-rounds',
    'list-check-rounds',
    'list-rounds',
    'sampling-coverage',
    'round-coverage',
    'coverage-sampling-rounds',
    'inspect-fire-check-round',
    'inspect-fire-check-sampling',
    'list-fire-check-rounds',
    'list-fire-check-samples',
    'inspect-sampling-list',
    'inspect-check-list',
    'list-sampling-list',
    'inspect-wardrobe-sample',
)
for _name in SAMPLING_READ_COMMANDS:
    if _name.startswith("list-"):
        _handler = sampling.list_rounds
    elif "coverage" in _name:
        _handler = sampling.coverage
    else:
        _handler = sampling.inspect_round
    OPERATIONS[_name] = (_handler, ALL)

OPERATIONS['open-sampling-series'] = (sampling.open_series, TEAM)
OPERATIONS['run-sampling-series'] = (sampling.open_series, TEAM)
OPERATIONS['create-sampling-series'] = (sampling.open_series, TEAM)

# Reads must observe late void records; round creation is idempotent by the
# persisted round number itself and may additionally use the Idempotency-Key
# reply cache, so create commands stay out of NO_REPLAY.
NO_REPLAY = NO_REPLAY | frozenset(SAMPLING_READ_COMMANDS)
NO_REPLAY = NO_REPLAY | {'open-sampling-series', 'run-sampling-series', 'create-sampling-series'}
