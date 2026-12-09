"""防火检查票 · 幕证 · 剧院服装防火检查签增量索引。"""
from datetime import date
from domain.contract import require_text, require_int, require_bool
from domain import garments as garments_module
from runtime.errors import BusinessError


def derive(conn, inspection, terms, issued_on, valid_until, pass_mark, garments):
    try:
        count = (date.fromisoformat(valid_until)-date.fromisoformat(issued_on)).days
    except ValueError:
        count = 0
    if not 1 <= count <= 365 or len(terms.split()) < 2:
        raise BusinessError('Evidence card needs a validity interval and indexable terms', code='domain_rejection')
    return {'grade':'passed' if pass_mark else 'denied','validity_days':count}


def current(conn, reference):
    return conn.execute(
        "SELECT * FROM checks_current WHERE ref=?",
        (reference,),
    ).fetchone()


def read_live(conn, reference):
    row = current(conn, reference)
    if row is None or row["withdrawn"]:
        return None
    garments = garments_module.read_live(conn, row["garments_ref"])
    if garments is None or garments["revision"] != row["garments_revision"]:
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
    inspection = require_text(body, 'inspection')
    terms = require_text(body, 'terms')
    issued_on = require_text(body, 'issued_on')
    valid_until = require_text(body, 'valid_until')
    pass_mark = require_bool(body, 'pass_mark')
    garments = garments_module.read_live(conn, require_text(body, 'garments', limit=80))
    if garments is None:
        raise BusinessError("Unavailable garments reference", code="stale_reference")
    outcome = derive(conn, inspection, terms, issued_on, valid_until, pass_mark, garments)
    record = {
        'inspection': inspection,
        'terms': terms,
        'issued_on': issued_on,
        'valid_until': valid_until,
        'pass_mark': pass_mark,
        'garments_ref': garments["ref"],
        'garments_revision': garments["revision"],
        **outcome,
    }
    save(conn, reference, observed + 1, 0, source, observed or None, record)
    return dict(current(conn, reference))


def save(conn, reference, revision, withdrawn, source, prior, record):
    conn.execute(
        "INSERT INTO checks_revisions (ref, revision, withdrawn, source, prior, inspection, terms, issued_on, valid_until, pass_mark, grade, validity_days, garments_ref, garments_revision) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (reference, revision, withdrawn, source, prior, *(record[k] for k in (
            'inspection',
            'terms',
            'issued_on',
            'valid_until',
            'pass_mark',
            'grade',
            'validity_days',
            'garments_ref',
            'garments_revision',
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
        "SELECT * FROM checks_revisions WHERE ref=? AND revision<? ORDER BY revision DESC LIMIT ?",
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
        "SELECT ref FROM checks_current WHERE ref>? AND withdrawn=0 ORDER BY ref",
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
