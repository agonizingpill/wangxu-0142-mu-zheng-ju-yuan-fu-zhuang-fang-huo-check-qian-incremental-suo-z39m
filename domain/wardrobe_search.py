"""Publish wardrobe inspection changes as an append-only inverted index."""
from dataclasses import dataclass
from datetime import date
import re
import sqlite3
import unicodedata

from domain import checks, garments, index_marks, shelf_rules, stages
from domain.contract import require_int, require_text
from runtime.errors import BusinessError

TOKEN = re.compile(r'[a-z0-9-]+|[\u3400-\u9fff]+')


@dataclass(frozen=True)
class Evidence:
    check: sqlite3.Row
    garment: sqlite3.Row
    zone: sqlite3.Row
    policy: sqlite3.Row


def tokens(text):
    return set(TOKEN.findall(unicodedata.normalize('NFKC',text).casefold()))


def prepare(conn, ref):
    mark = index_marks.read_live(conn, ref)
    if mark is None or mark['proof_state'] != 'ready':
        raise BusinessError('An approved mark is required for this release',code='no_ready_mark')
    policy = shelf_rules.read_live(conn,mark['shelf_rules_ref'])
    check = checks.read_live(conn,policy['checks_ref'])
    garment = garments.read_live(conn,check['garments_ref'])
    zone = stages.read_live(conn,garment['stages_ref'])
    if policy['stages_ref'] != zone['ref']:
        raise BusinessError('Policy and garment belong to conflicting stage areas',code='zone_mismatch')
    return Evidence(check,garment,zone,policy)


def assign_head(conn, generation):
    conn.execute('''INSERT INTO wardrobe_head VALUES(1,?)
                  ON CONFLICT(slot) DO UPDATE SET generation=excluded.generation''',(generation,))


def publish(conn, body, role):
    mark = require_text(body,'mark',limit=80)
    expected = require_int(body,'previous',0,1000000)
    current = conn.execute('SELECT max(generation) FROM wardrobe_changes').fetchone()[0] or 0
    if expected != current:
        raise BusinessError('Index event watermark moved',code='cursor_conflict')
    evidence = prepare(conn, mark)
    generation = current+1
    source = evidence.check
    conn.execute('INSERT INTO wardrobe_changes VALUES(?,?,?,?,?,?,?)',
                 (generation,evidence.garment['ref'],source['ref'],source['revision'],evidence.zone['ref'],
                  evidence.policy['ref'],mark))
    words = sorted(tokens(source['terms']) | {evidence.garment['entry_key']})
    conn.executemany('INSERT INTO wardrobe_postings VALUES(?,?)',[(term,generation) for term in words])
    assign_head(conn,generation)
    return {'status':'published','generation':generation,'new_postings':len(words),'check':source['ref']}


def rollback(conn, body, role):
    expected = require_int(body,'expected',1,1_000_000)
    target = require_int(body,'generation',1,1_000_000)
    head = conn.execute('SELECT generation FROM wardrobe_head WHERE slot=1').fetchone()
    if head is None or head['generation'] != expected:
        raise BusinessError('Published head changed',code='cursor_conflict')
    if target >= expected or conn.execute('SELECT 1 FROM wardrobe_changes WHERE generation=?',(target,)).fetchone() is None:
        raise BusinessError('Supply an existing earlier index generation',code='rollback_target')
    assign_head(conn,target)
    return {'status':'rolled_back','generation':target}


def live_check(conn, entry, today):
    check = checks.read_live(conn,entry['proof'])
    policy = shelf_rules.read_live(conn,entry['policy'])
    mark = index_marks.read_live(conn,entry['mark'])
    if not check or not policy or not mark or check['revision'] != entry['proof_revision']:
        return None
    try:
        valid = date.fromisoformat(check['issued_on']) <= today <= date.fromisoformat(check['valid_until'])
    except ValueError:
        valid = False
    return check if valid and check['pass_mark'] else None


def search(conn, body, role):
    words = tokens(require_text(body,'terms'))
    zone = require_text(body,'stage',limit=80)
    check_date = require_text(body,'on',limit=10)
    try:
        today = date.fromisoformat(check_date)
    except ValueError:
        return {'status':'needs_review','reason':'invalid_installation_day','proofs':[]}
    if not words or stages.read_live(conn,zone) is None:
        return {'status':'unavailable','reason':'no_stage_or_terms','proofs':[]}
    cursor = conn.execute('SELECT generation FROM wardrobe_head WHERE slot=1').fetchone()
    if cursor is None:
        return {'status':'unavailable','reason':'no_published_release','proofs':[]}
    generation = cursor['generation']
    slots = ','.join('?' for word in words)
    ranked = conn.execute(f'''SELECT e.*,count(p.term) AS hits FROM wardrobe_changes e
        JOIN wardrobe_postings p ON p.generation=e.generation
        WHERE e.stage=? AND e.generation <= ? AND p.term IN ({slots})
        AND NOT EXISTS(SELECT 1 FROM wardrobe_changes newer WHERE newer.garment=e.garment
            AND newer.generation>e.generation AND newer.generation<=?)
        GROUP BY e.generation ORDER BY hits DESC,e.proof''',(zone,generation,*sorted(words),generation))
    results=[]
    for row in ranked:
        proof = live_check(conn,row,today)
        if proof:
            results.append({'inspection':proof['inspection'],'check':proof['ref'],'garment':row['garment'],
                            'revision':proof['revision'],'matching_terms':row['hits']})
    return {'status':'matched' if results else 'no_proof','generation':generation,'proofs':results[:25]}


# ---------------------------------------------------------------------------
# Sampling / order-opening delegation
#
# The cabinet-balanced round roster lives in :mod:`domain.sampling`; these
# wrappers let callers that already use the wardrobe search module reach the
# same 开单 entry point.
# ---------------------------------------------------------------------------

def draw_installation_proofs(conn, body, role):
    from domain import sampling
    return sampling.open_round(conn, body, role)


def sample_installation_proofs(conn, body, role):
    from domain import sampling
    return sampling.open_round(conn, body, role)


def open_sampling_round(conn, body, role):
    from domain import sampling
    return sampling.open_round(conn, body, role)


def inspect_sampling_round(conn, body, role):
    from domain import sampling
    return sampling.inspect_round(conn, body, role)


def list_sampling_rounds(conn, body, role):
    from domain import sampling
    return sampling.list_rounds(conn, body, role)
