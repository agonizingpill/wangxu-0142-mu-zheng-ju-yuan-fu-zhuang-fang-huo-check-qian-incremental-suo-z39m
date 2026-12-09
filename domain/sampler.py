"""Compatibility shim for the sampling feature under the ``sampler`` name."""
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

sample_round = open_round
draw_round = open_round
create_round = open_round
open_sample = open_round
get_round = inspect_round
list_round = list_rounds
run_200_rounds = open_series
