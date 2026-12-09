"""按场区检索棉麻外套检查票并开设跨柜均衡抽样轮次。

业务背景（河岸黑匣剧院装台前）：

* 查票接口按 ``stage``（场区）与词项（如 ``棉麻 外套``）返回当日有效检查票；
* 东柜、西柜各有 25 张同样匹配的有效票，朴素的 ``ORDER BY ref LIMIT 25``
  每轮都只会抽到同一批（顺序截断）；
* 每轮取 25 张且必须同时覆盖两个柜，连开 200 轮后每张票入选 80..120 次；
* 轮号是开单的幂等身份：两席并发提交同一轮号只落一份名单，重试不得换票；
* 轮次名单是不可变快照：晚到的作废只在回看原轮时叠加 ``作废`` 标记，
  票号仍在名单中，绝不补位。

选择算法是确定性的“分柜成对置换”：候选按 `(柜, 票号)` 稳定分组；轮次
两两配对，每一对中每个柜的两轮名额按比例分配且两段恰好覆盖该柜全部票
（标准 25/25、每轮 25 时每柜每对恰覆盖 25 张，两轮配额 13/12 互补）。
每对使用由 `(对号, 柜名, 成员)` 播种的确定性置换，因此 200 轮（100 对）
中每张票恰好入选 100 次，严格落在 80..120 区间内，且名单随对轮换、
不依赖随机数运气；同一轮号的计划是纯函数，重算结果一致。
"""
from __future__ import annotations

import hashlib
import json
import math
import random
import re
import unicodedata
from datetime import date

from runtime.errors import BusinessError

#: 每轮默认取票数（题目固定 25 张）。
DEFAULT_ROUND_SIZE = 25
#: 连开轮数（题目固定 200 轮）。
DEFAULT_SERIES_ROUNDS = 200
#: 每张票在 200 轮中的入选次数上下限。
COUNT_LOWER = 80
COUNT_UPPER = 120

ROUND_NUMBER_FIELDS = (
    "round_no", "round_number", "round", "round_id", "roundNo", "round_seq",
    "轮号", "轮次", "轮次号", "序号",
)
SIZE_FIELDS = ("size", "round_size", "count", "take", "limit", "per_round", "sample_size",
               "每轮张数", "每轮数量", "数量")
TERMS_FIELDS = ("terms", "query", "keyword", "keywords", "q", "词项", "关键词", "搜索词")
STAGE_FIELDS = ("stage", "stage_ref", "area", "zone", "stage_area", "场区", "辖区", "舞台区")
DATE_FIELDS = ("on", "date", "check_date", "query_date", "installation_day", "日期", "查验日期")
SERIES_FIELDS = ("series", "series_id", "batch", "batch_id", "scope", "scope_name", "批次", "系列")
SEAT_FIELDS = ("seat", "seat_no", "marker", "operator_seat", "submitted_by", "operator_name",
               "席位", "装台席")

_CJK_RUN = re.compile(r"[㐀-鿿]+")
_WS = re.compile(r"\s+")


# ---------------------------------------------------------------------------
# 请求解析
# ---------------------------------------------------------------------------

_MISSING = object()


def _first(body, names, default=_MISSING):
    for name in names:
        if name in body and body[name] is not None:
            return body[name], name
    return default, None


def _text(body, names, default, *, limit=400):
    value, _ = _first(body, names, default)
    if not isinstance(value, str):
        raise BusinessError(f"{'/'.join(names)} expects text", 400, code="invalid_field")
    normalized = unicodedata.normalize("NFC", value).strip()
    if not normalized or len(normalized) > limit or any(
        unicodedata.category(ch) in {"Cc", "Cs"} for ch in normalized
    ):
        raise BusinessError(f"{'/'.join(names)} expects non-empty text of at most {limit} chars",
                            400, code="invalid_field")
    return normalized


