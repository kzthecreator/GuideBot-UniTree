import json
import secrets
import re
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from queue import Queue
from threading import Event, Lock, Thread


TEMPLATE = Path(__file__).with_name('dashboard.html')


class Dashboard:
    def __init__(self, microphones, modes, validate, port=0, **config):
        self.port = port
        self.config = {'title': 'M260C 声学实验', 'microphones': microphones, **config}
        self.modes = modes
        self.validate = validate
        self.token = secrets.token_urlsafe(24)
        self.current = [0, None, None]
        self.timeline = []
        self.status = '请选择实验并开始'
        self.jobs = Queue()
        self.stop = Event()
        self.lock = Lock()
        self.running = False
        self.replay = None
        self.files = {}

    def update(self, seconds, source, beam, secondary=(), scores=()):
        self.current = [seconds, source, beam, secondary, scores]
        if not self.timeline or self.timeline[-1][1:] != self.current[1:]:
            self.timeline.append(self.current)

    def page(self, **data):
        config = json.dumps({**self.config, **data}, ensure_ascii=False).replace('<', '\\u003c')
        return TEMPLATE.read_text(encoding='utf-8').replace('__DASHBOARD_CONFIG__', config)

    def start(self, settings):
        args = self.validate(settings)
        with self.lock:
            if self.running:
                raise ValueError('已有实验进行中。')
            self.running = True
            self.stop.clear()
            self.current = [0, None, None]
            self.timeline = []
            self.replay = None
            self.status = '正在准备实验'
            self.jobs.put(args)

    def finish(self, status):
        with self.lock:
            self.status = status
            self.running = False

    def save(self, directory, tracks, title, track_timelines=None, transcripts=None, timing=None):
        path = directory / 'replay.html'
        path.write_text(self.page(title=title, timeline=self.timeline, tracks=tracks,
                                  trackTimelines=track_timelines or {}, transcripts=transcripts or {}, timing=timing), encoding='utf-8')
        base = f'/results/{directory.name}'
        with self.lock:
            self.files[f'{base}/replay.html'] = (path, 'text/html; charset=utf-8')
            for filename, _ in tracks:
                self.files[f'{base}/{filename}'] = (directory / filename, 'audio/wav')
            self.replay = f'{base}/replay.html'
        return path

    def __enter__(self):
        dashboard = self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                if self.path == '/':
                    self.reply(dashboard.page(modes=dashboard.modes, token=dashboard.token), 'text/html')
                elif self.path == '/state':
                    with dashboard.lock:
                        state = dict(frame=dashboard.current, status=dashboard.status,
                                     running=dashboard.running, replay=dashboard.replay)
                    self.reply(json.dumps(state))
                elif self.path in dashboard.files:
                    path, mime = dashboard.files[self.path]
                    try:
                        with path.open('rb') as source:
                            size = path.stat().st_size
                            request = self.headers.get('Range') if mime == 'audio/wav' else None
                            match = re.fullmatch(r'bytes=(\d+)-(\d*)', request or '')
                            start, end = 0, size - 1
                            if match:
                                start = int(match[1])
                                end = min(end, int(match[2])) if match[2] else end
                                if start > end:
                                    self.send_error(416)
                                    return
                            remaining = end - start + 1
                            extra = {'Accept-Ranges': 'bytes'} if mime == 'audio/wav' else {}
                            if match:
                                extra['Content-Range'] = f'bytes {start}-{end}/{size}'
                            self.headers_for(mime, remaining, 206 if match else 200, extra)
                            source.seek(start)
                            while remaining:
                                chunk = source.read(min(remaining, 65536))
                                if not chunk:
                                    break
                                self.wfile.write(chunk)
                                remaining -= len(chunk)
                    except FileNotFoundError:
                        self.send_error(404)
                    except (BrokenPipeError, ConnectionResetError):
                        pass
                else:
                    self.send_error(404)

            def do_POST(self):
                if self.path not in ('/start', '/stop'):
                    self.send_error(404)
                    return
                if self.headers.get('X-M260C-Token') != dashboard.token:
                    self.send_error(403)
                    return
                try:
                    size = int(self.headers.get('Content-Length', 0))
                    if not 0 < size <= 8192:
                        raise ValueError('请求体大小无效。')
                    data = json.loads(self.rfile.read(size))
                    if self.path == '/start':
                        dashboard.start(data)
                    else:
                        with dashboard.lock:
                            if dashboard.running:
                                dashboard.stop.set()
                    self.reply('{}')
                except ValueError as error:
                    self.reply(json.dumps({'error': str(error)}), status=400)

            def reply(self, content, mime='application/json', status=200):
                body = content.encode('utf-8')
                self.headers_for(f'{mime}; charset=utf-8', len(body), status)
                self.wfile.write(body)

            def headers_for(self, mime, size, status=200, extra=None):
                self.send_response(status)
                self.send_header('Content-Type', mime)
                self.send_header('Cache-Control', 'no-store')
                self.send_header('Content-Length', str(size))
                for name, value in (extra or {}).items():
                    self.send_header(name, value)
                self.end_headers()

            def log_message(self, *args):
                pass

        self.server = ThreadingHTTPServer(('127.0.0.1', dashboard.port), Handler)
        self.thread = Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        print(f'实验控制台 http://127.0.0.1:{self.server.server_port}/', flush=True)
        return self

    def __exit__(self, *exc):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join()
