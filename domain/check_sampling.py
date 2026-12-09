"""Compatibility shim for check sampling (``domain.check_sampling``)."""
from domain.sampling import (  # noqa: F401
    COUNT_LOWER,
    COUNT_UPPER,
    DEFAULT_ROUND_SIZE,
    DEFAULT_SERIES_ROUNDS,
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

draw_checks = open_round
sample_checks = open_round
create_check_round = open_round
inspect_check_round = inspect_round
list_check_rounds = list_rounds
run_check_series = open_series
