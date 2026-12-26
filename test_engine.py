"""Exercise the coordinator with a temporary database and no physical devices."""
import tempfile
import threading
import time
import unittest
from datetime import date, datetime, timedelta
from pathlib import Path
from unittest.mock import Mock, patch

import engine
import main
import version

RANDOM = [{'type': 'random', 'count': 15}]


def phone(n, **changes):
    return dict(dict(serial=f'SER{n}', state='device', ready=True, brand='Samsung', model=f'SM-{n}',
                     android='14', label=f'Galaxy {n}', error=''), **changes)


def passed(machine, package, steps, folder, stop, emit, close=True, auto_install=False):
    emit('Đã kết nối')
    return dict(status='pass', message='Đạt', version='1.2', seconds=1.5)


class CoordinatorTest(unittest.TestCase):
    PHONES = 3

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.phones = [phone(n) for n in range(1, self.PHONES + 1)]
        self.open_file = self.mock(engine.os, 'startfile', create=True)
        self.scan = self.mock(engine.devices, 'scan', side_effect=lambda: list(self.phones))
        self.driver = self.mock(engine.devices, 'run_device', side_effect=passed)
        self.store_page = self.mock(engine.devices, 'open_store')
        self.packages = self.mock(engine.devices, 'installed_packages', return_value=['vn.qa.demo'])
        self.app = engine.Coordinator(self.root, schedule=False)
        self.release = threading.Event()
        self.addCleanup(self.shutdown)
        self.wait_for_scan()
        self.bridge = engine.Bridge(self.app)

    def mock(self, obj, key, **kwargs):
        replacement = patch.object(obj, key, **kwargs)
        m = replacement.start()
        self.addCleanup(replacement.stop)
        return m

    def shutdown(self):
        self.app.exit.set()
        self.app.cancel.set()
        self.release.set()
        if self.app.worker:
            self.join()
        self.wait_for_scan()

    def wait_for_scan(self):
        deadline = time.monotonic() + 5
        while self.app.snapshot()['scanning']:
            if time.monotonic() >= deadline:
                self.fail('The scan did not finish.')
            time.sleep(.005)

    def rescan(self, *phones):
        self.wait_for_scan()
        self.phones[:] = phones
        self.app.refresh()
        self.wait_for_scan()

    def join(self):
        self.app.worker.join(10)
        self.assertFalse(self.app.worker.is_alive(), 'The run did not terminate.')
        self.assertIsNone(self.app.snapshot()['activity'])
        self.wait_for_scan()

    def save(self, **options):
        return self.app.command('save', dict({'package': 'vn.qa.demo', 'steps': RANDOM}, **options))['id']

    def tested(self):
        return [call.args[0]['slot'] for call in self.driver.call_args_list]

    def cards(self):
        return {d['serial']: d for d in self.app.snapshot()['devices']}


