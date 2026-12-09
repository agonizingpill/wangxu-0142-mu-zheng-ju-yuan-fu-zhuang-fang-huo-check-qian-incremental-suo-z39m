"""Install stable fixtures and replay the actual command handlers."""
import json
from pathlib import Path

from domain import stages, garments, checks, shelf_rules, index_marks
from domain import wardrobe_search
from runtime.errors import BusinessError

DATA = Path(__file__).resolve().parents[1] / "fixtures" / "desk.json"
MODULES = {
    'stages': stages,
    'garments': garments,
    'checks': checks,
    'shelf_rules': shelf_rules,
    'index_marks': index_marks,
}


def samples():
    return json.loads(DATA.read_text(encoding="utf-8"))


def seed(conn):
    source = samples()
    for key, module in MODULES.items():
        record = source[key]
        if module.current(conn, record["ref"]) is None:
            module.apply(conn, record, "operator")
    if conn.execute('SELECT 1 FROM wardrobe_changes LIMIT 1').fetchone() is None:
        wardrobe_search.publish(conn, {'mark':'ready-7','previous':0}, 'admin')
    return {"examples": len(source), "desk": 'ready-7'}


def demo(conn):
    source = samples()
    target = source['index_marks']["ref"]
    online = wardrobe_search.search(conn, {'terms': '棉麻 外套', 'stage': 'flybridge', 'on': '2026-12-10'}, 'viewer')
    clean = index_marks.inspect(conn, {"ref": target}, "viewer")
    changed = {**source['index_marks'], **{'approved': False}, "ref": "correction-example"}
    dirty = index_marks.apply(conn, changed, "operator")
    reference = source['stages']["ref"]
    stop = stages.withdraw(conn, {"ref": reference, "expected_revision": 1, "reason": "source change"}, "admin")
    now = index_marks.inspect(conn, {"ref": target}, "viewer")
    return {"online": online, "result": clean, "dirty": dirty, "source_revision": stop, "current_view": now}