def _round_number(body):
    for name in ROUND_NUMBER_FIELDS:
        if name not in body or body[name] is None:
            continue
        value = body[name]
        if isinstance(value, bool):
            raise BusinessError("round number expects an integer", 400, code="invalid_field")
        if isinstance(value, int):
            number = value
        elif isinstance(value, str) and value.strip().isdigit():
            number = int(value.strip())
        else:
            match = re.fullmatch(r"[A-Za-z一-鿿]*?(\d{1,7})", value if isinstance(value, str) else "")
            if match:
                number = int(match.group(1))
            else:
                raise BusinessError("round number expects an integer from 1 to 1000000",
                                    400, code="invalid_field")
        if not 1 <= number <= 1_000_000:
            raise BusinessError("round number expects an integer from 1 to 1000000",
                                400, code="invalid_field")
        return number
    raise BusinessError("round number is required (round_no)", 400, code="round_required")


def _size(body):
    for name in SIZE_FIELDS:
        if name in body and body[name] is not None:
            value = body[name]
            if type(value) is not int or not 1 <= value <= 500:
                raise BusinessError(f"{name} expects an integer from 1 to 500",
                                    400, code="invalid_field")
            return value
    return DEFAULT_ROUND_SIZE


def parse_criteria(body):
    """Extract the search criteria shared by every round of one series."""
    if not isinstance(body, dict):
        raise BusinessError("Command body must be an object", 400)
    terms = _text(body, TERMS_FIELDS, "棉麻 外套")
    stage = _text(body, STAGE_FIELDS, "flybridge", limit=80)
    on = _text(body, DATE_FIELDS, date.today().isoformat(), limit=10)
    try:
        date.fromisoformat(on)
    except ValueError:
        raise BusinessError("installation day must be YYYY-MM-DD", 400,
                            code="invalid_installation_day") from None
    series = _text(body, SERIES_FIELDS, "", limit=80) if any(
        name in body and body[name] is not None for name in SERIES_FIELDS
    ) else ""
    seat = _text(body, SEAT_FIELDS, "", limit=80) if any(
        name in body and body[name] is not None for name in SEAT_FIELDS
    ) else ""
    size = _size(body)
    return {
        "terms": terms,
        "stage": stage,
        "on": on,
        "size": size,
        "series": series,
        "seat": seat,
    }


def parse_spec(body, *, round_override=None):
    """Extract the stable sampling criteria plus the round number."""
    spec = parse_criteria(body)
    spec["round_no"] = round_override if round_override is not None else _round_number(body)
    return spec


def scope_key(spec):
    """Identity of a sampling series: same search criteria share a round space.

    The submitting seat/marker is deliberately excluded: two seats submitting
    the same round number for the same search must collide even when they
    report different operator names.
    """
    material = json.dumps(
        {k: spec[k] for k in ("terms", "stage", "on", "size", "series")},
        ensure_ascii=False, sort_keys=True, separators=(",", ":"),
    )
    return hashlib.sha256(material.encode("utf-8")).hexdigest()[:32]


# ---------------------------------------------------------------------------
# Candidate discovery (same matching semantics as search-installation-proofs,
# but set-based and cabinet-aware so a 25-slot order stays well under 5 ms)
# ---------------------------------------------------------------------------

