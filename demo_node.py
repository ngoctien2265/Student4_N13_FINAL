"""Loopback-only HTTP test fixture; never a production storage node."""
import argparse
import json
import os
import threading
import time
from collections import deque
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--port', type=int, required=True)
    p.add_argument('--ready-delay', type=float, default=1)
    p.add_argument('--demo-control', action='store_true')
    a = p.parse_args()
    lock = threading.Lock()
    durations = deque(maxlen=100)
    errors = active = 0
    blocked_until = 0.0
    isolated = False
    started = time.monotonic()

    class Handler(BaseHTTPRequestHandler):
        def reply(self, status, body, content_type='text/plain'):
            try:
                self.send_response(status)
                self.send_header('Content-Type', content_type)
                self.send_header('Content-Length', str(len(body)))
                self.end_headers()
                self.wfile.write(body)
            except (BrokenPipeError, ConnectionResetError):
                pass

        def do_POST(self):
            nonlocal blocked_until, isolated
            if not a.demo_control:
                return self.reply(404, b'controls disabled')
            if self.path in ('/control/isolate','/control/resume'):
                with lock:
                    if self.path.endswith('resume') and (time.monotonic()<blocked_until or time.monotonic()-started<a.ready_delay):
                        return self.reply(409,b'not ready')
                    isolated=self.path.endswith('isolate')
                    result=json.dumps({'isolated':isolated}).encode()
                return self.reply(200,result,'application/json')
            if self.path == '/demo/crash':
                self.reply(200, b'crashing')
                os._exit(42)
            if self.path == '/demo/timeout':
                with lock:
                    blocked_until = time.monotonic() + 6
                return self.reply(200, b'metrics delayed for 6 seconds')
            self.reply(404, b'unknown control')

        def do_GET(self):
            nonlocal errors, active
            if self.path == '/demo/info':
                return self.reply(200 if a.demo_control else 404, b'student4-demo-v3')
            if self.path == '/metrics':
                with lock:
                    delay = max(0, blocked_until - time.monotonic())
                if delay:
                    time.sleep(delay)
                with lock:
                    data = dict(active_threads=active,
                                request_latency_ms=sum(durations)/len(durations) if durations else None,
                                error_count=errors, ready=time.monotonic()-started >= a.ready_delay, isolated=isolated)
                return self.reply(200, json.dumps(data).encode(), 'application/json')
            delays = {'/work': .12, '/slow': .35, '/busy': 1.0, '/very-slow': 1.2, '/error': .12}
            if self.path not in delays:
                return self.reply(404, b'unknown path')
            if time.monotonic()-started < a.ready_delay:
                return self.reply(503, b'not ready')
            start = time.monotonic()
            with lock:
                if isolated:
                    return self.reply(503,b'isolated')
                active += 1
            status = 500 if self.path == '/error' else 200
            try:
                time.sleep(delays[self.path])
            finally:
                with lock:
                    active -= 1
                    durations.append((time.monotonic()-start)*1000)
                    errors += int(status == 500)
            self.reply(status, b'demo')

        def log_message(self, *args):
            pass

    class Server(ThreadingHTTPServer):
        request_queue_size = 128

    Server(('127.0.0.1', a.port), Handler).serve_forever()


if __name__ == '__main__':
    main()
