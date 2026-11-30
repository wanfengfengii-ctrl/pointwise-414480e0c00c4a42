from tests.http_fixture import RecitalTestCase


PATH = '/paired_evidence'
SEATS = ('lead', 'sound')


def seat_actions(seat, interval):
    prefix = 'L' if seat == 'lead' else 'S'
    changes = zip(interval, ('pause', 'resume'))
    return [{'button_id': f'{prefix}{index}', 'beat': beat, 'kind': kind}
            for index, (beat, kind) in enumerate(changes, 1) if beat < 8]


def candidate(candidate_id, lead, sound):
    return {'candidate_id': candidate_id,
            'lead': seat_actions('lead', lead), 'sound': seat_actions('sound', sound)}


class PairedEvidenceTests(RecitalTestCase):
    def setUp(self):
        super().setUp()
        self.candidates = [candidate('A', (2, 6), (4, 8)), candidate('B', (4, 8), (2, 6))]

    def prepare(self, round_id='R', beats=(8,)):
        self.live.open_round(round_id, limit=3)
        for seat in SEATS:
            self.live.hold(round_id, seat)
        events = {2: ('lead', 'L1', 'pause'), 4: ('sound', 'S1', 'pause'), 6: ('lead', 'L2', 'resume')}
        for beat in sorted(set(beats) | set(events)):
            self.live.advance(round_id, beat)
            if beat in events:
                seat, button_id, kind = events[beat]
                self.live.press(round_id, seat, button_id, beat, kind)
            if beat in beats:
                self.assertEqual(self.live.draft(f'{round_id}-{beat}', round_id)['status'], 'pending')
        self.assertEqual(self.live.post('/seal_round', round_id=round_id), {
            'round_id': round_id, 'status': 'pending',
            'pending_ids': [f'{round_id}-{beat}' for beat in beats],
        })

    def register(self, round_id='R', status=200, **overrides):
        payload = {'round_id': round_id, 'bundle_id': 'P', 'through': 8, 'candidates': self.candidates}
        payload.update(overrides)
        return self.live.post(PATH, status, **payload)

    def report(self, round_id, seat, actions, through=8, status=200):
        return self.live.post(PATH + '/report', status, round_id=round_id, seat=seat,
                              through=through, actions=actions)

    def view(self, round_id='R', status=200):
        return self.live.get(PATH, status, round_id=round_id)

    def test_register_query_and_replay(self):
        self.prepare()
        registered = self.register()
        self.assertEqual(registered, {'round_id': 'R', 'bundle_id': 'P', 'through': 8,
                                      'policy': 'single_seat', 'candidate_ids': ['A', 'B']})
        self.assertEqual(self.view(), {**registered, 'awaiting_seats': []})
        self.assertEqual(self.register(), registered)
        self.assertEqual(self.register(bundle_id='other', status=409)['error'], 'paired_evidence_conflict')
        changed = [self.candidates[0], candidate('B', (0, 4), (0, 4))]
        self.assertEqual(self.register(candidates=changed, status=409)['error'], 'paired_evidence_conflict')
        self.assertEqual(self.register(through=7, status=409)['error'], 'paired_evidence_conflict')
        self.live.restart()
        self.assertEqual(self.register(), registered)
        self.assertEqual(self.view(), {**registered, 'awaiting_seats': []})

    def test_unknown_round_and_bundle(self):
        self.assertEqual(self.view('missing', 404)['error'], 'unknown_round')
        self.assertEqual(self.register('missing', status=404)['error'], 'unknown_round')
        self.live.open_round('R', limit=3)
        self.assertEqual(self.view(status=404)['error'], 'unknown_bundle')
        self.assertEqual(self.report('R', 'lead', [], status=404)['error'], 'unknown_bundle')

    def test_registration_phase(self):
        self.live.open_round('R', limit=3)
        self.assertEqual(self.register(status=409)['error'], 'paired_evidence_conflict')
        self.live.post('/seal_round', round_id='R')
        self.assertEqual(self.register(status=409)['error'], 'paired_evidence_conflict')

    def test_invalid_registration_fields(self):
        self.prepare()
        bad_kind = candidate('B', (2, 6), (4, 8))
        bad_kind['sound'][0]['kind'] = 'run'
        bad_sound = {'candidate_id': 'B', 'lead': [], 'sound': 'oops'}
        for candidates in (
            [self.candidates[0]],
            [self.candidates[0], self.candidates[0]],
            [self.candidates[0], bad_sound],
            [self.candidates[0], bad_kind],
        ):
            with self.subTest(candidates=candidates):
                self.assertEqual(self.register(candidates=candidates, status=400)['error'], 'invalid_request')
        self.assertEqual(self.register(through='8', status=400)['error'], 'invalid_request')
        self.assertEqual(self.view(status=404)['error'], 'unknown_bundle')

    def test_invalid_report_fields(self):
        self.prepare()
        self.register()
        self.assertEqual(self.report('R', 'stage', [], status=404)['error'], 'unknown_seat')
        bad = [{'button_id': 'L1', 'beat': 2, 'kind': 'run'}]
        self.assertEqual(self.report('R', 'lead', bad, status=400)['error'], 'invalid_request')
        self.assertEqual(self.report('R', 'lead', [], through=99, status=400)['error'], 'invalid_request')
        self.assertEqual(self.view()['candidate_ids'], ['A', 'B'])

    def test_resume_and_seal_with_bundle(self):
        self.prepare()
        self.register()
        result = self.live.draft('R-8', 'R', resume=True)
        receipt = {'receipt_id': 'receipt-R-8', 'submission_id': 'R-8', 'received_beat': 8,
                   'status': 'on_time', 'minimum_beats': 2, 'maximum_beats': 2,
                   'paired_evidence': {'bundle_id': 'P', 'candidate_ids': ['A', 'B']}}
        self.assertEqual(result, {'submission_id': 'R-8', 'received_beat': 8,
                                  'status': 'on_time', 'receipt': receipt})
        self.assertEqual(self.live.judgment('R-8'), result)
        book = self.live.post('/seal_round', round_id='R')
        self.assertEqual([entry['receipt'] for entry in book['entries']], [receipt])
        self.live.restart()
        self.assertEqual(self.live.get('/read_book', book_id=book['book_id']), book)
        self.assertEqual(self.live.draft('R-8', 'R', resume=True), result)
        registered = {'round_id': 'R', 'bundle_id': 'P', 'through': 8,
                      'policy': 'single_seat', 'candidate_ids': ['A', 'B']}
        self.assertEqual(self.register(), registered)
        self.assertEqual(self.report('R', 'sound', self.candidates[0]['sound'], status=409)['error'],
                         'paired_evidence_conflict')
        self.assertEqual(self.view(), {**registered, 'awaiting_seats': []})

    def test_full_report_narrows_candidates(self):
        self.prepare()
        self.register()
        view = self.report('R', 'sound', self.candidates[0]['sound'])
        self.assertEqual(view['candidate_ids'], ['A'])
        self.assertEqual(view['awaiting_seats'], [])
        result = self.live.draft('R-8', 'R', resume=True)
        self.assertEqual(result['receipt']['paired_evidence']['candidate_ids'], ['A'])
        self.assertEqual((result['receipt']['minimum_beats'], result['receipt']['maximum_beats']), (2, 2))
        other_lead = candidate('B', (0, 4), (0, 4))['lead']
        self.assertEqual(self.report('R', 'lead', other_lead, status=409)['error'],
                         'paired_evidence_conflict')
        self.assertEqual(self.view()['candidate_ids'], ['A'])
        view = self.report('R', 'lead', self.candidates[0]['lead'])
        self.assertEqual(view['candidate_ids'], ['A'])
        self.assertEqual(self.live.draft('R-8', 'R', resume=True), result)

    def test_short_report_keeps_candidates(self):
        self.prepare()
        self.register()
        view = self.report('R', 'sound', [], through=3)
        self.assertEqual(view['candidate_ids'], ['A', 'B'])
        result = self.live.draft('R-8', 'R', resume=True)
        self.assertEqual(result['receipt']['paired_evidence']['candidate_ids'], ['A', 'B'])
        self.assertEqual((result['receipt']['minimum_beats'], result['receipt']['maximum_beats']), (2, 2))

    def test_candidate_must_match_confirmed_evidence(self):
        self.prepare()
        self.live.checkpoint('R', 'sound', through=2)
        conflicted = [self.candidates[0], candidate('B', (0, 4), (0, 4))]
        self.assertEqual(self.register(candidates=conflicted, status=409)['error'],
                         'paired_evidence_conflict')
        self.assertEqual(self.view(status=404)['error'], 'unknown_bundle')
        self.assertEqual(self.register()['candidate_ids'], ['A', 'B'])

    def test_range_crossing_limit_stays_pending(self):
        self.prepare(beats=(5, 8))
        self.register(candidates=[self.candidates[0], candidate('B', (0, 4), (0, 4))])
        early = self.live.draft('R-5', 'R', resume=True)
        self.assertEqual((early['receipt']['minimum_beats'], early['receipt']['maximum_beats']), (1, 2))
        self.assertEqual(early['receipt']['paired_evidence']['candidate_ids'], ['A', 'B'])
        self.assertEqual(self.live.draft('R-8', 'R', resume=True)['status'], 'pending')
        self.report('R', 'sound', self.candidates[0]['sound'])
        final = self.live.draft('R-8', 'R', resume=True)
        self.assertEqual((final['receipt']['minimum_beats'], final['receipt']['maximum_beats']), (2, 2))
        self.assertEqual(final['receipt']['paired_evidence']['candidate_ids'], ['A'])
        self.assertEqual(self.live.draft('R-5', 'R', resume=True), early)
        book = self.live.post('/seal_round', round_id='R')
        self.assertEqual([entry['submission_id'] for entry in book['entries']], ['R-5', 'R-8'])
        self.assertEqual([entry['receipt'] for entry in book['entries']],
                         [early['receipt'], final['receipt']])