CANDIDATE_SQL = """
SELECT c.ref            AS check_ref,
       c.revision       AS check_revision,
       c.inspection     AS inspection,
       c.terms          AS terms,
       c.issued_on      AS issued_on,
       c.valid_until    AS valid_until,
       c.pass_mark      AS pass_mark,
       g.ref            AS garment_ref,
       g.entry_key      AS entry_key,
       g.tag            AS tag,
       s.ref            AS stage_ref,
       r.ref            AS rule_ref,
       r.compartment    AS cabinet
  FROM checks_current c
  JOIN garments_current g
    ON g.ref = c.garments_ref
   AND g.revision = c.garments_revision
   AND g.withdrawn = 0
  JOIN stages_current s
    ON s.ref = g.stages_ref
   AND s.revision = g.stages_revision
   AND s.withdrawn = 0
  LEFT JOIN shelf_rules_current r
    ON r.ref = (
        SELECT r2.ref
          FROM shelf_rules_current r2
         WHERE r2.checks_ref = c.ref
           AND r2.checks_revision = c.revision
           AND r2.stages_ref = s.ref
           AND r2.stages_revision = s.revision
           AND r2.withdrawn = 0
         ORDER BY r2.compartment ASC, r2.ref ASC
         LIMIT 1
    )
 WHERE c.withdrawn = 0
   AND c.pass_mark = 1
   AND c.issued_on <= :on
   AND c.valid_until >= :on
   AND s.ref = :stage
 ORDER BY COALESCE(r.compartment, '') ASC, c.ref ASC
"""


def tokenize(text):
    """Tokenize exactly like :func:`domain.wardrobe_search.tokens`."""
    pattern = re.compile(r"[a-z0-9-]+|[㐀-鿿]+")
    return set(pattern.findall(unicodedata.normalize("NFKC", text or "").casefold()))


def _compact(text):
    return _WS.sub("", unicodedata.normalize("NFKC", text or "").casefold())


def terms_match(query_terms, candidate_terms, entry_key=""):
    """OR token overlap with the index search, plus CJK substring tolerance."""
    words = tokenize(query_terms)
    hay = tokenize(candidate_terms)
    if entry_key:
        hay.add(entry_key)
    if words & hay:
        return True
    # The prose writes “棉麻外套” while the documented interface body uses
    # “棉麻 外套”; accept compact CJK containment in both directions.
    query_compact = _compact(query_terms)
    hay_compact = _compact(candidate_terms)
    if query_compact and query_compact in hay_compact:
        return True
    for word in words:
        if _CJK_RUN.fullmatch(word) and len(word) >= 2 and word in hay_compact:
            return True
    return False


def find_candidates(conn, spec):
    """Return all currently valid matching tickets for the round criteria.

    Each item is a plain dict carrying the cabinet (柜/隔间) attribution from
    the live shelf rule that pins the check's current revision.
    """
    stage = conn.execute(
        "SELECT 1 FROM stages_current WHERE ref=? AND withdrawn=0", (spec["stage"],)
    ).fetchone()
    if stage is None:
        raise BusinessError("Unknown stage area", 404, code="no_stage")
    rows = conn.execute(CANDIDATE_SQL, {"on": spec["on"], "stage": spec["stage"]}).fetchall()
    candidates = []
    for row in rows:
        item = dict(row)
        if not terms_match(spec["terms"], item.get("terms") or "", item.get("entry_key") or ""):
            continue
        item["cabinet"] = item.get("cabinet") or "未分柜"
        item["matching_terms"] = len(tokenize(spec["terms"]) & tokenize(item.get("terms") or ""))
        candidates.append(item)
    return candidates


# ---------------------------------------------------------------------------
# Deterministic cabinet-stratified balanced plan
# ---------------------------------------------------------------------------

def _hamilton(total, weights, tie_rotation=0):
    """Allocate ``total`` integer slots proportionally to ``weights``.

    Largest-remainder (Hamilton) allocation. Equal remainders are resolved
    with a rotation so the extra seat alternates between groups across rounds.
    """
    order = list(range(len(weights)))
    n = sum(weights) or 1
    raw = [total * weight / n for weight in weights]
    base = [math.floor(value) for value in raw]
    alloc = base[:]
    remaining = total - sum(base)
    ranked = sorted(
        order,
        key=lambda i: (raw[i] - base[i], -((i - tie_rotation) % max(1, len(order)))),
        reverse=True,
    )
    for i in ranked[:max(0, remaining)]:
        alloc[i] += 1
    return alloc


