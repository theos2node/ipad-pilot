"""Private, viewer-leased USB video; bounded H.264 fragments in RAM only."""
import collections
import hmac
from http.cookies import SimpleCookie
import json
import math
import os
import socket
import re
import secrets
import struct
import subprocess
import threading
import time

COOKIE = '__Host-PilotView'
LEASE_SECONDS = 20
SESSION_SECONDS = 8 * 3600


class LiveVideo:
    def __init__(self, pilot, root):
        self.pilot, self.root = pilot, root
        self.lock = threading.RLock()
        self.sessions = {}
        self.process = None
        self.generation = None
        self.init = None
        self.segments = collections.deque(maxlen=8)
        self.sequence = 0
        self.last_packet = 0
        self.started_at = 0
        self.message = 'Idle. Open the private link to watch.'
        self.error = None
        self.attempts = 0
        self.retry_at = 0
        self.dimensions = None
        self.marker = None
        self.listener = None
        self.connection = None
        self.socket_path = None

    def link(self):
        base = self.pilot.config.get('public_url', '').rstrip('/')
        return base + '/watch#' + self.pilot.config['watch_secret'] if base else ''

    def open(self, key=None, session=None):
        with self.lock:
            if not self.pilot.enabled:
                raise PermissionError('Pilot is stopped.')
            now = time.monotonic()
            self.prune(now)
            if not session or session not in self.sessions:
                if not isinstance(key, str) or not hmac.compare_digest(key, self.pilot.config['watch_secret']):
                    raise PermissionError('Private viewing link required.')
                if len(self.sessions) >= 16:
                    raise ValueError('Viewer limit reached. Close an older viewer.')
                session = secrets.token_urlsafe(32)
                self.sessions[session] = {'created': now, 'lease': 0, 'active': False}
            return session

    def authorize(self, session, active=False):
        with self.lock:
            self.prune(time.monotonic())
            viewer = self.sessions.get(session)
            if not viewer or not self.pilot.enabled:
                raise PermissionError('Viewing session ended or Pilot is stopped.')
            if active and (not viewer['active'] or time.monotonic() - viewer['lease'] >= LEASE_SECONDS):
                raise PermissionError('Resume live viewing first.')
            return viewer

    def heartbeat(self, session, active):
        with self.lock:
            viewer = self.authorize(session)
            was_active = viewer['active'] and time.monotonic() - viewer['lease'] < LEASE_SECONDS
            viewer['active'], viewer['lease'] = bool(active), time.monotonic()
            if active and not was_active and self.process is None and self.error:
                # A fresh user resume permits another bounded startup attempt.
                self.attempts, self.retry_at, self.error = 0, 0, None
            if not self.viewers() and self.process:
                self.stop_locked()
        return self.status()

    def viewers(self):
        now = time.monotonic()
        return sum(v['active'] and now - v['lease'] < LEASE_SECONDS for v in self.sessions.values())

    def prune(self, now):
        for key in list(self.sessions):
            if now - self.sessions[key]['created'] > SESSION_SECONDS:
                del self.sessions[key]

    def status(self):
        with self.lock:
            running = self.process is not None and self.process.poll() is None
            ready = bool(running and self.init and self.segments and time.monotonic() - self.last_packet < 8)
            return {'mode': 'on-demand', 'transport': 'HLS', 'running': running, 'ready': ready,
                    'viewers': self.viewers(), 'message': self.message, 'error': self.error,
                    'dimensions': self.dimensions, 'target_fps': 15, 'target_bitrate': 1800000,
                    'buffer_bytes': len(self.init or b'') + sum(len(s[2]) for s in self.segments),
                    'media_url': '/watch/media/' + self.generation + '/index.m3u8' if ready else None,
                    'retrying': bool(self.error and self.attempts < 2),
                    'recording': False, 'idle_timeout_seconds': LEASE_SECONDS}

    def stop_locked(self):
        if self.marker:
            self.marker.unlink(missing_ok=True)
        if self.connection:
            try:
                self.connection.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
            self.connection.close()
        if self.listener:
            self.listener.close()
        if self.socket_path:
            self.socket_path.unlink(missing_ok=True)
        self.connection, self.listener, self.socket_path, self.marker = None, None, None, None
        self.pilot.kill('video')
        self.process, self.init, self.generation = None, None, None
        self.segments.clear()
        self.dimensions = None
        self.message = 'Idle. Capture stopped; no recording is stored.'

    def stop(self, revoke=False):
        with self.lock:
            if revoke:
                self.sessions.clear()
            self.stop_locked()
        return self.status()

    def start_locked(self):
        capture = self.pilot.config.get('stream_capture_id')
        expected = self.pilot.config.get('device_udid')
        if not capture or expected not in self.pilot.usb_udids:
            raise ValueError('The configured wired iPad video source is unavailable.')
        helper = self.root / 'Pilot Video.app'
        if not (helper / 'Contents/MacOS/PilotVideo').is_file():
            raise ValueError('Native video helper is not installed.')
        self.init = None
        self.segments.clear()
        self.sequence = 0
        self.generation = secrets.token_hex(8)
        self.last_packet = 0
        self.started_at = time.monotonic()
        self.message, self.error = 'Starting USB video…', None
        self.socket_path = self.pilot.directory / ('v-' + self.generation + '.sock')
        self.marker = self.pilot.directory / ('v-' + self.generation + '.live')
        self.marker.touch(mode=0o600)
        listener = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        listener.bind(str(self.socket_path))
        listener.listen(1)
        listener.settimeout(20)
        self.listener = listener
        with (self.pilot.directory / 'video.log').open('wb') as log:
            p = subprocess.Popen(['/usr/bin/open', '-W', '-n', '-g', '--stdout', '/dev/null', '--stderr', str(self.pilot.directory / 'video.log'), str(helper), '--args', capture,
                                  str(self.socket_path), str(self.marker), str(os.getpid())],
                                 stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=log,
                                 start_new_session=True)
        self.pilot.track_child('video', p)
        self.process = p
        threading.Thread(target=self.read_packets, args=(p, self.generation, listener), daemon=True).start()

    @staticmethod
    def read_exact(pipe, count):
        result = bytearray()
        while len(result) < count:
            chunk = pipe.read(count - len(result))
            if not chunk:
                raise EOFError()
            result.extend(chunk)
        return bytes(result)

    def read_packets(self, process, generation, listener):
        try:
            connection, _ = listener.accept()
            listener.close()
            with self.lock:
                if self.process is not process or self.generation != generation:
                    connection.close()
                    return
                self.connection = connection
            with connection, connection.makefile('rb') as pipe:
                while True:
                    size = struct.unpack('!I', self.read_exact(pipe, 4))[0]
                    if not 0 < size <= 4096:
                        raise ValueError('Invalid video metadata.')
                    metadata = json.loads(self.read_exact(pipe, size))
                    size = struct.unpack('!I', self.read_exact(pipe, 4))[0]
                    if size > 4 * 1024 * 1024:
                        raise ValueError('Video fragment exceeds its memory limit.')
                    data = self.read_exact(pipe, size)
                    with self.lock:
                        if self.process is not process or self.generation != generation:
                            return
                        if metadata.get('kind') == 'init':
                            self.init = data
                            self.dimensions = [metadata['width'], metadata['height']]
                        elif metadata.get('kind') == 'segment':
                            duration = metadata.get('duration', 1)
                            if not isinstance(duration, (int, float)) or not math.isfinite(duration) or not 0 < duration <= 10:
                                raise ValueError('Invalid fragment duration.')
                            self.segments.append((self.sequence, duration, data))
                            self.sequence += 1
                            if self.sequence >= 5:
                                self.attempts = 0
                            self.last_packet = time.monotonic()
                            self.message = 'Live. Video only; no recording is stored.'
        except EOFError:
            pass
        except (OSError, ValueError, KeyError):
            with self.lock:
                if self.process is process:
                    self.error = 'Invalid or interrupted native video stream.'

    def tick(self):
        with self.lock:
            now = time.monotonic()
            self.prune(now)
            if not self.pilot.enabled or not self.viewers():
                if self.process:
                    self.stop_locked()
                self.attempts, self.retry_at = 0, 0
                return
            if self.process:
                dead = self.process.poll() is not None
                stale = now - (self.last_packet or self.started_at) > 25
                if dead or stale or self.error:
                    log = self.pilot.directory / 'video.log'
                    reason = log.read_text(errors='replace')[-400:].strip() if log.exists() else ''
                    self.stop_locked()
                    self.error = reason or 'USB video stalled. Check permission and the iPad connection.'
                    self.message = self.error
                    self.attempts += 1
                    self.retry_at = now + 5
            if not self.process and self.attempts < 2 and now >= self.retry_at:
                try:
                    self.start_locked()
                except (ValueError, OSError) as e:
                    self.error, self.message = str(e), str(e)
                    self.attempts += 1
                    self.retry_at = now + 5

    def run(self):
        while not self.pilot.closing.wait(1):
            self.tick()

    def media(self, session, generation, filename):
        with self.lock:
            self.authorize(session, active=True)
            if generation != self.generation or not self.init or not self.segments:
                raise FileNotFoundError()
            if filename == 'index.m3u8':
                target = math.ceil(max(s[1] for s in self.segments))
                lines = ['#EXTM3U', '#EXT-X-VERSION:7', '#EXT-X-INDEPENDENT-SEGMENTS',
                         f'#EXT-X-TARGETDURATION:{target}', f'#EXT-X-MEDIA-SEQUENCE:{self.segments[0][0]}',
                         '#EXT-X-MAP:URI="init.mp4"']
                for number, duration, _ in self.segments:
                    lines.extend([f'#EXTINF:{duration:.6f},', f'seg-{number}.m4s'])
                return ('\n'.join(lines) + '\n').encode(), 'application/vnd.apple.mpegurl'
            if filename == 'init.mp4':
                return self.init, 'video/mp4'
            match = re.fullmatch(r'seg-(\d+)\.m4s', filename)
            if match:
                for number, _, data in self.segments:
                    if number == int(match[1]):
                        return data, 'video/mp4'
            raise FileNotFoundError()


