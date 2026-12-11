import importlib.util
import json
from pathlib import Path
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
from unittest.mock import patch

spec = importlib.util.spec_from_file_location('pilot', Path(__file__).parents[1] / 'backend.py')
pilot = importlib.util.module_from_spec(spec)
spec.loader.exec_module(pilot)


class GestureTests(unittest.TestCase):
    def setUp(self):
        self.o = {'image_size': [1280, 960], 'logical_size': [1024, 768]}

    def test_pixel_coordinates_are_scaled_and_all_fingers_release(self):
        tracks = [{'points': [{'x': 640, 'y': 480, 't_ms': 0}, {'x': 800, 'y': 600, 't_ms': 500}]},
                  {'points': [{'x': 100, 'y': 100, 't_ms': 0}, {'x': 100, 'y': 100, 't_ms': 500}]}]
        result = pilot.compile_gesture(tracks, self.o, 5000)
        self.assertEqual(result[0]['actions'][0]['x'], 512)
        self.assertEqual(result[0]['actions'][0]['y'], 384)
        self.assertEqual(result[1]['actions'][-1]['type'], 'pointerUp')
        self.assertEqual(result[0]['actions'][2]['duration'], 500)

    def test_rejects_bad_second_finger_before_submission(self):
        tracks = [{'points': [{'x': 1, 'y': 1, 't_ms': 0}, {'x': 2, 'y': 2, 't_ms': 500}]},
                  {'points': [{'x': 1, 'y': 1, 't_ms': 0}, {'x': 2000, 'y': 1, 't_ms': 500}]}]
        with self.assertRaises(pilot.PilotError):
            pilot.compile_gesture(tracks, self.o, 5000)

    def test_rejects_unbounded_duration(self):
        for duration in (6000, -1, float('nan'), True):
            with self.assertRaises(pilot.PilotError):
                pilot.compile_gesture([{'points': [{'x': 1, 'y': 1, 't_ms': 0}, {'x': 1, 'y': 1, 't_ms': duration}]}], self.o, 5000)
        with self.assertRaises(pilot.PilotError):
            pilot.compile_gesture([{'start_ms': 4900, 'points': [{'x': 1, 'y': 1, 't_ms': 0}, {'x': 1, 'y': 1, 't_ms': 300}]}], self.o, 5000)

    def test_fingers_can_release_at_independent_times(self):
        result = pilot.compile_gesture([
            {'points': [{'x': 10, 'y': 10, 't_ms': 0}, {'x': 10, 'y': 10, 't_ms': 1500}]},
            {'points': [{'x': 900, 'y': 300, 't_ms': 0}, {'x': 1000, 'y': 400, 't_ms': 200}]}], self.o, 5000)
        self.assertEqual(result[1]['actions'][0]['duration'], 0)
        self.assertEqual(sum(a.get('duration', 0) for a in result[1]['actions']), 200)
        self.assertEqual(sum(a.get('duration', 0) for a in result[0]['actions']), 1500)

    def test_observed_staggered_contact_bug_is_blocked_before_input(self):
        with self.assertRaises(pilot.PilotError):
            pilot.compile_gesture([
                {'points': [{'x': 10, 'y': 10, 't_ms': 0}, {'x': 10, 'y': 10, 't_ms': 1500}]},
                {'start_ms': 300, 'points': [{'x': 900, 'y': 300, 't_ms': 0}, {'x': 900, 'y': 300, 't_ms': 120}]}], self.o, 5000)

    def test_profile_path_traversal_rejected(self):
        p = json.loads((Path(__file__).parents[1] / 'profiles/general.json').read_text())
        p['id'] = '../escape'
        with self.assertRaises(pilot.PilotError):
            pilot.validate_profile(p)

    def test_native_staggered_fingers_keep_identity_and_release_independently(self):
        f = [{'points': [{'x': 200, 'y': 500, 't_ms': 0}, {'x': 400, 'y': 500, 't_ms': 1000}]},
             {'start_ms': 300, 'points': [{'x': 1000, 'y': 500, 't_ms': 0}, {'x': 1000, 'y': 500, 't_ms': 120}]}]
        frames = pilot.compile_native_frames(f, self.o, 5000, 'LANDSCAPE')
        at = {x['at_ms']: x['contacts'] for x in frames}
        self.assertEqual([c['id'] for c in at[0]], [0])
        self.assertEqual([c['id'] for c in at[300]], [0, 1])
        self.assertTrue(at[300][1]['touching'])
        self.assertFalse(at[420][1]['touching'])
        self.assertEqual([c['id'] for c in at[432]], [0])
        self.assertFalse(at[1000][0]['touching'])
        self.assertEqual(at[300][1]['x'], round((1-500/960)*65535))
        self.assertEqual(at[300][1]['y'], round(1000/1280*65535))

    def test_native_portrait_and_reverse_landscape_maps(self):
        f = [{'points': [{'x': 320, 'y': 240, 't_ms': 0}, {'x': 320, 'y': 240, 't_ms': 100}]}]
        a = pilot.compile_native_frames(f, self.o, 5000, 'PORTRAIT')[0]['contacts'][0]
        b = pilot.compile_native_frames(f, self.o, 5000, 'LANDSCAPE_RIGHT')[0]['contacts'][0]
        self.assertEqual((a['x'], a['y']), (16384, 16384))
        self.assertEqual((b['x'], b['y']), (16384, 49151))


class ProtocolTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.port = pilot.free_port()
        self.app = pilot.Pilot(self.temp.name, 'a' * 64, self.port)
        self.server = pilot.Server(('127.0.0.1', self.port), pilot.Handler)
        self.server.pilot = self.app
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.mcp = '/mcp/' + self.app.config['mcp_secret']

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.temp.cleanup()

    def request(self, path, value=None, headers=None):
        req = urllib.request.Request(f'http://127.0.0.1:{self.port}' + path,
                                     data=None if value is None else json.dumps(value).encode(),
                                     headers={'Content-Type': 'application/json', **(headers or {})})
        try:
            with urllib.request.urlopen(req) as response:
                return response.status, json.loads(response.read() or b'null')
        except urllib.error.HTTPError as e:
            with e:
                return e.code, json.loads(e.read() or b'null')

    def rpc(self, method, params=None):
        return self.request(self.mcp, {'jsonrpc': '2.0', 'id': 1, 'method': method, 'params': params or {}})

    def test_profiles_and_notes_work_without_device_and_survive_restart(self):
        self.app.call('ipad_select_profile', {'id': 'honkai'})
        self.assertEqual(self.app.config['profile'], 'honkai')
        original = self.app.get_profile()['notes']
        self.assertEqual(original['revision'], 0)
        self.app.call('ipad_update_notes', {'text': 'Verified test discovery', 'expected_revision': 0})
        with self.assertRaises(pilot.PilotError):
            self.app.call('ipad_update_notes', {'text': 'stale overwrite', 'expected_revision': 0})
        restarted = pilot.Pilot(self.temp.name, 'b' * 64, self.port)
        self.assertEqual(restarted.get_profile()['notes']['text'], 'Verified test discovery')
        self.assertEqual(restarted.get_profile()['notes']['revision'], 1)
        with self.assertRaises(pilot.PilotError):
            restarted.get_profile('../escape')

    def test_profile_knowledge_roundtrip_preserves_notes(self):
        p = self.app.get_profile('honkai')['profile']
        p['knowledge']['menus'] = 'Verified map'
        self.app.call('ipad_update_notes', {'id': 'honkai', 'text': 'Memory', 'expected_revision': 0})
        self.app.call('ipad_save_profile', {'profile': p})
        self.assertEqual(self.app.get_profile('honkai')['profile']['knowledge']['menus'], 'Verified map')
        self.assertEqual(self.app.get_profile('honkai')['notes']['text'], 'Memory')
        p['knowledge']['controls'] = ['invalid']
        with self.assertRaises(pilot.PilotError):
            self.app.call('ipad_save_profile', {'profile': p})

    def test_usb_presence_survives_xcode_license_failure(self):
        def command(args, **kwargs):
            if args[0] == 'idevice_id':
                return 'test-usb-device\n'
            raise pilot.PilotError('You have not agreed to the Xcode license agreements.')
        with patch.object(pilot, 'command', side_effect=command):
            with self.assertRaisesRegex(pilot.PilotError, 'USB detected'):
                self.app.discover()
        self.assertTrue(self.app.local_status()['usb_detected'])
        self.assertIsNone(self.app.local_status()['device'])
        with patch.object(pilot, 'command', return_value=''):
            self.app.discover()
        self.assertFalse(self.app.local_status()['usb_detected'])

    def test_unlock_already_unlocked_sends_no_input(self):
        self.app.phase, self.app.session = 'ready', 'fake'
        self.app.api = lambda method, path, *a, **k: False if path == '/wda/locked' else self.fail('Unexpected input')
        self.app.capture = lambda: {'content': []}
        result = self.app.call('ipad_unlock', {})
        self.assertTrue(json.loads(result['content'][0]['text'])['already_unlocked'])

    def test_unlock_missing_passcode_and_failed_attempt_block_input(self):
        self.app.phase, self.app.session = 'ready', 'fake'
        self.app.api = lambda method, path, *a, **k: True if path == '/wda/locked' else self.fail('Unexpected input')
        with self.assertRaises(pilot.PilotError): self.app.call('ipad_unlock', {})
        self.app.unlock_blocked = True
        with self.assertRaisesRegex(pilot.PilotError, 'earlier unlock attempt'):
            self.app.call('ipad_unlock', {'passcode': '0000'})

    def test_system_keypad_requires_empty_field_and_maps_rotated_geometry(self):
        root = pilot.ET.Element('XCUIElementTypeApplication', bundleId='com.apple.springboard')
        cover = pilot.ET.SubElement(root, 'XCUIElementTypeWindow', name='SBCoverSheetWindow', width='834', height='1194')
        field = pilot.ET.SubElement(cover, 'XCUIElementTypeSecureTextField', name='Passcode field', value='0 of 4 entered', visible='true')
        for i in range(10):
            pilot.ET.SubElement(cover, 'XCUIElementTypeKey', name=str(i), visible='true', enabled='true', x='468', y='544', width='101', height='106')
        o = {'image_size': [1280, 894], 'orientation': 'LANDSCAPE'}
        layout = pilot.unlock_keypad(pilot.ET.tostring(root), o, 4)
        self.assertAlmostEqual(layout['2'][0], 640, delta=1)
        self.assertAlmostEqual(layout['2'][1], 338, delta=1)
        field.set('value', '1 of 4 entered')
        with self.assertRaises(pilot.PilotError): pilot.unlock_keypad(pilot.ET.tostring(root), o, 4)
        field.set('value', '0 of 4 entered')
        cover.remove(list(cover)[-1])
        with self.assertRaises(pilot.PilotError): pilot.unlock_keypad(pilot.ET.tostring(root), o, 4)
        root.set('bundleId', 'malicious.game')
        with self.assertRaises(pilot.PilotError): pilot.unlock_keypad(pilot.ET.tostring(root), o, 4)

    def test_initialize_and_tools_discovery(self):
        code, result = self.rpc('initialize', {'protocolVersion': '2025-06-18'})
        self.assertEqual(code, 200)
        self.assertEqual(result['result']['protocolVersion'], '2025-06-18')
        _, result = self.rpc('tools/list')
        self.assertEqual(len(result['result']['tools']), 17)
        self.assertIn('ipad_gesture', [t['name'] for t in result['result']['tools']])

    def test_bad_capability_and_public_admin_are_denied(self):
        self.assertEqual(self.request('/mcp/wrong', {'jsonrpc': '2.0', 'id': 1, 'method': 'tools/list'})[0], 404)
        self.assertEqual(self.request('/local/status')[0], 404)
        self.assertEqual(self.request('/local/status', headers={'X-Pilot-Admin': 'a' * 64, 'Host': 'public.example'})[0], 404)
        code, result = self.request('/local/status', headers={'X-Pilot-Admin': 'a' * 64})
        self.assertEqual(code, 200)

    def test_origin_rebinding_and_bad_protocol_rejected(self):
        self.assertEqual(self.request(self.mcp, {'jsonrpc': '2.0', 'id': 1, 'method': 'ping'}, {'Origin': 'https://evil.test'})[0], 403)
        self.assertEqual(self.request(self.mcp, {'jsonrpc': '2.0', 'id': 1, 'method': 'ping'}, {'MCP-Protocol-Version': 'bad'})[0], 400)

    def test_notification_and_no_sse(self):
        self.assertEqual(self.request(self.mcp, {'jsonrpc': '2.0', 'method': 'notifications/initialized'})[0], 202)
        self.assertEqual(self.request(self.mcp)[0], 405)

    def test_remote_status_does_not_leak_connection_secrets(self):
        _, r = self.rpc('tools/call', {'name': 'ipad_status', 'arguments': {}})
        self.assertNotIn(self.app.config['mcp_secret'], json.dumps(r))
        self.assertNotIn('a' * 64, json.dumps(r))

    def test_rotation_and_expired_observation_block_inputs(self):
        self.app.phase, self.app.session = 'ready', 'fake'
        self.app.observation = {'observation_id': 'old', 'at': time.monotonic() - 121, 'epoch': 0}
        with self.assertRaises(pilot.PilotError):
            self.app.check_observation('old')
        self.app.observation = {'observation_id': 'fresh', 'at': time.monotonic(), 'epoch': 0,
                                'logical_size': [1024, 768], 'image_size': [1280, 960], 'bundle_id': 'game'}
        self.app.api = lambda method, path, *args, **kwargs: {'bundleId': 'game'} if path.endswith('activeAppInfo') else {'width': 768, 'height': 1024} if path.endswith('/size') else 'PORTRAIT'
        with self.assertRaises(pilot.PilotError):
            self.app.check_observation('fresh')

    def test_uncertain_action_consumes_observation_and_is_not_replayed(self):
        self.app.phase, self.app.session = 'ready', 'fake'
        o = {'image_size': [1280, 960], 'logical_size': [1024, 768]}
        self.app.check_observation = lambda _: o
        self.app.observation = {'observation_id': 'old'}
        submitted = []
        def fail(method, path, body, **kwargs):
            submitted.append(body)
            raise pilot.PilotError('uncertain')
        self.app.api = fail
        with self.assertRaises(pilot.PilotError):
            self.app.call('ipad_tap', {'observation_id': 'old', 'x': 10, 'y': 10})
        self.assertEqual(len(submitted), 1)
        self.assertIsNone(self.app.observation)

    def test_local_stop_blocks_remote_access_and_key_rotation_revokes_old_url(self):
        self.app.enabled = False
        _, r = self.rpc('tools/call', {'name': 'ipad_status'})
        self.assertTrue(r['result']['isError'])
        self.app.admin('rotate_key', {})
        self.assertEqual(self.rpc('ping')[0], 404)



class RecoveryTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.app = pilot.Pilot(self.temp.name, 'a' * 64)
        self.device = {'udid': 'test-device', 'paired': True, 'developer_mode': True}

    def tearDown(self):
        self.temp.cleanup()

    def test_startup_failures_retry_with_backoff_then_pause(self):
        app = self.app
        with patch.object(app, 'discover', return_value=[self.device]), patch.object(app, 'device_unlocked', return_value=True), patch.object(app, 'connect', side_effect=pilot.PilotError('startup failed')) as connect, patch.object(pilot.time, 'monotonic', return_value=100):
            for attempt, delay in enumerate((5, 15, 30, 60), 1):
                app.retry_at = 0
                app.monitor_once()
                self.assertEqual(app.retry_count, attempt)
                self.assertEqual(app.retry_at, 100 + delay)
                app.monitor_once()
                self.assertEqual(connect.call_count, attempt)
            app.retry_at = 0
            app.monitor_once()
            app.monitor_once()
            self.assertEqual(connect.call_count, 5)
            self.assertTrue(app.recovery_paused)

    def test_locked_device_waits_without_launching_xcode_or_counting_failures(self):
        with patch.object(self.app, 'discover', return_value=[self.device]), patch.object(self.app, 'device_unlocked', return_value=False), patch.object(self.app, 'connect') as connect:
            self.app.monitor_once()
            self.assertEqual(self.app.phase, 'needs_unlock')
            self.assertEqual(self.app.retry_count, 0)
            connect.assert_not_called()

    def test_stale_health_is_not_ready_and_failed_check_invalidates_observation(self):
        app = self.app
        app.phase, app.session, app.endpoint = 'ready', 'session', 'http://127.0.0.1:1'
        app.observation = {'observation_id': 'old'}
        app.verified()
        self.assertTrue(app.health_status()['control_verified'])
        app.verified_mono -= 61
        self.assertFalse(app.health_status()['control_verified'])
        with patch.object(app, 'api', side_effect=pilot.PilotError('connection lost')):
            app.check_health()
        self.assertIsNone(app.session)
        self.assertIsNone(app.observation)
        self.assertEqual(app.retry_count, 1)
        self.assertEqual(app.phase, 'error')

    def test_stop_survives_restart_and_resume_clears_recovery(self):
        app = self.app
        with patch.object(pilot.threading.Thread, 'start'):
            app.stop()
        restarted = pilot.Pilot(self.temp.name, 'b' * 64)
        self.assertFalse(restarted.enabled)
        with patch.object(restarted, 'discover', return_value=[self.device]), patch.object(restarted, 'connect') as connect:
            restarted.monitor_once()
            connect.assert_not_called()
        restarted.failed('failed')
        restarted.admin('resume', {})
        self.assertTrue(restarted.enabled)
        self.assertEqual(restarted.retry_count, 0)
        self.assertTrue(pilot.Pilot(self.temp.name, 'c' * 64).enabled)

    def test_automation_authorization_timeout_pauses_immediately(self):
        self.app.failed('Timed out while enabling automation mode.')
        self.assertTrue(self.app.recovery_paused)
        self.assertEqual(self.app.phase, 'needs_authorization')