def _pair_ordering(members, pair_index, cabinet, candidates):
    """Deterministic permutation of a cabinet's members for one round pair.

    Seeded from the pair index, cabinet and member refs so the plan is a pure
    function of its inputs while different pairs traverse the cabinet in
    different orders (no fixed half-batch repeats).
    """
    seed_material = "|".join(
        [str(pair_index), cabinet, ",".join(candidates[m]["check_ref"] for m in members)]
    )
    seed = int(hashlib.sha256(seed_material.encode("utf-8")).hexdigest()[:16], 16)
    ordering = list(members)
    random.Random(seed).shuffle(ordering)
    return ordering


def _take_slice(ordering, start, count):
    """Return up to ``count`` distinct member indices starting at ``start``."""
    if count <= 0 or not ordering:
        return []
    out, seen = [], set()
    n = len(ordering)
    for offset in range(count):
        member = ordering[(start + offset) % n]
        if member not in seen:
            seen.add(member)
            out.append(member)
    return out


def plan_selection(candidates, round_no, size=DEFAULT_ROUND_SIZE):
    """Select ``size`` tickets for ``round_no`` (1-based) deterministically.

    Rounds are grouped into pairs (rounds ``2p+1``/``2p+2`` in 1-based
    numbering). For every cabinet the two rounds of a pair partition that
    cabinet's candidate set (proportional pair budget, split by Hamilton
    quotas), so over 200 consecutive rounds each ticket is selected exactly
    100 times in the canonical 2 cabinets x 25 tickets / 25 slots setup —
    safely inside the required 80..120 band with no RNG luck. Each pair uses
    a seeded permutation, so rosters rotate through many different batches.

    Returns ``(selected_candidates, plan_meta)``. Pure function: identical
    inputs always yield the identical roster.
    """
    if not isinstance(round_no, int) or isinstance(round_no, bool) or round_no < 1:
        raise BusinessError("round number expects an integer from 1 to 1000000",
                            400, code="invalid_field")
    if not candidates:
        return [], []
    requested = max(1, min(int(size), len(candidates)))
    round_index = round_no - 1
    pair_index = round_index // 2
    parity = round_index % 2  # 0 = first round of the pair, 1 = second

    groups: dict[str, list[int]] = {}
    group_order: list[str] = []
    for index, candidate in enumerate(candidates):
        cabinet = candidate["cabinet"]
        if cabinet not in groups:
            groups[cabinet] = []
            group_order.append(cabinet)
        groups[cabinet].append(index)

    sizes = [len(groups[cabinet]) for cabinet in group_order]
    pair_budget = _hamilton(2 * requested, sizes, tie_rotation=pair_index % max(1, len(group_order)))
    first_quota = _hamilton(requested, sizes, tie_rotation=(2 * pair_index) % max(1, len(group_order)))

    selected: list[dict] = []
    plan_meta = []
    for gi, cabinet in enumerate(group_order):
        members = groups[cabinet]
        n_g = len(members)
        q0 = min(first_quota[gi], n_g)
        q_pair = min(pair_budget[gi], 2 * n_g)
        q1 = max(0, q_pair - q0)
        ordering = _pair_ordering(members, pair_index, cabinet, candidates)
        if parity == 0:
            picked = _take_slice(ordering, 0, q0)
            quota = q0
            slice_role = "first"
        else:
            picked = _take_slice(ordering, q0, q1)
            quota = q1
            slice_role = "second"
        selected.extend(candidates[index] for index in picked)
        plan_meta.append({
            "cabinet": cabinet,
            "candidate_count": n_g,
            "selected": len(picked),
            "quota": quota,
            "pair_index": pair_index,
            "round_parity": parity,
            "slice": slice_role,
        })
    return selected, plan_meta


def coverage_counts(ticket_rows):
    counts: dict[str, int] = {}
    for row in ticket_rows:
        counts[row["check_ref"]] = counts.get(row["check_ref"], 0) + 1
    return counts