def cookie_session(handler):
    try:
        cookies = SimpleCookie(handler.headers.get('Cookie', ''))
        return cookies[COOKIE].value if COOKIE in cookies else None
    except Exception:
        return None


def handle_get(handler):
    path = handler.path
    video = handler.pilot.video
    if path in ('/watch', '/watch/'):
        return handler.send(200, (video.root / 'web/watch.html').read_bytes(), 'text/html; charset=utf-8',
                            {'Content-Security-Policy': "default-src 'self'; script-src 'self'; style-src 'self'; media-src 'self' blob:; worker-src blob:; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'"})
    static = {'/watch/watch.js': ('watch.js', 'text/javascript'), '/watch/watch.css': ('watch.css', 'text/css'),
              '/watch/hls.js': ('hls.light.min.js', 'text/javascript')}
    if path in static:
        filename, kind = static[path]
        return handler.send(200, (video.root / 'web' / filename).read_bytes(), kind)
    try:
        session = cookie_session(handler)
        video.authorize(session)
        if path == '/watch/status':
            return handler.send(200, video.status())
        match = re.fullmatch(r'/watch/media/([a-f0-9]{16})/(index\.m3u8|init\.mp4|seg-\d+\.m4s)', path)
        if match:
            data, kind = video.media(session, *match.groups())
            return handler.send(200, data, kind)
    except PermissionError as e:
        return handler.send(403, {'error': str(e)})
    except FileNotFoundError:
        return handler.send(404, {'error': 'Live fragment expired. Resume viewing.'})
    return handler.send(404, {'error': 'Not found'})


def handle_post(handler, body):
    video = handler.pilot.video
    # Viewing cookies never authorize MCP/admin, and cross-origin pages cannot renew a lease.
    origin = handler.headers.get('Origin')
    allowed = {handler.pilot.config.get('public_url', '').rstrip('/'), f'http://127.0.0.1:{handler.pilot.port}'}
    if origin is not None and origin not in allowed:
        return handler.send(403, {'error': 'Viewer origin not allowed'})
    session = cookie_session(handler)
    try:
        if handler.path == '/watch/open':
            session = video.open(body.get('key'), session)
            return handler.send(
                200, video.status(), headers={'Set-Cookie': f'{COOKIE}={session}; Secure; HttpOnly; SameSite=Strict; Path=/; Max-Age={SESSION_SECONDS}'})
        if handler.path == '/watch/heartbeat':
            return handler.send(200, video.heartbeat(session, body.get('active') is True))
        if handler.path == '/watch/leave':
            video.heartbeat(session, False)
            return handler.send(200, {'ok': True})
        return handler.send(404, {'error': 'Not found'})
    except PermissionError as e:
        return handler.send(403, {'error': str(e)})
    except ValueError as e:
        return handler.send(400, {'error': str(e)})
