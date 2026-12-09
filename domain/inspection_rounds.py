"""Compatibility shim for inspection rounds (``domain.inspection_rounds``)."""
from domain.sampling import (  # noqa: F401
    COUNT_LOWER,
    COUNT_UPPER,
    DEFAULT_ROUND_SIZE,
    coverage,
    find_candidates,
    inspect_round,
    list_rounds,
    open_round,
    open_series,
    parse_spec,
    plan_selection,
    run_series,
)

create_inspection_round = open_round
open_inspection_round = open_round
draw_inspection_round = open_round
inspect_inspection_round = inspect_round
list_inspection_rounds = list_rounds
run_inspection_series = open_series
