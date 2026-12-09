"""Business and revision contract for 装台证据发布戳."""
from domain import index_marks
from runtime.errors import BusinessError
from tests.support import BusinessCase


class IndexMarksTests(BusinessCase):
    kind = 'index_marks'

    def test_seeded_record_applies_domain_rules(self):
        row = index_marks.inspect(self.conn, {"ref": self.payload["ref"]}, "viewer")
        self.assertEqual(row["status"], "current")
        self.assertEqual(row["revision"], 1)
        for field, expected in {'proof_state': 'ready', 'release_scope': '东柜'}.items():
            self.assertEqual(row[field], expected, field)

    def test_dirty_input_domain_branch(self):
        value = index_marks.apply(self.conn, {**self.payload, **{'approved': False}, "ref": "dirty"}, "operator")
        for field, expected in {'proof_state': 'draft'}.items():
            self.assertEqual(value[field], expected)

    def test_rejects_field_of_wrong_type(self):
        payload = {**self.payload, "ref": "wrong-type", 'review_date': None}
        with self.assertRaises(BusinessError) as failure:
            index_marks.apply(self.conn, payload, "operator")
        self.assertEqual(failure.exception.status, 400)
        self.assertIsNone(index_marks.current(self.conn, "wrong-type"))

    def test_stale_editor_does_not_replace_current_revision(self):
        with self.assertRaises(BusinessError) as failure:
            index_marks.apply(self.conn, self.payload, "operator")
        self.assertEqual(failure.exception.code, "stale_revision")
        self.assertEqual(index_marks.current(self.conn, self.payload["ref"])["revision"], 1)

    def test_revision_chain_retains_source_and_paginates(self):
        ref = self.payload["ref"]
        row = index_marks.apply(self.conn, {**self.payload, "expected_revision": 1, "source": "proof review"}, "operator")
        self.assertEqual((row["revision"], row["prior"], row["source"]), (2, 1, "proof review"))
        history = index_marks.history(self.conn, {"ref": ref, "before_revision": 2, "limit": 1}, "operator")
        self.assertEqual([previous["revision"] for previous in history["revisions"]], [1])
        entries = index_marks.available(self.conn, {"limit": 1}, "viewer")
        self.assertEqual(entries["after"], ref)
        self.assertFalse(index_marks.available(self.conn, {"after": ref}, "viewer")["entries"])

    def test_withdrawal_closes_reference_and_erases_public_fields(self):
        ref = self.payload["ref"]
        result = index_marks.withdraw(self.conn, {"ref": ref, "expected_revision": 1, "reason": "source withdrawn"}, "admin")
        self.assertEqual(result["revision"], 2)
        self.assertEqual(index_marks.inspect(self.conn, {"ref": ref}, "viewer")["status"], "unavailable")
        self.assertEqual(index_marks.available(self.conn, {}, "viewer")["entries"], [])
        with self.assertRaises(BusinessError) as failure:
            index_marks.apply(self.conn, {**self.payload, "expected_revision": 2}, "operator")
        self.assertEqual(failure.exception.code, "withdrawn")

    def test_stale_parent_hides_derived_record(self):
        from domain import shelf_rules
        reference = self.payload['shelf_rules']
        shelf_rules.withdraw(self.conn, {"ref": reference, "expected_revision": 1, "reason": "field correction"}, "admin")
        inspected = index_marks.inspect(self.conn, {"ref": self.payload["ref"]}, "viewer")
        self.assertEqual(inspected, {"ref": self.payload["ref"], "revision": 1, "status": "unavailable"})
        self.assertEqual(index_marks.available(self.conn, {}, "viewer")["entries"], [])

    def test_live_domain_outcome(self):
        from domain import wardrobe_search

        result = wardrobe_search.search(self.conn, {'terms': '棉麻 外套', 'stage': 'flybridge', 'on': '2026-12-10'}, "viewer")
        for field, expected in {'status': 'matched', 'generation': 1}.items():
            self.assertEqual(result[field], expected, field)

    def test_live_dirty_request(self):
        from domain import wardrobe_search

        result = wardrobe_search.search(self.conn, {'terms': '棉麻 外套', 'stage': 'flybridge', 'on': '2027-01-10'}, "viewer")
        for field, expected in {'status': 'no_proof', 'proofs': []}.items():
            self.assertEqual(result[field], expected, field)

    def test_source_change_for_live_command(self):
        from domain import wardrobe_search
        from domain.seed import MODULES, samples

        first_name = next(iter(MODULES))
        source = MODULES[first_name]
        reference = samples()[first_name]["ref"]
        source.withdraw(self.conn, {"ref": reference, "expected_revision": 1, "reason": "retracted"}, "admin")
        result = wardrobe_search.search(self.conn, {'terms': '棉麻 外套', 'stage': 'flybridge', 'on': '2026-12-10'}, "viewer")
        self.assertNotEqual(result, {'status': 'matched', 'generation': 1})
        self.assertNotEqual(result['status'], 'matched')

    def test_second_publication_keeps_first_postings_and_rollback_respects_withdrawals(self):
        from domain import checks, wardrobe_search
        first = self.conn.execute('SELECT count(*) FROM wardrobe_postings').fetchone()[0]
        release = wardrobe_search.publish(self.conn,{'mark':'ready-7','previous':1},'admin')
        self.assertEqual(release['generation'],2)
        self.assertEqual(self.conn.execute('SELECT count(*) FROM wardrobe_postings').fetchone()[0],first*2)
        checks.withdraw(self.conn,{'ref':'proof-blue','expected_revision':1,'reason':'检查票作废'},'admin')
        self.assertEqual(wardrobe_search.rollback(self.conn,{'expected':2,'generation':1},'admin')['generation'],1)
        result = wardrobe_search.search(self.conn,{'terms':'棉麻','stage':'flybridge','on':'2026-12-10'},'viewer')
        self.assertEqual(result['proofs'],[])

    def test_publish_with_old_watermark_is_rejected(self):
        from domain.wardrobe_search import publish
        with self.assertRaises(BusinessError) as error:
            publish(self.conn,{'mark':'ready-7','previous':0},'admin')
        self.assertEqual(error.exception.code, 'cursor_conflict')
        self.assertEqual(self.conn.execute('SELECT max(generation) FROM wardrobe_changes').fetchone()[0],1)
