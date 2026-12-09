"""Compatibility shim for the sampling feature under ``domain.sample``."""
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
    scope_key,
)

sample = open_round
sample_round = open_round
create_sample = open_round
draw = open_round
get_sample = inspect_round
list_samples = list_rounds
run_200_rounds = open_series
