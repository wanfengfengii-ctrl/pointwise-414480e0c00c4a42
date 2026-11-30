from dataclasses import replace

from desks.delivery import EvidenceConflict
from desks.repository import DeskAction
from tests.http_fixture import RecitalTestCase


class JudgmentTests(RecitalTestCase):
    def test_overlap(self):
        self.live.overlap(limit=1)
        result = self.live.draft()
        self.assert_receipt(result, 'late', 8, 2, 2)
        self.assertEqual(self.live.judgment('Z'), result)

    def test_equal_totals(self):
        self.live.overlap('overlap', limit=1)
        self.live.overlap('adjacent', limit=1, first_pause=0, first_resume=4)
        overlapping = self.live.draft('overlap-Z', 'overlap')
        adjacent = self.live.draft('adjacent-Z', 'adjacent')
        self.assert_receipt(overlapping, 'late', 8, 2, 2)
        self.assert_receipt(adjacent, 'on_time', 8, 0, 0)

    def test_single_desk(self):
        self.live.open_round(limit=3, opening_beat=5)
        self.live.advance('R', 7)
        self.live.press('R', 'lead', 'L1', 7, 'pause')
        self.live.advance('R', 11)
        self.live.press('R', 'lead', 'L2', 11, 'resume')
        self.live.advance('R', 12)
        self.live.press('R', 'sound', 'S1', 12, 'pause')
        self.assert_receipt(self.live.draft(), 'on_time', 12, 3, 3)

    def test_zero_window(self):
        self.live.open_round(limit=0, opening_beat=5)
        self.live.hold('R', 'lead')
        self.live.hold('R', 'sound')
        self.live.press('R', 'sound', 'S1', 5, 'pause')
        self.assert_receipt(self.live.draft(), 'on_time', 5, 0, 0)

    def test_no_pause(self):
        self.live.open_round(limit='2.999999999999999999999999999999', opening_beat=5)
        self.live.advance('R', 8)
        self.assert_receipt(self.live.draft(), 'late', 8, 3, 3)

    def test_late_evidence(self):
        self.live.overlap(hold_sound=True)
        pending = self.live.draft()
        self.assertEqual(pending, {'submission_id': 'Z', 'received_beat': 8, 'status': 'pending'},
                         'v4_initial_must_be_pending_without_receipt')
        self.assertEqual(self.live.judgment('Z'), pending)
        self.live.advance('R', 12)
        self.live.checkpoint('R', 'sound')
        result = self.live.draft(resume=True)
        self.assertEqual(result['status'], 'on_time', 'v4_resume_uses_original_window')
        self.assert_receipt(result, 'on_time', 8, 2, 2)
        self.assertEqual(self.live.judgment('Z'), result)

    def test_local_accept(self):
        self.live.overlap(hold_sound=True)
        pending = self.live.draft()
        sound = self.live.status('R', 'sound')
        self.assertEqual([action['button_id'] for action in sound['actions']], ['S1', 'S2'])
        self.assertEqual(sound['state'], 'running')
        self.assertEqual(sound['confirmed']['through'], 8)
        self.assertIsNone(sound['delivered_through'])
        self.live.restart()
        self.assertEqual(self.live.status('R', 'sound'), sound)
        self.assertEqual(self.live.judgment('Z'), pending)
        self.assertIsNone(self.live.status('R', 'sound')['delivered_through'])

    def test_out_of_order(self):
        self.live.overlap(hold_sound=True)
        sound = self.live.status('R', 'sound')
        restore = DeskAction(**sound['actions'][-1])
        self.assertEqual(self.live.service.deliver_notice(restore), restore)
        self.assertEqual(self.live.service.deliver_notice(restore), restore)
        noticed = self.live.status('R', 'sound')
        self.assertEqual(noticed['latest_notice'], sound['actions'][-1])
        self.assertIsNone(noticed['delivered_through'])
        pending = self.live.draft()
        self.assertEqual(pending, {'submission_id': 'Z', 'received_beat': 8, 'status': 'pending'})
        short = self.live.checkpoint('R', 'sound', through=4)
        self.assertEqual(self.live.draft(resume=True), pending)
        complete = self.live.checkpoint('R', 'sound')
        self.assertEqual(self.live.deliver(short), complete)
        self.assertEqual(self.live.deliver(complete), complete)
        with self.assertRaises(EvidenceConflict):
            self.live.deliver(replace(complete, actions=()))
        self.assertEqual(self.live.status('R', 'sound')['delivered_through'], 8)
        self.assert_receipt(self.live.draft(resume=True), 'on_time', 8, 2, 2)

    def test_original_beat(self):
        self.live.overlap(hold_sound=True)
        self.assertEqual(self.live.draft()['status'], 'pending')
        self.live.advance('R', 12)
        self.live.checkpoint('R', 'lead')
        self.live.checkpoint('R', 'sound')
        self.assert_receipt(self.live.draft(resume=True), 'on_time', 8, 2, 2)
        fresh = self.live.draft('NEW', manuscript_id='later')
        self.assert_receipt(fresh, 'late', 12, 6, 6)

    def test_sufficient_partial_evidence(self):
        self.live.overlap(limit=4, hold_sound=True)
        first = self.live.draft()
        self.assert_receipt(first, 'on_time', 8, 0, 4)
        self.assertIsNone(self.live.status('R', 'sound')['delivered_through'])
        self.live.checkpoint('R', 'sound')
        self.assertEqual(self.live.draft(resume=True), first)
        self.assertEqual(self.live.judgment('Z'), first)

    def test_certain_late(self):
        self.live.open_round(limit=2)
        self.live.advance('R', 3)
        self.live.checkpoint('R', 'sound')
        self.live.hold('R', 'sound')
        self.live.advance('R', 8)
        self.assert_receipt(self.live.draft(), 'late', 8, 3, 8)
        self.assertEqual(self.live.status('R', 'sound')['delivered_through'], 3)

    def test_receipt_replay(self):
        self.live.overlap()
        first = self.live.draft()
        self.assert_receipt(first, 'on_time', 8, 2, 2)
        self.live.restart()
        self.live.advance('R', 12)
        self.assertEqual(self.live.judgment('Z'), first)
        self.assertEqual(self.live.draft(), first)
        self.assertEqual(self.live.draft(resume=True), first)
        self.live.open_round('Other')
        for change in ({'manuscript_id': 'another'}, {'round_id': 'Other'}):
            with self.subTest(change=change):
                self.assertEqual(self.live.draft(expected_status=409, **change)['error'], 'submission_conflict')
                self.assertEqual(self.live.draft(resume=True, expected_status=409, **change)['error'],
                                 'submission_conflict')
        self.assertEqual(self.live.judgment('Z'), first)

    def test_unknown_submission(self):
        error = self.live.get('/judgment_status', 404, submission_id='missing')
        self.assertEqual(error['error'], 'unknown_submission')
        self.assertEqual(self.live.draft('missing', resume=True, expected_status=404)['error'], 'unknown_submission')
        self.assertEqual(self.live.draft('missing', expected_status=404)['error'], 'unknown_round')