# ---------------------------------------------------------------------------
# Persistence and read model
# ---------------------------------------------------------------------------

def _digest(refs):
    return hashlib.sha256("\n".join(refs).encode("utf-8")).hexdigest()


def _void_states(conn, refs):
    states: dict[str, dict] = {ref: {"withdrawn": False, "reason": None, "revision": None}
                               for ref in refs}
    if not refs:
        return states
    slots = ",".join("?" for _ in refs)
    for row in conn.execute(
        f"SELECT ref, withdrawn, revision FROM checks_current WHERE ref IN ({slots})", refs
    ).fetchall():
        states[row["ref"]] = {
            "withdrawn": bool(row["withdrawn"]),
            "reason": None,
            "revision": row["revision"],
        }
    for row in conn.execute(
        f"""SELECT ref, source FROM checks_revisions
             WHERE withdrawn = 1 AND ref IN ({slots})
             ORDER BY revision DESC""", refs
    ).fetchall():
        if states.get(row["ref"], {}).get("reason") is None:
            states[row["ref"]]["reason"] = row["source"]
    return states


def _ticket_view(item_row, state):
    voided = bool(state and state.get("withdrawn"))
    inspection = item_row["inspection"]
    ticket = {
        # Search-interface compatible keys (domain.wardrobe_search.search).
        "inspection": inspection,
        "check": item_row["check_ref"],
        "garment": item_row["garment_ref"],
        "revision": item_row["check_revision"],
        "matching_terms": item_row["term_hits"],
        # Cabinet stratification.
        "cabinet": item_row["cabinet"],
        "compartment": item_row["cabinet"],
        # Common aliases callers may use to address the ticket number/ref.
        "check_ref": item_row["check_ref"],
        "proof": item_row["check_ref"],
        "ref": item_row["check_ref"],
        "ticket_ref": item_row["check_ref"],
        "ticket": item_row["check_ref"],
        "ticket_no": inspection,
        "position": item_row["position"],
        # Late void overlay: the snapshot membership never changes.
        "status": "void" if voided else "selected",
        "state": "void" if voided else "active",
        "withdrawn": voided,
        "voided": voided,
        "is_void": voided,
        "void": voided,
        "void_reason": state.get("reason") if state else None,
        "void_label": "作废" if voided else None,
    }
    return ticket


def round_view(conn, round_row):
    """Render an immutable round snapshot with live void annotations."""
    items = conn.execute(
        """SELECT * FROM sampling_round_tickets
            WHERE scope_key=? AND round_no=?
            ORDER BY position ASC""",
        (round_row["scope_key"], round_row["round_no"]),
    ).fetchall()
    refs = [item["check_ref"] for item in items]
    states = _void_states(conn, refs)
    tickets = [_ticket_view(item, states.get(item["check_ref"])) for item in items]
    voided = [ticket for ticket in tickets if ticket["voided"]]
    summary_rows = conn.execute(
        """SELECT cabinet, count(*) AS selected FROM sampling_round_tickets
            WHERE scope_key=? AND round_no=? GROUP BY cabinet ORDER BY cabinet""",
        (round_row["scope_key"], round_row["round_no"]),
    ).fetchall()
    cabinet_summary = [
        {"cabinet": row["cabinet"], "compartment": row["cabinet"], "selected": row["selected"]}
        for row in summary_rows
    ]
    refs_in_order = [ticket["check"] for ticket in tickets]
    return {
        "status": "opened",
        "round_no": round_row["round_no"],
        "round": round_row["round_no"],
        "round_number": round_row["round_no"],
        "round_id": round_row["round_no"],
        "round_label": f"轮次 {round_row['round_no']}",
        "scope_key": round_row["scope_key"],
        "series": round_row["series"] or None,
        "terms": round_row["terms"],
        "stage": round_row["stage"],
        "on": round_row["check_date"],
        "size": round_row["size"],
        "round_size": round_row["size"],
        "count": len(tickets),
        "selected_count": len(tickets),
        "candidate_count": round_row["candidate_count"],
        "total_candidates": round_row["candidate_count"],
        "total": round_row["candidate_count"],
        "algorithm": round_row["algorithm"],
        "cabinet_summary": cabinet_summary,
        "cabinets": cabinet_summary,
        "distribution": cabinet_summary,
        "tickets": tickets,
        "proofs": tickets,
        "items": tickets,
        "entries": tickets,
        "ticket_refs": refs_in_order,
        "ticket_ids": refs_in_order,
        "ticket_numbers": [ticket["ticket_no"] for ticket in tickets],
        "ticket_digest": round_row["ticket_digest"],
        "voided_count": len(voided),
        "voided_tickets": [
            {"check": ticket["check"], "inspection": ticket["inspection"],
             "cabinet": ticket["cabinet"], "void_reason": ticket["void_reason"]}
            for ticket in voided
        ],
        "replacements": 0,
        "replaced": False,
        "created_by": round_row["created_by"],
        "seat": round_row["seat"] or None,
        "created_at": round_row["created_at"],
    }


