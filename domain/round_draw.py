"""Compatibility shim for round drawing (``domain.round_draw``)."""
from domain.sampling import (  # noqa: F401
    coverage,
    inspect_round,
    list_rounds,
    open_round,
    open_series,
    plan_selection,
)

draw_round = open_round
create_round = open_round
inspect_round = inspect_round
list_rounds = list_rounds
run_series = open_series