class PhonesTest(CoordinatorTest):
    def test_each_phone_gets_one_lasting_profile(self):
        first = self.app.snapshot()
        self.assertEqual([101, 102, 103], first['slots'])
        self.assertEqual(['01', '02', '03'], [d['no'] for d in first['devices']])
        self.assertEqual('Galaxy 2', first['profiles']['102']['name'])
        self.assertTrue(first['scanned'] and all(d['ready'] and d['online'] for d in first['devices']))
        # Phone 2 is pulled out, a new one takes its place, then phone 2 comes back.
        self.rescan(phone(1), phone(3), phone(4))
        self.assertEqual([101, 102, 103, 104], self.app.snapshot()['slots'])
        away = self.cards()['SER2']
        self.assertEqual((False, False, '', 102), (away['online'], away['ready'], away['error'], away['slot']))
        self.rescan(phone(4), phone(2))
        self.assertEqual({'SER2': 102, 'SER4': 104}, {k: d['slot'] for k, d in self.cards().items() if d['ready']})

    def test_phone_without_permission_is_shown_but_gets_no_profile(self):
        blocked = dict(state='unauthorized', ready=False, error='Chọn Cho phép.', label='', model='', brand='', android='')
        self.rescan(phone(1, **blocked), phone(8, **blocked))
        cards = self.cards()
        self.assertEqual((101, 'Galaxy 1', True, False, 'Chọn Cho phép.'),
                         tuple(cards['SER1'][k] for k in ('slot', 'name', 'online', 'ready', 'error')))
        self.assertEqual((None, 'Điện thoại mới', True, 'Chọn Cho phép.'),
                         tuple(cards['SER8'][k] for k in ('slot', 'name', 'online', 'error')))
        self.assertEqual([101, 102, 103], self.app.snapshot()['slots'])
        self.rescan(phone(8))
        self.assertEqual((104, 'Galaxy 8'), (self.cards()['SER8']['slot'], self.cards()['SER8']['name']))

    def test_failed_scan_explains_itself_and_leaves_nothing_ready(self):
        pid = self.save()
        self.scan.side_effect = RuntimeError('Không tìm thấy adb.')
        with self.assertLogs('mossqa', 'ERROR') as logs:
            for _ in range(3):
                self.app.refresh()
                self.wait_for_scan()
        self.assertEqual(1, len(logs.records), 'a repeated failure is logged once')
        now = self.app.snapshot()
        self.assertEqual('Không tìm thấy adb.', now['connection'])
        self.assertEqual({'unknown'}, {d['state'] for d in now['devices']})
        self.assertIn('Chưa có điện thoại nào sẵn sàng', self.bridge.invoke('run', {'pid': pid})['error'])
        self.scan.side_effect = lambda: list(self.phones)
        self.app.refresh()
        self.wait_for_scan()
        self.assertEqual('', self.app.snapshot()['connection'])
        self.app.command('run', {'pid': pid})
        self.join()
        self.assertEqual([101, 102, 103], sorted(self.tested()))

    def test_rename_hide_and_show_again(self):
        pid = self.save()
        before = self.app.snapshot()['revision']
        self.app.command('rename', {'slot': 102, 'name': '  Máy của Lan '})
        self.assertEqual('Máy của Lan', self.cards()['SER2']['name'])
        self.assertGreater(self.app.snapshot()['revision'], before)
        self.app.command('hide', {'slot': 101, 'hidden': True})
        now = self.app.snapshot()
        self.assertEqual([102, 103], now['slots'])
        self.assertTrue(now['profiles']['101']['hidden'])
        self.assertNotIn('SER1', self.cards())
        self.app.command('run', {'pid': pid})
        self.join()
        self.assertEqual([102, 103], sorted(self.tested()))
        self.assertEqual('Máy của Lan', next(c.args[0]['name'] for c in self.driver.call_args_list if c.args[0]['slot'] == 102))
        self.assertFalse(self.bridge.invoke('run', {'pid': pid, 'slots': [101]})['ok'], 'a hidden phone is never used')
        self.app.command('hide', {'slot': 101, 'hidden': False})
        self.assertEqual([101, 102, 103], self.app.snapshot()['slots'])
        for bad in ({'slot': 101, 'name': ' '}, {'slot': 999, 'name': 'X'}):
            self.assertFalse(self.bridge.invoke('rename', bad)['ok'])

    def test_chosen_phone_cannot_silently_disappear(self):
        one = self.save(name='Một máy', slots=[101])
        two = self.save(name='Hai máy', package='vn.qa.two', slots=[101, 102])
        shared = dict(slots=[101, 103], batch=3, steps=RANDOM, auto_install=False, close=True)
        self.app.command('save_shared', shared)
        reply = self.bridge.invoke('hide', {'slot': 101, 'hidden': True})
        self.assertEqual('Máy này là máy duy nhất được chọn cho Một máy. Đổi máy trong Cấu hình trước khi ẩn.', reply['error'])
        data = self.app.command('data', {'pid': one})
        self.assertEqual(([101], [101, 102], shared), (data['projects'][1]['slots'], data['projects'][0]['slots'], data['shared']))
        self.assertIn(101, data['slots'])
        self.app.command('save', {'id': one, 'package': 'vn.qa.demo', 'slots': [103]})
        self.app.command('hide', {'slot': 101, 'hidden': True})
        data = self.app.command('data', {'pid': one})
        self.assertEqual({one: [103], two: [102]}, {p['id']: p['slots'] for p in data['projects']})
        self.assertEqual([103], data['shared']['slots'])

    def test_profile_page_and_goal(self):
        pid = self.save()
        self.app.command('run', {'pid': pid, 'slots': [101, 103]})
        self.join()
        detail = self.app.command('profile', {'slot': 101})
        self.assertEqual(('SER1', True, True), (detail['profile']['serial'], detail['online'], detail['ready']))
        self.assertEqual((14, 1), (len(detail['days']), detail['days'][-1]['passed']))
        self.assertEqual([pid], [r['pid'] for r in detail['results']])
        self.rescan(phone(2))
        self.assertFalse(self.app.command('profile', {'slot': 101})['online'])
        today = date.today().isoformat()
        data = self.app.command('data', {'pid': pid})
        self.assertEqual((12, 2, 'partial'), (data['goal'], data['today'][str(pid)]['passed'], data['calendar'][today]['status']))
        self.app.command('goal', {'value': 2})
        data = self.app.command('data', {'pid': pid})
        self.assertEqual((2, 'pass', 'pass'), (data['goal'], data['today'][str(pid)]['status'], data['calendar'][today]['status']))
        for bad in (0, 51, '3', None):
            self.assertFalse(self.bridge.invoke('goal', {'value': bad})['ok'])

    def test_paste_many_apps(self):
        first = self.save()
        revision = self.app.revision
        links = '\n'.join('https://play.google.com/apps/testing/' + p for p in ('vn.qa.demo', 'vn.qa.b', 'vn.qa.c'))
        result = self.app.command('save_many', dict(package=links, name='', steps=RANDOM, batch=2, id=first))
        self.assertEqual((len(result['added']), result['known'], result['archived']), (2, ['vn.qa.demo'], []))
        self.assertGreater(self.app.revision, revision)
        self.assertEqual([p['package'] for p in self.app.store.projects()], ['vn.qa.c', 'vn.qa.b', 'vn.qa.demo'])
        again = self.bridge.invoke('save_many', dict(package=links, steps=RANDOM))
        self.assertIn('đã có trong Moss QA', again['error'])
        for bad in (dict(package='vn.qa.d\n???'), dict(package='vn.qa.d', steps=[dict(type='wait', seconds=99)]), {}):
            self.assertFalse(self.bridge.invoke('save_many', bad)['ok'], bad)
        self.assertEqual(len(self.app.store.projects()), 3)

    def test_play_page_and_app_list_need_a_ready_phone(self):
        pid = self.save()
        self.assertEqual(['vn.qa.demo'], self.app.command('packages', {'slot': 102}))
        self.packages.assert_called_once_with(dict(slot=102, serial='SER2', name='Galaxy 2'))
        self.assertIn('Galaxy 3', self.app.command('store', {'pid': pid, 'slot': 103}))
        self.store_page.assert_called_once_with(dict(slot=103, serial='SER3', name='Galaxy 3'), 'vn.qa.demo')
        self.rescan(phone(1, ready=False, state='offline', error='Rút cáp rồi cắm lại.'), phone(3))
        self.assertEqual('Rút cáp rồi cắm lại.', self.bridge.invoke('packages', {'slot': 101})['error'])
        self.assertEqual('Máy chưa cắm USB.', self.bridge.invoke('store', {'pid': pid, 'slot': 102})['error'])
        for bad in (3, 199, True, '101', None):
            self.assertFalse(self.bridge.invoke('packages', {'slot': bad})['ok'])
        self.assertEqual(1, self.packages.call_count)

        def busy(machine):
            self.assertEqual([103], self.app.snapshot()['busy'])
            self.assertFalse(self.bridge.invoke('run', {'pid': pid})['ok'])
            raise RuntimeError('Máy đang bận')

        self.packages.side_effect = busy
        self.assertIn('Máy đang bận', self.bridge.invoke('packages', {'slot': 103})['error'])
        self.assertFalse(self.app.snapshot()['busy'])
        self.assertIsNone(self.app.worker)