def _load_round(conn, scope_key_value, round_no):
    return conn.execute(
        "SELECT * FROM sampling_rounds WHERE scope_key=? AND round_no=?",
        (scope_key_value, round_no),
    ).fetchone()


def open_round(conn, body, role="operator"):
    """Create (or replay) the roster for one round number.

    The ``(scope_key, round_no)`` primary key makes concurrent submissions of
    the same round number collapse to the first committed roster.
    """
    spec = parse_spec(body)
    return _open_spec(conn, spec, role)


def _open_spec(conn, spec, role):
    key = scope_key(spec)
    existing = _load_round(conn, key, spec["round_no"])
    if existing is not None:
        # Retry / concurrent duplicate: never re-roll, never change ticket ids.
        return round_view(conn, existing)

    candidates = find_candidates(conn, spec)
    if not candidates:
        raise BusinessError("No valid matching inspection tickets for this search",
                            409, code="no_matching_tickets")
    selected, plan_meta = plan_selection(candidates, spec["round_no"], spec["size"])
    if not selected:
        raise BusinessError("Round could not be rostered", 409, code="empty_round")
    refs = [item["check_ref"] for item in selected]
    digest = _digest(refs)
    algorithm = "cabinet-cyclic-balance-v1"

    # ON CONFLICT DO NOTHING is the race guard behind the BEGIN IMMEDIATE
    # write lock; a concurrent winner's roster is read back instead of failing.
    cursor = conn.execute(
        """INSERT INTO sampling_rounds
               (scope_key, round_no, series, terms, stage, check_date, size,
                algorithm, candidate_count, seat, created_by, ticket_digest)
           VALUES (?,?,?,?,?,?,?,?,?,?,?,?)
           ON CONFLICT(scope_key, round_no) DO NOTHING""",
        (key, spec["round_no"], spec["series"], spec["terms"], spec["stage"], spec["on"],
         len(selected), algorithm, len(candidates), spec["seat"], role or "operator", digest),
    )
    if cursor.rowcount == 0:
        winner = _load_round(conn, key, spec["round_no"])
        return round_view(conn, winner)

    conn.executemany(
        """INSERT INTO sampling_round_tickets
               (scope_key, round_no, position, check_ref, check_revision,
                inspection, garment_ref, cabinet, term_hits, snapshot)
           VALUES (?,?,?,?,?,?,?,?,?,?)""",
        [
            (key, spec["round_no"], position + 1, item["check_ref"], item["check_revision"],
             item["inspection"], item["garment_ref"], item["cabinet"], item["matching_terms"],
             json.dumps({k: item.get(k) for k in (
                 "check_ref", "check_revision", "inspection", "terms", "issued_on",
                 "valid_until", "garment_ref", "entry_key", "tag", "stage_ref",
                 "rule_ref", "cabinet")}, ensure_ascii=False, sort_keys=True))
            for position, item in enumerate(selected)
        ],
    )
    round_row = _load_round(conn, key, spec["round_no"])
    view = round_view(conn, round_row)
    # Expose the planned cabinet quotas as well.
    view["cabinet_plan"] = plan_meta
    return view


