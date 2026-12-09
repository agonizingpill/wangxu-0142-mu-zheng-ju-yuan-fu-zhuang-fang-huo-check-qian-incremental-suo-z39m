"""Compatibility entry point for the sampling-rounds feature.

The implementation lives in :mod:`domain.sampling`; this module re-exports the
public surface so tests and callers using the ``sampling_rounds`` name keep
working.
"""
from domain.sampling import (  # noqa: F401
    COUNT_LOWER,
    COUNT_UPPER,
    DEFAULT_ROUND_SIZE,
    DEFAULT_SERIES_ROUNDS,
    coverage,
    coverage_counts,
    find_candidates,
    inspect_round,
    list_rounds,
    open_round,
    open_series,
    parse_criteria,
    parse_spec,
    plan_selection,
    run_series,
    scope_key,
    terms_match,
)

create_round = open_round
draw_round = open_round
inspect_sampling_round = inspect_round
list_sampling_round = list_rounds
create_sampling_series = open_series
run_sampling_series = open_series
