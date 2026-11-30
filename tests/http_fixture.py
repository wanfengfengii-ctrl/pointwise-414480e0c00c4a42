from contextlib import closing
from dataclasses import dataclass
from http.client import HTTPConnection
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from urllib.parse import urlencode
import unittest

from rounds.http import RoundService, make_server


@dataclass(frozen=True)
class HttpReply:
    status: int
    body: dict


def request(port, method, path, fields) -> HttpReply:
    headers = {}
    body = None
    if method == 'POST':
        body = json.dumps(fields).encode('utf-8')
        headers['Content-Type'] = 'application/json'
    elif fields:
        path += '?' + urlencode(fields)
    with closing(HTTPConnection('127.0.0.1', port, timeout=5)) as connection:
        connection.request(method, path, body, headers)
        response = connection.getresponse()
        return HttpReply(response.status, json.loads(response.read()))


class LiveService:
    def __init__(self, directory):
        self.directory = Path(directory)
        self.held = set()
        self.server = None
        self.start()

    def start(self):
        self.service = RoundService(self.directory, self._report_enabled)
        self.server = make_server(self.service, 0)
        self.thread = Thread(target=self.server.serve_forever, kwargs={'poll_interval': 0.02})
        self.thread.start()

    def _report_enabled(self, round_id, seat):
        return (round_id, seat) not in self.held

    def close(self):
        if self.server is not None:
            self.server.shutdown()
            self.thread.join()
            self.server.server_close()
            self.server = None

    def __enter__(self):
        return self

    def __exit__(self, *exception):
        self.close()

    def restart(self):
        self.close()
        self.start()

    def request(self, method, path, **fields) -> HttpReply:
        return request(self.server.server_port, method, path, fields)

    def call(self, method, path, expected_status=200, **fields) -> dict:
        reply = self.request(method, path, **fields)
        if reply.status != expected_status:
            raise AssertionError(f'{method} {path}: expected HTTP {expected_status}, got {reply}')
        return reply.body

    def post(self, path, expected_status=200, **fields) -> dict:
        return self.call('POST', path, expected_status, **fields)

    def get(self, path, expected_status=200, **fields) -> dict:
        return self.call('GET', path, expected_status, **fields)

    def advance(self, round_id, beat):
        return self.service.advance(round_id, beat)

    def hold(self, round_id, seat):
        self.held.add((round_id, seat))

    def capture(self, round_id, seat, through=None):
        return self.service.capture_checkpoint(round_id, seat, through)

    def deliver(self, checkpoint):
        return self.service.deliver_checkpoint(checkpoint)

    def checkpoint(self, round_id, seat, through=None):
        return self.deliver(self.capture(round_id, seat, through))

    def open_round(self, round_id='R', limit=3, opening_beat=0):
        return self.post('/open_round', round_id=round_id, opening_beat=opening_beat, limit=limit)

    def press(self, round_id, seat, button_id, beat, kind, expected_status=200):
        return self.post('/press_button', expected_status, round_id=round_id, seat=seat,
                         button_id=button_id, beat=beat, kind=kind)

    def draft(self, submission_id='Z', round_id='R', manuscript_id='G', resume=False, expected_status=200):
        path = '/resume_draft' if resume else '/submit_draft'
        return self.post(path, expected_status, round_id=round_id, submission_id=submission_id,
                         manuscript_id=manuscript_id)

    def status(self, round_id, seat):
        return self.get('/seat_status', round_id=round_id, seat=seat)

    def judgment(self, submission_id):
        return self.get('/judgment_status', submission_id=submission_id)

    def overlap(self, round_id='R', limit=3, first_pause=2, first_resume=6, hold_sound=False):
        self.open_round(round_id, limit)
        if hold_sound:
            self.hold(round_id, 'sound')
        events = (
            (first_pause, 'lead', 'L1', 'pause'),
            (first_resume, 'lead', 'L2', 'resume'),
            (4, 'sound', 'S1', 'pause'),
            (8, 'sound', 'S2', 'resume'),
        )
        for beat, seat, button_id, kind in sorted(events):
            self.advance(round_id, beat)
            self.press(round_id, seat, button_id, beat, kind)


class RecitalTestCase(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory(prefix='recital-test-')
        self.addCleanup(directory.cleanup)
        self.live = LiveService(directory.name)
        self.addCleanup(self.live.close)

    def assert_receipt(self, result, status, beat, minimum, maximum):
        submission_id = result['submission_id']
        self.assertEqual(result, {
            'status': status,
            'submission_id': submission_id,
            'received_beat': beat,
            'receipt': {
                'receipt_id': f'receipt-{submission_id}',
                'submission_id': submission_id,
                'received_beat': beat,
                'status': status,
                'minimum_beats': minimum,
                'maximum_beats': maximum,
            },
        })
