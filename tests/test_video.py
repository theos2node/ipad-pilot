import collections
import importlib.util
import json
from pathlib import Path
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
from unittest.mock import patch, Mock

spec = importlib.util.spec_from_file_location('video_pilot', Path(__file__).parents[1] / 'backend.py')
pilot = importlib.util.module_from_spec(spec)
spec.loader.exec_module(pilot)


class ViewerTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.app = pilot.Pilot(self.temp.name, 'a' * 64, pilot.free_port())
        self.server = pilot.Server(('127.0.0.1', self.app.port), pilot.Handler)
        self.server.pilot = self.app
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.video = self.app.video

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.temp.cleanup()

    def request(self, path, body=None, cookie=None, headers=None):
        h = dict(headers or {})
        if cookie:
            h['Cookie'] = '__Host-PilotView=' + cookie
        if body is not None:
            h['Content-Type'] = 'application/json'
        request = urllib.request.Request(f'http://127.0.0.1:{self.app.port}' + path,
                    data=None if body is None else json.dumps(body).encode(), headers=h)
        try:
            response = urllib.request.urlopen(request, timeout=2)
        except urllib.error.HTTPError as response:
            with response:
                return response.code, response.read(), response.headers
        with response:
            return response.status, response.read(), response.headers

    def session(self):
        return self.video.open(self.app.config['watch_secret'])

    def test_page_is_inert_and_carries_no_control_or_viewing_credentials(self):
        code, body, headers = self.request('/watch')
        self.assertEqual(code, 200)
        self.assertNotIn(self.app.config['mcp_secret'].encode(), body)
        self.assertNotIn(self.app.config['watch_secret'].encode(), body)
        self.assertIn("frame-ancestors 'none'", headers['Content-Security-Policy'])
        self.assertFalse(self.video.status()['running'])
        self.assertEqual(self.video.status()['viewers'], 0)
        with patch.object(self.video, 'start_locked') as start:
            self.video.tick()
            start.assert_not_called()

    def test_separate_view_key_cookie_and_no_anonymous_video(self):
        for key in ('wrong', self.app.config['mcp_secret'], self.app.admin_token):
            self.assertEqual(self.request('/watch/open', {'key': key})[0], 403)
        code, _, headers = self.request('/watch/open', {'key': self.app.config['watch_secret']})
        self.assertEqual(code, 200)
        for flag in ('Secure', 'HttpOnly', 'SameSite=Strict', 'Path=/'):
            self.assertIn(flag, headers['Set-Cookie'])
        self.assertEqual(self.request('/watch/status')[0], 403)
        self.assertEqual(self.request('/watch/media/' + 'a'*16 + '/init.mp4')[0], 403)
        session = self.session()
        # A viewing session cannot authorize local administration or MCP.
        self.assertEqual(self.request('/local/status', cookie=session)[0], 404)
        self.assertEqual(self.request('/mcp/' + session, {}, cookie=session)[0], 404)

    def test_opening_link_does_not_capture_until_active_lease(self):
        session = self.session()
        self.assertEqual(self.video.status()['viewers'], 0)
        with patch.object(self.video, 'start_locked') as start:
            self.video.tick()
            start.assert_not_called()
            self.video.heartbeat(session, True)
            self.video.tick()
            start.assert_called_once()

    def test_media_requests_do_not_keep_an_abandoned_viewer_alive(self):
        session = self.session()
        with patch('live_video.time.monotonic', return_value=100):
            self.video.heartbeat(session, True)
            self.video.generation = 'a'*16
            self.video.init = b'init'
            self.video.segments.append((3, 1.0, b'fragment'))
            playlist, _ = self.video.media(session, 'a'*16, 'index.m3u8')
            self.assertIn(b'#EXT-X-MEDIA-SEQUENCE:3', playlist)
        with patch('live_video.time.monotonic', return_value=121):
            with self.assertRaises(PermissionError):
                self.video.media(session, 'a'*16, 'init.mp4')
            with patch.object(self.video, 'stop_locked') as stop:
                self.video.process = Mock(poll=lambda: None)
                self.video.tick()
                stop.assert_called_once()

    def test_one_viewer_pausing_does_not_stop_other_viewer(self):
        one, two = self.session(), self.session()
        self.video.heartbeat(one, True)
        self.video.heartbeat(two, True)
        self.video.process = Mock(poll=lambda: None)
        with patch.object(self.video, 'stop_locked') as stop:
            self.video.heartbeat(one, False)
            stop.assert_not_called()
            self.video.heartbeat(two, False)
            stop.assert_called_once()
        self.video.process = None

    def test_foreign_origin_cannot_open_or_renew_viewing(self):
        session = self.session()
        for origin in ('https://evil.example', 'https://chatgpt.com'):
            h = {'Origin': origin}
            self.assertEqual(self.request('/watch/heartbeat', {'active': True}, cookie=session, headers=h)[0], 403)
        self.assertEqual(self.video.status()['viewers'], 0)

    def test_view_link_rotation_revokes_viewers_without_changing_mcp(self):
        old = self.app.config['watch_secret']
        control = self.app.config['mcp_secret']
        session = self.session()
        self.app.admin('rotate_watch_key', {})
        self.assertEqual(self.app.config['mcp_secret'], control)
        self.assertNotEqual(self.app.config['watch_secret'], old)
        self.assertEqual(self.request('/watch/status', cookie=session)[0], 403)
        self.assertEqual(self.request('/watch/open', {'key': old})[0], 403)
        self.assertEqual(self.request('/watch/open', {'key': self.app.config['watch_secret']})[0], 200)

    def test_stopped_pilot_blocks_media_and_new_viewers(self):
        session = self.session()
        self.app.enabled = False
        self.assertEqual(self.request('/watch/open', {'key': self.app.config['watch_secret']})[0], 403)
        self.assertEqual(self.request('/watch/heartbeat', {'active': True}, cookie=session)[0], 403)

    def test_buffer_is_bounded_and_old_or_traversal_paths_are_not_served(self):
        session = self.session()
        self.video.heartbeat(session, True)
        self.video.generation = 'a'*16
        self.video.init = b'init'
        for i in range(20):
            self.video.segments.append((i, 1, b'x'*10))
        self.assertEqual(len(self.video.segments), 8)
        with self.assertRaises(FileNotFoundError):
            self.video.media(session, 'a'*16, 'seg-0.m4s')
        with self.assertRaises(FileNotFoundError):
            self.video.media(session, 'a'*16, '../../config.json')
        self.assertEqual(self.video.status()['buffer_bytes'], 84)

    def test_heartbeats_do_not_reset_failed_startup_retry_limit(self):
        session = self.session()
        self.video.heartbeat(session, True)
        with patch.object(self.video, 'start_locked', side_effect=ValueError('permission missing')) as start:
            for _ in range(5):
                self.video.retry_at = 0
                self.video.heartbeat(session, True)
                self.video.tick()
            self.assertEqual(start.call_count, 2)
        self.video.heartbeat(session, False)
        self.video.heartbeat(session, True)
        self.assertEqual(self.video.attempts, 0)


if __name__ == '__main__':
    unittest.main()
