"""舞台材料适用条件 · 幕证 · 剧院服装防火检查签增量索引。"""

from domain.contract import require_text, require_int
from domain import checks as checks_module
from domain import stages as stages_module
from runtime.errors import BusinessError


def derive(conn, classification, storage_limit, compartment, checks, stages):
    if classification not in {'front','rehearsal'} or len(compartment)<2:
        raise BusinessError('A class of stage access is mandatory', code='domain_rejection')
    allowed = classification == stages['proof_class'] and checks['pass_mark'] and storage_limit <= checks['validity_days']
    return {'subject':compartment,'accepted':int(allowed)}


def current(conn, reference):
    return conn.execute(
        "SELECT * FROM shelf_rules_current WHERE ref=?",
        (reference,),
    ).fetchone()


def read_live(conn, reference):
    row = current(conn, reference)
    if row is None or row["withdrawn"]:
        return None
    checks = checks_module.read_live(conn, row["checks_ref"])
    if checks is None or checks["revision"] != row["checks_revision"]:
        return None
    stages = stages_module.read_live(conn, row["stages_ref"])
    if stages is None or stages["revision"] != row["stages_revision"]:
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
    classification = require_text(body, 'classification')
    storage_limit = require_int(body, 'storage_limit', 1, 180)
    compartment = require_text(body, 'compartment')
    checks = checks_module.read_live(conn, require_text(body, 'checks', limit=80))
    if checks is None:
        raise BusinessError("Unavailable checks reference", code="stale_reference")
    stages = stages_module.read_live(conn, require_text(body, 'stages', limit=80))
    if stages is None:
        raise BusinessError("Unavailable stages reference", code="stale_reference")
    outcome = derive(conn, classification, storage_limit, compartment, checks, stages)
    record = {
        'classification': classification,
        'storage_limit': storage_limit,
        'compartment': compartment,
        'checks_ref': checks["ref"],
        'checks_revision': checks["revision"],
        'stages_ref': stages["ref"],
        'stages_revision': stages["revision"],
        **outcome,
    }
    save(conn, reference, observed + 1, 0, source, observed or None, record)
    return dict(current(conn, reference))


def save(conn, reference, revision, withdrawn, source, prior, record):
    conn.execute(
        "INSERT INTO shelf_rules_revisions (ref, revision, withdrawn, source, prior, classification, storage_limit, compartment, subject, accepted, checks_ref, checks_revision, stages_ref, stages_revision) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (reference, revision, withdrawn, source, prior, *(record[k] for k in (
            'classification',
            'storage_limit',
            'compartment',
            'subject',
            'accepted',
            'checks_ref',
            'checks_revision',
            'stages_ref',
            'stages_revision',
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
        "SELECT * FROM shelf_rules_revisions WHERE ref=? AND revision<? ORDER BY revision DESC LIMIT ?",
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
        "SELECT ref FROM shelf_rules_current WHERE ref>? AND withdrawn=0 ORDER BY ref",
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