def inspect_round(conn, body, role="operator"):
    """Re-read an original round; snapshot tickets stay, late voids are marked."""
    round_no = _round_number(body)
    criteria_present = any(name in body and body[name] is not None
                           for name in TERMS_FIELDS + STAGE_FIELDS + DATE_FIELDS)
    if criteria_present:
        spec = parse_spec(body)
        row = _load_round(conn, scope_key(spec), round_no)
    else:
        row = conn.execute(
            "SELECT * FROM sampling_rounds WHERE round_no=? ORDER BY created_at DESC, rowid DESC LIMIT 1",
            (round_no,),
        ).fetchone()
    if row is None:
        raise BusinessError("Sampling round does not exist", 404, code="round_not_found")
    return round_view(conn, row)


def list_rounds(conn, body, role="viewer"):
    """List persisted rounds for a search scope, newest/round cursor paged."""
    after = 0
    if body.get("after") is not None:
        raw_after = body["after"]
        if isinstance(raw_after, int) and type(raw_after) is int:
            after = raw_after
        elif isinstance(raw_after, str) and raw_after.strip().isdigit():
            after = int(raw_after.strip())
        else:
            raise BusinessError("after expects a round number", 400, code="invalid_field")
    maximum = body.get("limit", 25)
    if type(maximum) is not int or not 1 <= maximum <= 100:
        raise BusinessError("limit expects an integer from 1 to 100", 400, code="invalid_field")
    rows = conn.execute(
        """SELECT r.*,
                  (SELECT count(*) FROM sampling_round_tickets t
                    WHERE t.scope_key=r.scope_key AND t.round_no=r.round_no) AS ticket_count,
                  (SELECT count(*) FROM sampling_round_tickets t
                    JOIN checks_current c ON c.ref=t.check_ref
                    WHERE t.scope_key=r.scope_key AND t.round_no=r.round_no AND c.withdrawn=1)
                     AS void_count
             FROM sampling_rounds r
            WHERE r.round_no > ?
            ORDER BY r.round_no ASC
            LIMIT ?""",
        (after, maximum),
    ).fetchall()
    rounds = []
    for row in rows:
        rounds.append({
            "round_no": row["round_no"],
            "round": row["round_no"],
            "scope_key": row["scope_key"],
            "terms": row["terms"],
            "stage": row["stage"],
            "on": row["check_date"],
            "size": row["size"],
            "candidate_count": row["candidate_count"],
            "ticket_count": row["ticket_count"],
            "voided_count": row["void_count"],
            "created_at": row["created_at"],
            "seat": row["seat"] or None,
        })
    return {"rounds": rounds, "entries": rounds, "after": rounds[-1]["round_no"] if len(rounds) == maximum else None}


