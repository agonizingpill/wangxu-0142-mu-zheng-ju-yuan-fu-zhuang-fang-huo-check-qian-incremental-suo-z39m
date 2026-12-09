"""Compatibility shim for the drawing/round feature under ``domain.draw``."""
from domain.sampling import (  # noqa: F401
    coverage,
    find_candidates,
    inspect_round,
    list_rounds,
    open_round,
    open_series,
    plan_selection,
    run_series,
)

draw_round = open_round
draw_tickets = open_round
draw_installation_proofs = open_round
get_round = inspect_round
list_round = list_rounds
run_rounds = open_series
