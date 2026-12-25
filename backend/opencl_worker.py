"""Run the GPU-side thinning service behind an HTTPS reverse proxy."""
from __future__ import annotations

import argparse
import hmac
import json
import logging
import threading
import zlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from .recognition import ThinningBackendError
from .thinning_opencl import get_runner
from .thinning_remote import MAX_PACKET_BYTES, MASK_HEIGHT, MASK_TYPE, MASK_WIDTH, decode_mask, mask_shape, worker_token

logger = logging.getLogger(__name__)


class WorkerServer(ThreadingHTTPServer):
    def __init__(self, address, runner, token):
        self.runner = runner
        self.authorization = f"Bearer {token}".encode()
        self.slots = threading.BoundedSemaphore(4)
        super().__init__(address, WorkerHandler)


class WorkerHandler(BaseHTTPRequestHandler):
    timeout = 20

    def log_message(self, format, *args):
        return

    def reply(self, status, payload, content_type="application/json", headers=None):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(payload)))
        self.send_header("Cache-Control", "no-store")
        for key, value in (headers or {}).items():
            self.send_header(key, value)
        self.end_headers()
        self.wfile.write(payload)

    def error(self, status, message):
        self.reply(status, json.dumps({"error": message}).encode())

    def authorized(self):
        authorized = hmac.compare_digest(self.headers.get("Authorization", "").encode(), self.server.authorization)
        if not authorized:
            self.error(401, "OpenCL worker token required.")
        return authorized

    def do_GET(self):
        if self.path != "/health":
            self.error(404, "Unknown worker endpoint.")
        elif self.authorized():
            self.reply(200, json.dumps({"ok": True, "device": self.server.runner.device}).encode())

    def do_POST(self):
        if self.path != "/thin":
            self.error(404, "Unknown worker endpoint.")
            return
        if not self.authorized():
            return
        if not self.server.slots.acquire(blocking=False):
            self.error(503, "The OpenCL worker is busy.")
            return
        try:
            self.thin()
        finally:
            self.server.slots.release()

    def thin(self):
        try:
            shape = mask_shape(self.headers)
            size = int(self.headers.get("Content-Length", ""))
            if not 0 < size <= MAX_PACKET_BYTES or self.headers.get_content_type() != MASK_TYPE:
                raise ValueError("Unexpected content type or size.")
            payload = self.rfile.read(size)
            if len(payload) != size:
                raise ValueError("Incomplete mask upload.")
            mask = decode_mask(payload, shape)
        except (OSError, ValueError, zlib.error):
            self.error(400, "A valid compressed binary mask is required.")
            return

        try:
            result, _ = self.server.runner.thin(mask)
        except ThinningBackendError:
            logger.exception("OpenCL worker execution failed")
            self.error(503, "The GPU could not process this mask.")
            return
        height, width = shape
        self.reply(200, zlib.compress(result.tobytes(), level=1), MASK_TYPE,
                   {MASK_HEIGHT: str(height), MASK_WIDTH: str(width)})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8010)
    parser.add_argument("--device", type=int, help="GPU index from backend.benchmark_thinning --list-devices.")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    try:
        token = worker_token()
        runner = get_runner(args.device)
    except ThinningBackendError as error:
        parser.exit(2, f"{error}\n")
    with WorkerServer((args.host, args.port), runner, token) as server:
        logger.info("OpenCL worker listening on %s:%d", *server.server_address)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            return


if __name__ == "__main__":
    main()
