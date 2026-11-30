from rounds.clock import InvalidBeat
from tests.http_fixture import RecitalTestCase


class RoundTests(RecitalTestCase):
    def test_independent_buttons(self):
        self.live.open_round()
        self.live.advance('R', 2)
        lead_pause = self.live.press('R', 'lead', 'L1', 2, 'pause')
        sound_pause = self.live.press('R', 'sound', 'S1', 2, 'pause')
        self.live.advance('R', 6)
        lead_resume = self.live.press('R', 'lead', 'L2', 6, 'resume')
        self.live.advance('R', 7)
        lead = self.live.status('R', 'lead')
        sound = self.live.status('R', 'sound')
        self.assertEqual((lead['state'], sound['state']), ('running', 'paused'))
        self.assertEqual(lead['actions'], [lead_pause, lead_resume])
        self.assertEqual(sound['actions'], [sound_pause])
        self.assertEqual(lead['confirmed']['pauses'], [
            {'start': 2, 'end': 6, 'pause_button_id': 'L1', 'resume_button_id': 'L2'},
        ])
        self.assertEqual(sound['confirmed']['pauses'], [
            {'start': 2, 'end': 7, 'pause_button_id': 'S1', 'resume_button_id': None},
        ])

    def test_reject_backdating(self):
        self.live.open_round()
        self.live.advance('R', 2)
        self.live.press('R', 'lead', 'L1', 2, 'pause')
        self.live.advance('R', 6)
        self.live.press('R', 'lead', 'L2', 6, 'resume')
        before = self.live.status('R', 'lead')
        rejected = self.live.press('R', 'lead', 'L3', 3, 'pause', 400)
        self.assertEqual(rejected['error'], 'invalid_beat')
        self.assertEqual(self.live.status('R', 'lead'), before)

    def test_open_config(self):
        config = self.live.open_round(limit='3.000000000000000000000000000001', opening_beat=5)
        self.assertEqual(config['limit'], '3.000000000000000000000000000001')
        self.live.advance('R', 9)
        replay = self.live.open_round(limit=config['limit'], opening_beat=5)
        self.assertEqual(replay, {**config, 'current_beat': 9})
        conflict = self.live.post('/open_round', 409, round_id='R', opening_beat=5, limit=3)
        self.assertEqual(conflict['error'], 'round_config_conflict')
        for opening, limit in ((True, 3), (-1, 3), (0, -1), (0, 'NaN'), (0, '1_000')):
            with self.subTest(opening=opening, limit=limit):
                invalid = self.live.post('/open_round', 400, round_id='X', opening_beat=opening, limit=limit)
                self.assertEqual(invalid['error'], 'invalid_round_config')
        self.assertEqual(self.live.open_round('X', 1)['opening_beat'], 0)

    def test_advance(self):
        self.live.open_round(opening_beat=5)
        ahead = 10 ** 24
        self.live.advance('R', 9)
        self.live.press('R', 'lead', 'first', 9, 'pause')
        self.live.advance('R', 10)
        self.live.press('R', 'lead', 'second', 10, 'resume')
        state = self.live.advance('R', ahead)
        self.assertEqual(self.live.advance('R', ahead), state)
        for invalid in (9, -1, True, 1.5):
            with self.subTest(invalid=invalid):
                with self.assertRaises(InvalidBeat):
                    self.live.advance('R', invalid)
        seat = self.live.status('R', 'lead')
        self.assertEqual(seat['confirmed']['through'], ahead)
        self.assertEqual([action['beat'] for action in seat['actions']], [9, 10])

    def test_button_replay(self):
        self.live.open_round()
        self.assertEqual(self.live.press('R', 'lead', 'early', 0, 'resume', 409)['error'],
                         'invalid_button_transition')
        accepted = self.live.press('R', 'lead', 'L1', 0, 'pause')
        self.assertEqual(self.live.status('R', 'lead')['confirmed']['pauses'], [])
        self.assertEqual(self.live.press('R', 'lead', 'L2', 0, 'resume', 409)['error'],
                         'invalid_button_transition')
        self.live.advance('R', 5)
        self.assertEqual(self.live.press('R', 'lead', 'L1', 0, 'pause'), accepted)
        self.assertEqual(self.live.press('R', 'lead', 'L1', 5, 'resume', 409)['error'], 'button_conflict')
        self.assertEqual(self.live.press('R', 'lead', 'L3', 5, 'pause', 409)['error'],
                         'invalid_button_transition')
        self.live.press('R', 'lead', 'L2', 5, 'resume')
        self.assertEqual([action['button_id'] for action in self.live.status('R', 'lead')['actions']],
                         ['L1', 'L2'])

    def test_unknown_seat(self):
        self.live.open_round()
        for round_id, seat, code in (('R', 'stage', 'unknown_seat'), ('X', 'lead', 'unknown_round')):
            with self.subTest(round_id=round_id, seat=seat):
                result = self.live.get('/seat_status', 404, round_id=round_id, seat=seat)
                self.assertEqual(result['error'], code)
