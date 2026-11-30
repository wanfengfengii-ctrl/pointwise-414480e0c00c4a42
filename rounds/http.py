import argparse
from dataclasses import asdict
from decimal import Decimal
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from closing.readback import UnknownBook, read_book
from closing.repository import BookRepository, book_view
from closing.seal import seal_round
from desks.buttons import ButtonConflict, InvalidButtonTransition, press_button
from desks.delivery import EvidenceConflict, accept_checkpoint, accept_notice
from desks.evidence import build_checkpoint, seat_status
from desks.repository import (
    SEATS, DeliveredEvidenceRepository, LocalDeskRepository, UnknownSeat, require_seat,
)
from intake.repository import SubmissionRepository
from intake.requests import SubmissionConflict, SubmissionRequest, UnknownSubmission
from intake.resume import resume_draft
from intake.submit import submit_draft
from judging.receipts import judgment_status, judgment_view
from judging.repository import JudgmentRepository
from paired.evidence import (
    PairedEvidenceConflict, UnknownBundle, accept_seat_report, bundle_status, register_bundle,
)
from paired.repository import PairedBundleRepository
from rounds.clock import InvalidBeat, advance_beat
from rounds.config import InvalidRoundConfig
from rounds.lifecycle import IntakeStopped, RoundConfigConflict, open_round
from rounds.repository import RoundRepository, UnknownRound
from rounds.storage import initialize_database, open_database, write_transaction


_ROUTES = {
    ('POST', '/open_round'): ('open_round', ('round_id', 'opening_beat', 'limit')),
    ('POST', '/press_button'): ('press_button', ('round_id', 'seat', 'button_id', 'beat', 'kind')),
    ('GET', '/seat_status'): ('seat_status', ('round_id', 'seat')),
    ('POST', '/submit_draft'): ('submit_draft', ('round_id', 'submission_id', 'manuscript_id')),
    ('POST', '/resume_draft'): ('resume_draft', ('round_id', 'submission_id', 'manuscript_id')),
    ('GET', '/judgment_status'): ('judgment_status', ('submission_id',)),
    ('POST', '/seal_round'): ('seal_round', ('round_id',)),
    ('GET', '/read_book'): ('read_book', ('book_id',)),
    ('POST', '/paired_evidence'): ('register_paired_evidence', ('round_id', 'bundle_id', 'through', 'candidates')),
    ('GET', '/paired_evidence'): ('paired_evidence_status', ('round_id',)),
    ('POST', '/paired_evidence/report'): ('deliver_paired_report', ('round_id', 'seat', 'through', 'actions')),
}

_ERRORS = {
    InvalidRoundConfig: (400, 'invalid_round_config'),
    InvalidBeat: (400, 'invalid_beat'),
    UnknownRound: (404, 'unknown_round'),
    UnknownSeat: (404, 'unknown_seat'),
    UnknownSubmission: (404, 'unknown_submission'),
    UnknownBook: (404, 'unknown_book'),
    UnknownBundle: (404, 'unknown_bundle'),
    RoundConfigConflict: (409, 'round_config_conflict'),
    ButtonConflict: (409, 'button_conflict'),
    InvalidButtonTransition: (409, 'invalid_button_transition'),
    EvidenceConflict: (409, 'evidence_conflict'),
    SubmissionConflict: (409, 'submission_conflict'),
    IntakeStopped: (409, 'intake_stopped'),
    PairedEvidenceConflict: (409, 'paired_evidence_conflict'),
}

_MAX_BODY = 64 * 1024


def _round_view(record) -> dict:
    return {
        'round_id': record.config.round_id,
        'opening_beat': record.config.opening_beat,
        'limit': str(record.config.limit),
        'current_beat': record.current_beat,
        'accepting': record.accepting,
    }


