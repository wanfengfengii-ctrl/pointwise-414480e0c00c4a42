from contextlib import contextmanager
import json
from pathlib import Path
from queue import Empty, Queue
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Thread
import unittest

from tests.http_fixture import LiveService, request


@contextmanager
def running_process(directory):
    command = [sys.executable, '-B', '-m', 'rounds.http', 'serve', '--data-dir', str(directory), '--port', '0']
    process = subprocess.Popen(command, stdout=subprocess.PIPE, text=True)
    ready = Queue()
    reader = Thread(target=lambda: ready.put(process.stdout.readline()), daemon=True)
    reader.start()
    try:
        try:
            line = ready.get(timeout=10)
        except Empty as error:
            raise AssertionError('recital server did not report a listening port') from error
        if not line:
            raise AssertionError('recital server stopped before reporting a listening port')
        yield json.loads(line)['port']
    finally:
        if process.poll() is None:
            process.terminate()
        try:
            process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait(timeout=5)
        reader.join(timeout=5)
        process.stdout.close()


class RestartTests(unittest.TestCase):
    def call(self, port, method, route, **fields):
        reply = request(port, method, route, fields)
        self.assertEqual(reply.status, 200, reply)
        return reply.body

    def advance(self, directory, round_id, beat):
        command = [sys.executable, '-B', '-m', 'rounds.http', 'advance',
                   '--data-dir', str(directory), round_id, str(beat)]
        run = subprocess.run(command, check=True, capture_output=True, text=True, timeout=10)
        self.assertEqual(json.loads(run.stdout)['current_beat'], beat)

    def test_restart_init(self):
        with TemporaryDirectory(prefix='recital-restart-') as directory:
            round_fields = {'round_id': 'R', 'opening_beat': 1, 'limit': '3.25'}
            fields = {'round_id': 'R', 'submission_id': 'Z', 'manuscript_id': 'G'}
            button = {'round_id': 'R', 'seat': 'lead', 'button_id': 'L1', 'beat': 1, 'kind': 'pause'}
            with running_process(directory) as port:
                self.call(port, 'POST', '/open_round', **round_fields)
                action = self.call(port, 'POST', '/press_button', **button)
                self.advance(directory, 'R', 4)
                first = self.call(port, 'POST', '/submit_draft', **fields)
                self.assertEqual(first['status'], 'on_time')
                self.assertEqual(first['received_beat'], 4)
                self.assertEqual(first['receipt']['maximum_beats'], 0)
                book = self.call(port, 'POST', '/seal_round', round_id='R')
                self.assertEqual(book['entries'][0]['receipt'], first['receipt'])
            with running_process(directory) as port:
                self.advance(directory, 'R', 8)
                round_view = self.call(port, 'POST', '/open_round', **round_fields)
                self.assertEqual(round_view, {**round_fields, 'current_beat': 8, 'accepting': False})
                seat = self.call(port, 'GET', '/seat_status', round_id='R', seat='lead')
                self.assertEqual(seat['state'], 'paused')
                self.assertEqual(seat['actions'], [action])
                self.assertEqual(seat['delivered_through'], 4)
                self.assertEqual(self.call(port, 'POST', '/press_button', **button), action)
                self.assertEqual(self.call(port, 'POST', '/resume_draft', **fields), first)
                self.assertEqual(self.call(port, 'GET', '/judgment_status', submission_id='Z'), first)
                self.assertEqual(self.call(port, 'GET', '/read_book', book_id=book['book_id']), book)

    def test_repeat_sample_import(self):
        with TemporaryDirectory(prefix='recital-seed-') as directory:
            clean = Path(directory) / 'clean'
            changed = Path(directory) / 'changed'
            command = [sys.executable, '-B', '-m', 'examples.replay', '--seed']
            first = subprocess.run([*command, str(clean)], check=True, capture_output=True, text=True, timeout=10)
            opened = json.loads(first.stdout)
            self.assertEqual(opened['round_id'], 'R')
            self.assertEqual(opened['limit'], '3')
            self.assertEqual(opened['current_beat'], 0)
            with LiveService(clean) as live:
                live.advance('R', 2)
                live.press('R', 'lead', 'custom-action', 2, 'pause')
            replay = subprocess.run([*command, str(clean)], check=True, capture_output=True, text=True, timeout=10)
            self.assertEqual(json.loads(replay.stdout), {**opened, 'current_beat': 2})
            with LiveService(clean) as live:
                self.assertEqual(live.status('R', 'lead')['actions'][0]['button_id'], 'custom-action')
            with LiveService(changed) as live:
                original = live.open_round(limit=7, opening_beat=1)
            conflict = subprocess.run([*command, str(changed)], capture_output=True, text=True, timeout=10)
            self.assertEqual(conflict.returncode, 2)
            self.assertIn('round_config_conflict', conflict.stderr)
            with LiveService(changed) as live:
                self.assertEqual(live.open_round(limit=7, opening_beat=1), original)
