import argparse
from http.server import ThreadingHTTPServer
import json
from pathlib import Path

from rounds.http import RoundService, make_handler


def main(argv=None):
    parser = argparse.ArgumentParser(description="Start the recital HTTP service")
    parser.add_argument("--data-dir", type=Path, required=True)
    parser.add_argument("--host", choices=("127.0.0.1",), default="127.0.0.1")
    parser.add_argument("--port", type=int, required=True)
    options = parser.parse_args(argv)
    base_handler = make_handler(RoundService(options.data_dir))

    class Handler(base_handler):
        def do_GET(self):
            if self.path == "/health":
                self._send_json(200, {"status": "ready"})
                return
            super().do_GET()

    with ThreadingHTTPServer((options.host, options.port), Handler) as server:
        print(json.dumps({"port": server.server_port}), flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            return 0
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