class RoundService:
    """Connects the local clocks, desk stores, and center receiving services."""

    def __init__(self, directory, report_enabled=None):
        directory = Path(directory)
        directory.mkdir(parents=True, exist_ok=True)
        self.center_path = directory / 'center.sqlite3'
        self.desk_paths = {seat: directory / f'{seat}.sqlite3' for seat in SEATS}
        self.report_enabled = report_enabled
        initialize_database(self.center_path, (
            RoundRepository, DeliveredEvidenceRepository, SubmissionRepository,
            JudgmentRepository, BookRepository, PairedBundleRepository,
        ))
        for path in self.desk_paths.values():
            initialize_database(path, (LocalDeskRepository,))

    def open_round(self, round_id, opening_beat, limit) -> dict:
        with open_database(self.center_path) as center, write_transaction(center):
            return _round_view(open_round(center, round_id, opening_beat, limit))

    def advance(self, round_id, beat) -> dict:
        with open_database(self.center_path) as center, write_transaction(center):
            return _round_view(advance_beat(center, round_id, beat))

    def press_button(self, round_id, seat, button_id, beat, kind) -> dict:
        require_seat(seat)
        # Hold the common beat stable until the separate local commit is complete.
        with open_database(self.center_path) as center, write_transaction(center):
            record = RoundRepository.require(center, round_id)
            with open_database(self.desk_paths[seat]) as local:
                return asdict(press_button(local, record, seat, button_id, beat, kind))

    def seat_status(self, round_id, seat) -> dict:
        require_seat(seat)
        with open_database(self.center_path) as center, write_transaction(center):
            record = RoundRepository.require(center, round_id)
            with open_database(self.desk_paths[seat]) as local:
                return seat_status(local, center, record, seat)

    def _capture(self, record, seat, through=None):
        with open_database(self.desk_paths[seat]) as local:
            return build_checkpoint(local, record, seat, through)

    def capture_checkpoint(self, round_id, seat, through=None):
        require_seat(seat)
        with open_database(self.center_path) as center:
            record = RoundRepository.require(center, round_id)
            return self._capture(record, seat, through)

    def deliver_checkpoint(self, checkpoint):
        with open_database(self.center_path) as center, write_transaction(center):
            return accept_checkpoint(center, checkpoint)

    def deliver_notice(self, notice):
        with open_database(self.center_path) as center, write_transaction(center):
            return accept_notice(center, notice)

    def _refresh_evidence(self, center, record, through) -> None:
        if PairedBundleRepository.find(center, record.config.round_id) is not None:
            # A bundled round takes formal reports only through /paired_evidence/report;
            # a resume or submission request itself never delivers evidence.
            return
        for seat in SEATS:
            if self.report_enabled is None or self.report_enabled(record.config.round_id, seat):
                checkpoint = self._capture(record, seat, through)
                accept_checkpoint(center, checkpoint)

    def submit_draft(self, round_id, submission_id, manuscript_id) -> dict:
        request = SubmissionRequest(round_id, submission_id, manuscript_id)
        with open_database(self.center_path) as center:
            return judgment_view(submit_draft(center, request, self._refresh_evidence))

    def resume_draft(self, round_id, submission_id, manuscript_id) -> dict:
        request = SubmissionRequest(round_id, submission_id, manuscript_id)
        with open_database(self.center_path) as center:
            return judgment_view(resume_draft(center, request, self._refresh_evidence))

    def judgment_status(self, submission_id) -> dict:
        with open_database(self.center_path) as center:
            return judgment_view(judgment_status(center, submission_id))

    def seal_round(self, round_id) -> dict:
        with open_database(self.center_path) as center:
            return seal_round(center, round_id)

    def read_book(self, book_id) -> dict:
        with open_database(self.center_path) as center:
            return book_view(read_book(center, book_id))

    def register_paired_evidence(self, round_id, bundle_id, through, candidates) -> dict:
        with open_database(self.center_path) as center:
            return register_bundle(center, round_id, bundle_id, through, candidates)

    def paired_evidence_status(self, round_id) -> dict:
        with open_database(self.center_path) as center:
            return bundle_status(center, round_id)

    def deliver_paired_report(self, round_id, seat, through, actions) -> dict:
        with open_database(self.center_path) as center:
            return accept_seat_report(center, round_id, seat, through, actions)


