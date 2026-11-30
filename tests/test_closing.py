from tests.http_fixture import RecitalTestCase


class ClosingTests(RecitalTestCase):
    def test_pending_then_seal(self):
        self.live.overlap(hold_sound=True)
        self.assertEqual(self.live.draft()['status'], 'pending')
        first_close = self.live.post('/seal_round', round_id='R')
        self.assertEqual(first_close, {'round_id': 'R', 'status': 'pending', 'pending_ids': ['Z']})
        self.assertEqual(self.live.get('/read_book', 404, book_id='book-R')['error'], 'unknown_book')
        self.assertEqual(self.live.draft('NEW', expected_status=409)['error'], 'intake_stopped')
        self.assertFalse(self.live.open_round()['accepting'])
        self.live.restart()
        self.assertFalse(self.live.open_round()['accepting'])
        self.live.advance('R', 12)
        self.live.checkpoint('R', 'sound')
        final = self.live.draft(resume=True)
        self.assert_receipt(final, 'on_time', 8, 2, 2)
        book = self.live.post('/seal_round', round_id='R')
        self.assertEqual(book, {
            'book_id': 'book-R', 'round_id': 'R', 'entries': [
                {'submission_id': 'Z', 'manuscript_id': 'G', 'received_beat': 8, 'receipt': final['receipt']},
            ],
        })
        self.live.restart()
        self.assertEqual(self.live.get('/read_book', book_id=book['book_id']), book)
        self.assertEqual(self.live.post('/seal_round', round_id='R'), book)
        self.assertEqual(self.live.draft(), final)

    def test_complete_pending_list(self):
        self.live.open_round()
        self.live.hold('R', 'sound')
        ready = self.live.draft('EARLY')
        self.assert_receipt(ready, 'on_time', 0, 0, 0)
        self.live.advance('R', 8)
        for submission_id in ('Z', 'A'):
            self.assertEqual(self.live.draft(submission_id)['status'], 'pending')
        closing = self.live.post('/seal_round', round_id='R')
        self.assertEqual(closing, {'round_id': 'R', 'status': 'pending', 'pending_ids': ['Z', 'A']})
        self.live.checkpoint('R', 'sound')
        self.assert_receipt(self.live.draft('A', resume=True), 'late', 8, 8, 8)
        self.assertEqual(self.live.post('/seal_round', round_id='R')['pending_ids'], ['Z'])
        self.assert_receipt(self.live.draft('Z', resume=True), 'late', 8, 8, 8)
        book = self.live.post('/seal_round', round_id='R')
        self.assertEqual([entry['submission_id'] for entry in book['entries']], ['EARLY', 'Z', 'A'])
        self.assertEqual(book['entries'][0]['receipt'], ready['receipt'])

    def test_same_beat_order(self):
        self.live.overlap(hold_sound=True)
        self.assertEqual(self.live.draft('Z')['status'], 'pending')
        self.live.checkpoint('R', 'sound')
        a = self.live.draft('A', manuscript_id='A-text')
        self.assert_receipt(a, 'on_time', 8, 2, 2)
        self.assertEqual(self.live.judgment('Z')['status'], 'pending')
        z = self.live.draft('Z', resume=True)
        self.assert_receipt(z, 'on_time', 8, 2, 2)
        self.assertEqual(self.live.draft('Z'), z)
        book = self.live.post('/seal_round', round_id='R')
        self.assertEqual([entry['received_beat'] for entry in book['entries']], [8, 8])
        self.assertEqual([entry['manuscript_id'] for entry in book['entries']], ['G', 'A-text'])
        self.assertEqual([entry['receipt'] for entry in book['entries']], [z['receipt'], a['receipt']])
        self.live.restart()
        self.assertEqual(self.live.get('/read_book', book_id=book['book_id']), book)

    def test_empty_round(self):
        self.live.open_round()
        book = self.live.post('/seal_round', round_id='R')
        self.assertEqual(book, {'book_id': 'book-R', 'round_id': 'R', 'entries': []})
        self.live.restart()
        self.assertEqual(self.live.get('/read_book', book_id='book-R'), book)
        self.assertEqual(self.live.post('/seal_round', round_id='R'), book)
        self.assertEqual(self.live.draft(expected_status=409)['error'], 'intake_stopped')

    def test_unknown_book(self):
        self.assertEqual(self.live.get('/read_book', 404, book_id='missing')['error'], 'unknown_book')
        self.assertEqual(self.live.post('/seal_round', 404, round_id='missing')['error'], 'unknown_round')
