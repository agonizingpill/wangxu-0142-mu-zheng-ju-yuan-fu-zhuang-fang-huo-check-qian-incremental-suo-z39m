"""装台证据发布戳 · 幕证 · 剧院服装防火检查签增量索引。"""
from datetime import date
from domain.contract import require_text, require_int, require_bool
from domain import shelf_rules as shelf_rules_module
from runtime.errors import BusinessError


def derive(conn, review_date, marker, approved, shelf_rules):
    try:
        date.fromisoformat(review_date)
    except ValueError:
        raise BusinessError('Expected a real inspection day',code='domain_rejection') from None
    return {'proof_state':'ready' if approved and shelf_rules['accepted'] else 'draft','release_scope':shelf_rules['subject']}


def current(conn, reference):
    return conn.execute(
        "SELECT * FROM index_marks_current WHERE ref=?",
        (reference,),
    ).fetchone()


def read_live(conn, reference):
    row = current(conn, reference)
    if row is None or row["withdrawn"]:
        return None
    shelf_rules = shelf_rules_module.read_live(conn, row["shelf_rules_ref"])
    if shelf_rules is None or shelf_rules["revision"] != row["shelf_rules_revision"]:
        return None
    return dict(row)


def apply(conn, body, role):
    reference = require_text(body, "ref", limit=80)
    expect = require_int(body, "expected_revision", 0, 1000000000, default=0)
    source = require_text(body, "source", limit=80, default=role)
    old = current(conn, reference)
    observed = old["revision"] if old else 0
    if expect != observed:
        raise BusinessError("Revision changed since last inspection", code="stale_revision")
    if old and old["withdrawn"]:
        raise BusinessError("Withdrawn references are closed", code="withdrawn")
    review_date = require_text(body, 'review_date')
    marker = require_text(body, 'marker')
    approved = require_bool(body, 'approved')
    shelf_rules = shelf_rules_module.read_live(conn, require_text(body, 'shelf_rules', limit=80))
    if shelf_rules is None:
        raise BusinessError("Unavailable shelf_rules reference", code="stale_reference")
    outcome = derive(conn, review_date, marker, approved, shelf_rules)
    record = {
        'review_date': review_date,
        'marker': marker,
        'approved': approved,
        'shelf_rules_ref': shelf_rules["ref"],
        'shelf_rules_revision': shelf_rules["revision"],
        **outcome,
    }
    save(conn, reference, observed + 1, 0, source, observed or None, record)
    return dict(current(conn, reference))


def save(conn, reference, revision, withdrawn, source, prior, record):
    conn.execute(
        "INSERT INTO index_marks_revisions (ref, revision, withdrawn, source, prior, review_date, marker, approved, proof_state, release_scope, shelf_rules_ref, shelf_rules_revision) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (reference, revision, withdrawn, source, prior, *(record[k] for k in (
            'review_date',
            'marker',
            'approved',
            'proof_state',
            'release_scope',
            'shelf_rules_ref',
            'shelf_rules_revision',
        ))),
    )


def inspect(conn, body, role):
    reference = require_text(body, "ref", limit=80)
    row = current(conn, reference)
    if row is None:
        raise BusinessError("Reference does not exist", 404, code="not_found")
    active = read_live(conn, reference)
    if active is None and role == "viewer":
        return {"ref": reference, "revision": row["revision"], "status": "unavailable"}
    return {**dict(row), "status": "current" if active is not None else "unavailable"}


def history(conn, body, role):
    reference = require_text(body, "ref", limit=80)
    prior_to = require_int(body, "before_revision", 1, 1000000001, default=1000000001)
    maximum = require_int(body, "limit", 1, 100, default=25)
    rows = conn.execute(
        "SELECT * FROM index_marks_revisions WHERE ref=? AND revision<? ORDER BY revision DESC LIMIT ?",
        (reference, prior_to, maximum),
    ).fetchall()
    if not rows and current(conn, reference) is None:
        raise BusinessError("Reference does not exist", 404, code="not_found")
    return {"ref": reference, "revisions": [dict(row) for row in rows]}


def withdraw(conn, body, role):
    reference = require_text(body, "ref", limit=80)
    expect = require_int(body, "expected_revision", 1, 1000000000)
    reason = require_text(body, "reason", limit=80)
    old = current(conn, reference)
    if old is None:
        raise BusinessError("Reference does not exist", 404, code="not_found")
    if old["revision"] != expect:
        raise BusinessError("Revision changed since last inspection", code="stale_revision")
    if old["withdrawn"]:
        return {"ref": reference, "revision": expect, "status": "withdrawn"}
    save(conn, reference, expect + 1, 1, reason, expect, old)
    return {"ref": reference, "revision": expect + 1, "status": "withdrawn"}


def available(conn, body, role):
    cursor = require_text(body, "after", limit=80, default="", allow_empty=True)
    maximum = require_int(body, "limit", 1, 100, default=25)
    candidates = conn.execute(
        "SELECT ref FROM index_marks_current WHERE ref>? AND withdrawn=0 ORDER BY ref",
        (cursor,),
    )
    entries = []
    for candidate in candidates:
        row = read_live(conn, candidate["ref"])
        if row is not None:
            entries.append(row)
            if len(entries) >= maximum:
                break
    return {"entries": entries, "after": entries[-1]["ref"] if len(entries) == maximum else None}
