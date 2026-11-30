import argparse
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from tests.http_fixture import LiveService


def read_sample(name):
    return json.loads(Path(__file__).with_name(name).read_text(encoding='utf-8'))


def require_equal(label, actual, expected) -> None:
    if actual != expected:
        raise AssertionError(f'{label}: expected {expected!r}, got {actual!r}')


def replay(day, expected, directory) -> dict:
    round_id = day['round']['round_id']
    submission_id = day['draft']['submission_id']
    sound = day['delayed_seat']
    with LiveService(directory) as live:
        opened = live.post('/open_round', **day['round'])
        require_equal('opening beat', opened['current_beat'], day['round']['opening_beat'])
        live.hold(round_id, sound)
        for button in day['buttons']:
            live.advance(round_id, button['beat'])
            accepted = live.post('/press_button', round_id=round_id, **button)
            require_equal('local button receipt', accepted, {'round_id': round_id, **button})
        live.advance(round_id, day['received_beat'])
        pending = live.post('/submit_draft', **day['draft'])
        require_equal('initial judgment', pending, expected['pending'])
        require_equal('pending lookup', live.judgment(submission_id), pending)
        first_close = live.post('/seal_round', round_id=round_id)
        require_equal('first close', first_close, expected['first_close'])
        refusal = live.draft('NEW', round_id, expected_status=409)
        require_equal('stopped intake', refusal['error'], 'intake_stopped')
        live.advance(round_id, day['report_arrival_beat'])
        live.checkpoint(round_id, sound)
        final = live.post('/resume_draft', **day['draft'])
        require_equal('final judgment', final, expected['final'])
        book = live.post('/seal_round', round_id=round_id)
        require_equal('sealed book', book, expected['book'])
        live.restart()
        readback = live.get('/read_book', book_id=book['book_id'])
        require_equal('book after restart', readback, expected['book'])
        require_equal('receipt after restart', live.post('/resume_draft', **day['draft']), expected['final'])
        changed = {**day['draft'], 'manuscript_id': 'another manuscript'}
        require_equal('changed original request', live.post('/submit_draft', 409, **changed)['error'],
                      'submission_conflict')
        return {
            'case_id': 'v4',
            'input': day,
            'expected': {'initial': expected['pending'], 'final': expected['final']},
            'actual': {'initial': pending, 'final': final},
            'downstream_expected': {'first_close': expected['first_close'], 'book': expected['book']},
            'downstream_actual': {'first_close': first_close, 'book': readback},
            'code_paths': [
                'desks/evidence.py', 'desks/delivery.py', 'intake/resume.py', 'judging/coverage.py',
                'judging/timing.py', 'judging/decision.py', 'closing/seal.py', 'closing/readback.py',
            ],
            'oracle': '第 8 拍只有领读暂停 4 拍已证，用时可为 0 至 4，限额 3 时待核。补报后 [2,6) 与 [4,8) 的并集覆盖 6 拍，原窗口 8 减 6 得 2。场册逐项与手写样例比对。',
        }


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description='Replay the recital day or explicitly seed its round configuration')
    parser.add_argument('--seed', type=Path, help='seed the sample round configuration in this runtime directory')
    options = parser.parse_args(argv)
    day = read_sample('day.json')
    if options.seed is not None:
        with LiveService(options.seed) as live:
            reply = live.request('POST', '/open_round', **day['round'])
            if reply.status != 200:
                parser.exit(2, json.dumps(reply.body, ensure_ascii=False) + '\n')
            print(json.dumps(reply.body, ensure_ascii=False))
        return 0
    with TemporaryDirectory(prefix='recital-demo-') as directory:
        evidence = replay(day, read_sample('day-expected.json'), directory)
    print('POINTWISE_SCENARIO ' + json.dumps(evidence, ensure_ascii=False))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