class RunTest(CoordinatorTest):
    PHONES = 6

    def test_batches_folders_and_history(self):
        plan = [{'type': 'random', 'count': 4}, {'type': 'assert', 'text': 'Chơi'}]
        pid = self.save(package='https://play.google.com/apps/testing/vn.qa.demo', close=False, batch=2, steps=plan)
        barrier = threading.Barrier(2, timeout=5)
        finished, overlaps, lock = [], [], threading.Lock()

        def worker(machine, package, steps, folder, stop, emit, close, auto_install=False):
            with lock:
                overlaps.append((machine['slot'], set(finished)))
            barrier.wait()
            self.assertTrue(folder.is_dir())
            self.assertEqual(folder, self.root.resolve() / 'runs' / '1' / f"may-{machine['slot'] - 100:02}")
            self.assertEqual(('vn.qa.demo', plan, False), (package, steps, close))
            with lock:
                finished.append(machine['slot'])
            return passed(machine, package, steps, folder, stop, emit)

        self.driver.side_effect = worker
        rid = self.app.command('run', {'pid': pid})
        self.join()
        slots = list(range(101, 107))
        self.assertEqual(slots, sorted(slot for slot, _ in overlaps))
        for slot, earlier in overlaps:
            self.assertEqual(set(range(101, 101 + 2 * ((slot - 101) // 2))), earlier, 'groups run one after another')
        run, = self.app.command('data', {'pid': pid})['history']
        self.assertEqual((rid, 'manual', 'pass'), (run['id'], run['source'], run['status']))
        self.assertEqual(slots, [r['slot'] for r in run['results']])
        self.assertTrue(all(r['version'] == '1.2' and r['seconds'] == 1.5 for r in run['results']))

    def test_run_options_apply_once_and_are_not_saved(self):
        pid = self.save(slots=[101, 103], batch=5, enabled=True)
        saved = self.app.store.project(pid)
        together = threading.Barrier(6, timeout=5)
        seen = {}

        def worker(machine, *args, **kwargs):
            seen[machine['slot']] = self.app.snapshot()['activity']['batch']
            together.wait()
            return dict(status='pass')

        self.driver.side_effect = worker
        self.app.command('run', {'pid': pid, 'slots': [], 'batch': 30})
        self.join()
        self.assertEqual({n: 6 for n in range(101, 107)}, seen, 'an empty choice means every ready phone')
        self.assertEqual(saved, self.app.store.project(pid))
        self.driver.side_effect = passed
        self.app.command('run', {'pid': pid})
        self.join()
        self.assertEqual([101, 103], sorted(self.tested()[6:]))

    def test_only_ready_phones_run_and_chosen_missing_ones_are_skipped(self):
        pid = self.save()
        self.rescan(phone(1), phone(2, ready=False, state='unauthorized', error='Chọn Cho phép.'))
        self.app.command('run', {'pid': pid})
        self.join()
        self.assertEqual([101], self.tested())
        self.app.command('run', {'pid': pid, 'slots': [103, 101, 102]})
        self.join()
        self.assertEqual([101, 101], self.tested())
        latest = self.app.store.history(pid)[0]
        self.assertEqual([(101, 'pass', 'Đạt'), (102, 'skip', 'Chọn Cho phép.'), (103, 'skip', 'Máy chưa cắm USB.')],
                         [(r['slot'], r['status'], r['message']) for r in latest['results']])
        self.rescan(phone(1))
        self.assertEqual('Máy đã chọn chưa sẵn sàng: Galaxy 3, Galaxy 4. Cắm máy đó hoặc chọn máy khác.',
                         self.bridge.invoke('run', {'pid': pid, 'slots': [103, 104]})['error'])
        self.rescan()
        self.assertIn('Chưa có điện thoại nào sẵn sàng', self.bridge.invoke('run', {'pid': pid, 'slots': []})['error'])
        self.assertEqual(2, len(self.app.store.history(pid)))

    def test_invalid_requests_do_not_create_a_run(self):
        pid = self.save()
        for bad in [0, 31, 1.0, '2', True, None, []]:
            with self.subTest(batch=bad):
                self.assertIn('1 đến 30', self.bridge.invoke('run', {'pid': pid, 'batch': bad})['error'])
        for bad in ([1], [100], [True], ['101'], [101, 101], [999], '101', None):
            with self.subTest(slots=bad):
                self.assertFalse(self.bridge.invoke('run', {'pid': pid, 'slots': bad})['ok'])
        self.assertFalse(self.bridge.invoke('launch', {'slot': 101})['ok'])
        self.assertFalse(self.bridge.invoke('save', {'id': pid, 'package': 'vn.qa.changed'})['ok'])
        self.assertFalse(self.bridge.invoke('evidence', {'file': str(self.root / 'outside.log')})['ok'])
        self.open_file.assert_not_called()
        self.app.command('archive', {'pid': pid, 'archived': True})
        self.assertFalse(self.bridge.invoke('run', {'pid': pid})['ok'])
        self.assertIsNone(self.app.worker)
        self.assertEqual([], self.app.store.history(pid))
        self.driver.assert_not_called()

    def test_cancel_then_run_again(self):
        pid = self.save(batch=1)
        inside = threading.Event()

        def hold(machine, package, steps, folder, stop, emit, close, auto_install=False):
            emit('Bấm 3/15')
            inside.set()
            self.release.wait(6)
            return {'status': 'cancel' if stop.is_set() else 'pass'}

        self.driver.side_effect = hold
        rid = self.app.start(pid)
        self.assertTrue(inside.wait(5))
        self.assertEqual('Bấm 3/15', self.app.snapshot()['activity']['steps']['101'])
        for action, data in [('run', {'pid': pid}), ('archive', {'pid': pid, 'archived': True}),
                             ('save', {'package': 'vn.qa.other'}),
                             ('save_many', {'package': 'vn.qa.other'}), ('store', {'pid': pid, 'slot': 101})]:
            self.assertFalse(self.bridge.invoke(action, data)['ok'])
        self.store_page.assert_not_called()
        self.app.command('stop', {'run': rid + 1})
        self.assertFalse(self.app.cancel.is_set())
        self.app.command('stop', {'run': rid})
        self.assertTrue(self.app.snapshot()['activity']['cancelling'])
        self.release.set()
        self.join()
        self.driver.assert_called_once()
        cancelled, = self.app.store.history(pid)
        self.assertEqual(['cancel'] * 6, [r['status'] for r in cancelled['results']])
        self.driver.side_effect = passed
        self.app.command('run', {'pid': pid, 'slots': [104]})
        self.join()
        new, old = self.app.store.history(pid)
        self.assertEqual(('pass', cancelled), (new['status'], old))

    def test_one_broken_phone_does_not_stop_the_others(self):
        pid = self.save(slots=[101, 102, 103, 104])

        def broken(machine, *args, **kwargs):
            if machine['slot'] == 101:
                raise RuntimeError('Không liên lạc được')
            return dict(status={102: 'unknown', 103: 'pass', 104: 'skip'}[machine['slot']])

        self.driver.side_effect = broken
        with self.assertLogs('mossqa', 'ERROR'):
            self.app.command('run', {'pid': pid})
            self.join()
        failed, = self.app.store.history(pid)
        self.assertEqual('fail', failed['status'])
        self.assertEqual(['fail', 'fail', 'pass', 'skip'], [r['status'] for r in failed['results']])
        self.assertIn('Không liên lạc được', failed['results'][0]['message'])

    def test_install_setting_follows_the_app(self):
        pid = self.save(auto_install=True)
        self.app.command('run', {'pid': pid, 'slots': [101]})
        self.join()
        self.assertTrue(self.driver.call_args.kwargs['auto_install'])
        self.app.command('save', dict(self.app.store.project(pid), auto_install=False))
        self.app.command('run', {'pid': pid, 'slots': [101]})
        self.join()
        self.assertFalse(self.driver.call_args.kwargs['auto_install'])

    def test_only_preview_screenshots_from_requested_project_and_run(self):
        pid = self.save()
        other = self.save(package='vn.qa.other')
        rid = self.app.store.start_run(pid, 'manual')
        folder = self.root / 'runs' / str(rid)
        folder.mkdir(parents=True)
        pic = folder / 'abc.png'
        pic.write_bytes(b'\x89PNG\r\n\x1a\nexample')
        external = self.root / 'elsewhere.png'
        external.write_bytes(pic.read_bytes())
        attrs = {'pid': pid, 'run': rid, 'slot': 101}
        self.app.store.add_result(rid, 101, dict(status='pass', screenshot=str(pic)))
        self.app.store.add_result(rid, 102, dict(status='pass', screenshot=str(external)))
        self.app.store.end_run(rid, 'pass')
        self.assertTrue(self.app.command('preview', attrs).startswith('data:image/png;base64,iVBOR'))
        for mismatch in [{'slot': 102}, {'pid': other}, {'run': rid + 1}]:
            self.assertFalse(self.bridge.invoke('preview', {**attrs, **mismatch})['ok'])
        pic.write_text('instead of a PNG', encoding='utf-8')
        self.assertFalse(self.bridge.invoke('preview', attrs)['ok'])

    def test_report_uses_phone_names_and_goal(self):
        pid = self.save()
        self.app.command('rename', {'slot': 101, 'name': 'Máy của Lan'})
        self.app.command('goal', {'value': 7})
        self.app.command('run', {'pid': pid, 'slots': [101]})
        self.join()
        folder = Path(self.app.command('export', {'pid': pid}))
        self.open_file.assert_called_once_with(str(folder / 'index.html'))
        page = (folder / 'index.html').read_text(encoding='utf-8')
        self.assertIn('Máy của Lan', page)
        self.assertIn('1/7', page)


class ScheduleTest(CoordinatorTest):
    NOON = datetime(2026, 12, 27, 12, 0)

    def sleep(self, seconds):
        """Let time pass without any scan, like a sleeping PC."""
        self.app.grown -= seconds
        self.app.checked -= seconds
        self.app.seen = {n: t - seconds for n, t in self.app.seen.items()}

    def idle(self, seconds):
        """Let time pass with a scan every ten seconds."""
        for _ in range(seconds // 10):
            self.sleep(10)
            self.rescan(*self.phones)

    def tick(self, now=NOON):
        """Which apps are still waiting, and the phones of the run if one started."""
        before = len(self.driver.call_args_list)
        with patch('db._stamp', return_value=now.strftime('%Y-%m-%d %H:%M:%S')):
            self.app.tick(now)
            if self.app.worker:
                self.join()
                self.app.worker = None
        return [w['apps'] for w in self.app.waiting], sorted(self.tested()[before:])

    def due(self, **options):
        return self.save(start='2026-12-27', time='09:00', enabled=True, **options)

    def test_runs_once_per_day_on_the_phones_plugged_in_then(self):
        self.idle(60)
        now = datetime(2026, 12, 27, 14, 0)
        pid = self.save(start='2026-12-15', time='14:00', enabled=True, batch=1, auto_install=True)
        with patch('db._stamp', return_value='2026-12-27 14:00:00'):
            self.app.tick(now - timedelta(seconds=1))
            self.assertIsNone(self.app.worker)
            self.app.tick(now)
            self.join()
            self.app.tick(now + timedelta(hours=1))
        self.assertEqual([101, 102, 103], self.tested())
        self.assertTrue(self.driver.call_args.kwargs['auto_install'])
        run, = self.app.store.history(pid)
        self.assertEqual(('schedule', 'pass'), (run['source'], run['status']))
        # A manual run takes the place of that day's scheduled one.
        with patch('db._stamp', return_value='2026-12-28 09:00:00'):
            self.app.start(pid, subset=[102])
            self.join()
        self.app.tick(now + timedelta(days=1))
        self.app.tick(now + timedelta(days=2))
        self.assertEqual(2, len(self.app.store.history(pid)))

    def test_waits_for_a_phone_without_using_up_the_day(self):
        waiting = self.due(name='App A', slots=[102])
        others = [self.due(name=f'App {x}', package=f'vn.qa.{x.lower()}') for x in 'BCDE']
        self.rescan()
        self.assertEqual((['App A', 'App B, App C, App D và 1 app khác'], []), self.tick())
        chosen, everyone = (w['reason'] for w in self.app.snapshot()['waiting'])
        self.assertEqual('Máy đã chọn chưa sẵn sàng: Galaxy 2. Cắm máy đó hoặc chọn máy khác trong Cấu hình.', chosen)
        self.assertIn('Chưa có điện thoại nào sẵn sàng', everyone)
        self.assertEqual([[]] * 5, [self.app.store.history(pid) for pid in [waiting, *others]])
        # App A keeps waiting for its own phone while the others can use the one that is here.
        self.rescan(phone(1))
        self.idle(60)
        for _ in others:
            self.assertEqual(([], [101]), self.tick())
        self.assertEqual('schedule', self.app.store.history(others[0])[0]['source'])
        self.assertEqual((['App A'], []), self.tick())
        self.assertEqual(chosen, self.app.waiting[0]['reason'])
        # Every phone it asks for is here now, so there is nothing more to wait for.
        self.rescan(phone(1), phone(2))
        self.assertEqual(([], [102]), self.tick())

    def test_phones_plugged_in_one_after_another_all_take_part(self):
        self.due(name='App A')
        self.rescan()
        self.assertEqual((['App A'], []), self.tick())
        for count in (1, 2, 3):
            self.rescan(*(phone(n) for n in range(1, count + 1)))
            self.assertEqual((['App A'], []), self.tick())
            self.assertIn('Đang đợi cắm thêm máy', self.app.waiting[0]['reason'])
            self.idle(50)
            self.assertEqual((['App A'], []), self.tick())
        # A loose cable is not a new phone, or it would hold the schedule all day.
        self.rescan(phone(1), phone(3))
        self.rescan(phone(1), phone(2), phone(3))
        self.idle(10)
        self.assertEqual(([], [101, 102, 103]), self.tick())

    def test_a_failed_scan_does_not_restart_the_wait(self):
        self.due()
        self.rescan(phone(1))
        self.idle(40)
        self.scan.side_effect = RuntimeError('adb không trả lời')
        self.app.refresh()
        self.wait_for_scan()
        self.scan.side_effect = lambda: list(self.phones)
        self.idle(25)
        self.assertEqual(([], [101]), self.tick())

    def test_chosen_phone_that_stays_away_does_not_block_the_others(self):
        self.due(slots=[101, 102])
        self.rescan(phone(1), phone(3))
        self.assertEqual((['vn.qa.demo'], []), self.tick())
        self.idle(60)
        self.assertEqual(([], [101]), self.tick())
        self.assertEqual(['pass', 'skip'], [r['status'] for r in self.app.store.history(1)[0]['results']])

    def test_sleeping_pc_does_not_start_on_the_phones_of_yesterday(self):
        self.due()
        self.idle(60)
        self.sleep(8 * 3600)
        self.assertEqual(([], []), self.tick(), 'the last scan is from before the night')
        self.rescan(phone(1))
        self.assertEqual((['vn.qa.demo'], []), self.tick())
        self.idle(30)
        self.rescan(phone(1), phone(2), phone(3))
        self.idle(50)
        self.assertEqual((['vn.qa.demo'], []), self.tick())
        self.idle(10)
        self.assertEqual(([], [101, 102, 103]), self.tick())

    def test_all_phones_coming_back_at_once_are_new_again(self):
        """A USB hub that lost its power brings its phones back one by one."""
        self.due()
        self.idle(60)
        self.rescan()
        self.rescan(phone(1))
        self.assertEqual((['vn.qa.demo'], []), self.tick())
        self.rescan(phone(1), phone(2), phone(3))
        self.idle(60)
        self.assertEqual(([], [101, 102, 103]), self.tick())

    def test_failed_scan_is_not_a_ready_phone(self):
        self.due()
        self.idle(60)
        self.scan.side_effect = RuntimeError('Không tìm thấy adb.')
        with self.assertLogs('mossqa', 'ERROR'):
            self.app.refresh()
            self.wait_for_scan()
        self.assertEqual((['vn.qa.demo'], []), self.tick())
        self.assertIn('Chưa có điện thoại nào sẵn sàng', self.app.waiting[0]['reason'])

    def test_hidden_phone_of_a_restored_app_is_named(self):
        pid = self.due(slots=[101])
        self.app.command('archive', {'pid': pid, 'archived': True})
        self.app.command('hide', {'slot': 101, 'hidden': True})
        self.app.command('archive', {'pid': pid, 'archived': False})
        self.app.store.save(dict(id=pid, enabled=True))
        self.assertEqual((['vn.qa.demo'], []), self.tick())
        self.assertIn('Galaxy 1 (đang ẩn)', self.app.waiting[0]['reason'])

    def test_nothing_is_decided_before_the_first_scan(self):
        self.save(start='2026-12-27', time='09:00', enabled=True)
        self.app.scanned = False
        self.app.tick(datetime(2026, 12, 27, 14, 0))
        self.assertEqual(([], None), (self.app.snapshot()['waiting'], self.app.worker))

    def test_busy_phone_holds_the_schedule(self):
        self.save(enabled=True, start='2026-06-02')

        def busy(machine):
            self.app.tick(datetime(2026, 6, 2, 12))
            return []

        self.packages.side_effect = busy
        self.app.command('packages', {'slot': 101})
        self.assertIsNone(self.app.worker)


class SelfTestTest(unittest.TestCase):
    """The check that runs after every build, on a PC that may have no phone plugged in."""

    def check(self, *answers):
        window = Mock()
        window.evaluate_js.side_effect = answers
        result = {}
        with patch.object(main.time, 'sleep'):
            main._smoke(window, result)
        window.destroy.assert_called_once()
        return result

    def test_passes_without_a_phone_once_the_first_scan_is_done(self):
        waiting = dict(ready=True, scanned=False, count=0, error='')
        self.assertEqual(dict(ok=True, ready=True, scanned=True, count=0),
                         self.check(False, dict(waiting, ready=False), waiting, dict(waiting, scanned=True)))

    def test_reports_why_phones_cannot_be_read(self):
        result = self.check(dict(ready=True, scanned=False, count=0, error='Không tìm thấy adb.'))
        self.assertEqual((False, 'Không tìm thấy adb.'), (result['ok'], result['error']))

    def test_page_is_complete(self):
        page = main.render_html()
        for marker in ('<!--STYLE-->', '<!--SCRIPT-->', 'v1.5'):
            self.assertNotIn(marker, page)
        self.assertIn('v' + version.VERSION, page)


if __name__ == '__main__':
    unittest.main()