def _unique_fields(pairs):
    fields = {}
    for key, value in pairs:
        if key in fields:
            raise ValueError(f'duplicate JSON field {key}')
        fields[key] = value
    return fields


def _reject_number(literal):
    raise ValueError(f'invalid JSON number {literal}')


class RoundServiceHandler(BaseHTTPRequestHandler):
    service: RoundService

    def do_GET(self) -> None:
        self._dispatch()

    def do_POST(self) -> None:
        self._dispatch()

    def log_message(self, format, *args) -> None:
        # Keep the controlled demonstration output limited to business responses.
        pass

    def _send_json(self, status: int, payload: dict) -> None:
        body = json.dumps(payload, ensure_ascii=True).encode('utf-8')
        self.send_response(status)
        self.send_header('Content-Type', 'application/json; charset=utf-8')
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _read_parameters(self, query: str) -> dict:
        if self.command == 'GET':
            fields = parse_qs(query, keep_blank_values=True, strict_parsing=True, max_num_fields=8)
            if any(len(values) != 1 for values in fields.values()):
                raise ValueError('query fields must be supplied once')
            return {key: values[0] for key, values in fields.items()}
        if query or self.headers.get_content_type() != 'application/json':
            raise ValueError('POST requires a JSON body and no query parameters')
        length = int(self.headers.get('Content-Length', '0'))
        if not 0 < length <= _MAX_BODY:
            raise ValueError('JSON body length is outside the allowed range')
        payload = json.loads(
            self.rfile.read(length).decode('utf-8'), parse_float=Decimal,
            parse_constant=_reject_number, object_pairs_hook=_unique_fields,
        )
        if not isinstance(payload, dict):
            raise ValueError('JSON body must be an object')
        return payload

    def _dispatch(self) -> None:
        try:
            url = urlsplit(self.path)
            route = _ROUTES.get((self.command, url.path))
            if route is None:
                self._send_json(404, {'error': 'unknown_route'})
                return
            method_name, fields = route
            parameters = self._read_parameters(url.query)
            if set(parameters) != set(fields):
                raise ValueError('request fields must be: ' + ', '.join(fields))
            result = getattr(self.service, method_name)(**parameters)
        except (ValueError, LookupError, RecursionError) as error:
            status, code = _ERRORS.get(type(error), (400, 'invalid_request'))
            self._send_json(status, {'error': code, 'message': str(error)})
            return
        self._send_json(200, result)


def make_handler(service: RoundService):
    class ConfiguredHandler(RoundServiceHandler):
        pass

    ConfiguredHandler.service = service
    return ConfiguredHandler


def make_server(service: RoundService, port: int) -> ThreadingHTTPServer:
    return ThreadingHTTPServer(('127.0.0.1', port), make_handler(service))


def serve(directory, port: int) -> None:
    with make_server(RoundService(directory), port) as server:
        print(json.dumps({'port': server.server_port}), flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            return


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description='Yuqiao recital service and controlled beat source')
    commands = parser.add_subparsers(dest='command', required=True)
    serving = commands.add_parser('serve')
    serving.add_argument('--data-dir', type=Path, required=True)
    serving.add_argument('--port', type=int, default=8765)
    advancing = commands.add_parser('advance')
    advancing.add_argument('--data-dir', type=Path, required=True)
    advancing.add_argument('round_id')
    advancing.add_argument('beat', type=int)
    arguments = parser.parse_args(argv)
    try:
        if arguments.command == 'serve':
            serve(arguments.data_dir, arguments.port)
        else:
            state = RoundService(arguments.data_dir).advance(arguments.round_id, arguments.beat)
            print(json.dumps(state, ensure_ascii=False))
    except (ValueError, LookupError) as error:
        parser.exit(2, f'{error}\n')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