class ManagedServiceTests(unittest.TestCase):
    def test_managed_process_rotates_token_and_retains_stop_on_restart(self):
        import subprocess
        with tempfile.TemporaryDirectory() as folder:
            data = Path(folder)
            token_file = data / 'admin.token'
            state = data / 'state'
            state.mkdir()
            (data / 'service.json').write_text(json.dumps({'state_dir': str(state)}))
            port = pilot.free_port()
            token = None
            for restart in range(2):
                old_token = token
                process = subprocess.Popen([pilot.sys.executable, str(Path(pilot.__file__)), '--data-dir', folder,
                                            '--admin-token-file', str(token_file), '--port', str(port),
                                            '--managed-service', '--no-hardware'], stdout=subprocess.PIPE, stderr=subprocess.PIPE)
                try:
                    deadline = time.monotonic() + 5
                    while time.monotonic() < deadline:
                        try:
                            token = token_file.read_text().strip()
                            request = urllib.request.Request(f'http://127.0.0.1:{port}/local/status', headers={'X-Pilot-Admin': token})
                            status = json.load(urllib.request.urlopen(request, timeout=.5))
                            break
                        except (OSError, urllib.error.URLError):
                            time.sleep(.05)
                    else:
                        self.fail('Managed service failed to start')
                    self.assertEqual(status['service_mode'], 'background')
                    if restart:
                        self.assertNotEqual(token, old_token)
                        self.assertFalse(status['enabled'])
                    else:
                        request = urllib.request.Request(f'http://127.0.0.1:{port}/local/stop', data=b'{}', headers={'X-Pilot-Admin': token, 'Content-Type': 'application/json'})
                        urllib.request.urlopen(request, timeout=1).close()
                finally:
                    process.terminate()
                    _, error = process.communicate(timeout=6)
                    self.assertEqual(process.returncode, 0, error.decode())
                snapshot = json.loads((state / 'status.json').read_text())
                self.assertEqual(snapshot['phase'], 'stopped')
                self.assertNotIn('mcp_secret', snapshot)


if __name__ == '__main__':
    unittest.main()