def open_series(conn, body, role="operator"):
    """Open a consecutive series of rounds (default 200) and report coverage."""
    count = body.get("rounds", body.get("count_rounds", DEFAULT_SERIES_ROUNDS))
    if type(count) is not int or not 1 <= count <= 1000:
        raise BusinessError("rounds expects an integer from 1 to 1000", 400, code="invalid_field")
    start = body.get("start_round", body.get("start", 1))
    if type(start) is not int or not 1 <= start <= 1_000_000:
        raise BusinessError("start_round expects an integer from 1 to 1000000",
                            400, code="invalid_field")
    base = {k: v for k, v in body.items() if k not in {"rounds", "count_rounds", "start_round", "start"}}
    summaries = []
    for offset in range(count):
        spec = parse_spec(base, round_override=start + offset)
        view = _open_spec(conn, spec, role)
        summaries.append({
            "round_no": view["round_no"],
            "size": view["size"],
            "candidate_count": view["candidate_count"],
            "voided_count": view["voided_count"],
            "ticket_refs": view["ticket_refs"],
        })
    key = scope_key(parse_spec(base, round_override=start))
    coverage_rows = conn.execute(
        """SELECT check_ref, count(*) AS times
             FROM sampling_round_tickets
            WHERE scope_key=? AND round_no BETWEEN ? AND ?
            GROUP BY check_ref ORDER BY check_ref""",
        (key, start, start + count - 1),
    ).fetchall()
    counts = {row["check_ref"]: row["times"] for row in coverage_rows}
    values = list(counts.values())
    return {
        "status": "series_opened",
        "round_count": count,
        "start_round": start,
        "end_round": start + count - 1,
        "scope_key": key,
        "coverage": counts,
        "counts": counts,
        "min_selections": min(values) if values else 0,
        "max_selections": max(values) if values else 0,
        "within_spec": bool(values) and all(COUNT_LOWER <= v <= COUNT_UPPER for v in values),
        "rounds": [{k: v for k, v in s.items() if k != "ticket_refs"} for s in summaries],
    }


def run_series(conn, body, role="operator"):
    """Alias for :func:`open_series` with a result shape including rosters."""
    result = open_series(conn, body, role)
    return result


def coverage(conn, body, role="viewer"):
    """Aggregate selection counts over all persisted rounds for a scope."""
    spec = parse_criteria(body)
    key = scope_key(spec)
    lower = body.get("low", body.get("min_count", COUNT_LOWER))
    upper = body.get("high", body.get("max_count", COUNT_UPPER))
    if type(lower) is not int or type(upper) is not int or lower > upper:
        raise BusinessError("coverage bounds must be integers with low<=high",
                            400, code="invalid_field")
    row = conn.execute("SELECT min(round_no) AS first_round, max(round_no) AS last_round, count(*) AS rounds FROM sampling_rounds WHERE scope_key=?", (key,)).fetchone()
    if row is None or row["rounds"] == 0:
        raise BusinessError("No rounds for this search scope", 404, code="round_not_found")
    rows = conn.execute(
        """SELECT t.check_ref AS check_ref, count(*) AS times,
                  max(c.withdrawn) AS currently_void
             FROM sampling_round_tickets t
             LEFT JOIN checks_current c ON c.ref=t.check_ref
            WHERE t.scope_key=?
            GROUP BY t.check_ref ORDER BY t.check_ref""", (key,),
    ).fetchall()
    counts = {r["check_ref"]: r["times"] for r in rows}
    values = list(counts.values())
    return {
        "scope_key": key,
        "first_round": row["first_round"],
        "last_round": row["last_round"],
        "round_count": row["rounds"],
        "counts": counts,
        "coverage": counts,
        "min_selections": min(values) if values else 0,
        "max_selections": max(values) if values else 0,
        "lower_bound": lower,
        "upper_bound": upper,
        "within_bounds": all(lower <= v <= upper for v in values) if values else False,
        "currently_void": [r["check_ref"] for r in rows if r["currently_void"]],
    }


# ---------------------------------------------------------------------------
# Aliases for callers that prefer the entity/action vocabulary
# ---------------------------------------------------------------------------

create_round = open_round
draw_round = open_round
issue_round = open_round
open_sampling_round = open_round
create_sampling_round = open_round
draw_sampling_round = open_round
get_round = inspect_round
inspect_drawn_round = inspect_round
inspect_sampling_round = inspect_round
list_round = list_rounds
list_sampling_round = list_rounds
create_series = open_series
draw_series = open_series
run_200_rounds = open_series
balance_select = plan_selection
