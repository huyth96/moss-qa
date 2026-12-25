"""Integration checks for multi-app runs using a real temporary SQLite store."""
from contextlib import contextmanager
from datetime import date, datetime, timedelta
from pathlib import Path
import sqlite3
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

import engine
from test_engine import phone

ALL = tuple(range(101, 107))
APPS = ('Alpha', 'Beta', 'Gamma')


@contextmanager
def session(machine, stop, emit, close=True):
    yield


class ManyTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.phones = [phone(n) for n in range(1, 7)]
        self.mock('scan', side_effect=lambda: list(self.phones))
        self.mock('keep_open', new=session)
        self.driver = self.mock('run_device', return_value=dict(status='pass'))
        self.app = engine.Coordinator(self.root, schedule=False)
        self.store = self.app.store
        self.day = date.today().isoformat()
        self.release = threading.Event()
        self.addCleanup(self.shutdown)
        self.wait_for_scan()
        self.ids = [self.app.command('save', dict(name=x, package=f'org.demo.{x.lower()}', enabled=True,
                    slots=[102], batch=1, steps=[dict(type='wait', seconds=9)]))['id'] for x in APPS]
        self.config = dict(slots=[], batch=6, close=True, auto_install=True, steps=[dict(type='random', count=15)])

    def mock(self, name, **opts):
        p = patch.object(engine.devices, name, **opts)
        self.addCleanup(p.stop)
        return p.start()

    def shutdown(self):
        self.release.set()
        self.app.cancel.set()
        self.app.exit.set()
        if self.app.worker:
            self.join()
        self.wait_for_scan()

    def wait_for_scan(self):
        limit = time.monotonic() + 3
        while self.app.snapshot()['scanning'] and time.monotonic() < limit:
            time.sleep(.005)

    def rescan(self, *phones):
        self.wait_for_scan()
        self.phones[:] = phones
        self.app.refresh()
        self.wait_for_scan()

    def join(self):
        self.app.worker.join(10)
        self.assertFalse(self.app.worker.is_alive())
        self.assertIsNone(self.app.snapshot()['activity'])

    def request(self, **args):
        return dict(dict(day=self.day, mode='pending', pids=self.ids, config=self.config), **args)

    def run_many(self, **args):
        token = self.app.command('run_many', self.request(**args))
        self.join()
        self.wait_for_scan()
        return token

    def record(self, pid, pairs):
        rid = self.store.start_run(pid, 'manual')
        for slot, status in pairs.items():
            self.store.add_result(rid, slot, dict(status=status, message='saved'))
        self.store.end_run(rid, engine.final_status(list(pairs.values())))

    def slots(self, pid):
        return [r['slot'] for r in self.store.history(pid)[0]['results']]

    def test_retry_pending_then_force_preserve_day_and_project_configs(self):
        a, b, c = self.ids
        self.app.command('goal', {'value': 6})
        old = (date.today() - timedelta(days=1)).isoformat()
        with patch('db._stamp', return_value=old + ' 23:55:00'):
            self.record(a, {106: 'pass'})
        self.record(a, {n: 'pass' if n < 106 else 'fail' for n in ALL})
        self.record(a, {101: 'fail'})  # The earlier success on 101 remains valid for today.
        self.record(b, {101: 'pass', 102: 'skip', 103: 'cancel', 104: 'fail'})
        self.record(c, {n: 'pass' for n in ALL})
        saved = self.store.projects()
        self.assertIsNone(self.app.command('data', {})['shared'])
        self.app.command('save_shared', self.config)
        limited = dict(self.config, slots=[101, 102, 103, 106], close=False, batch=4)
        token = self.run_many(mode='retry', config=limited)
        latest = self.app.command('data', {'pid': a})
        self.assertEqual(latest['calendar'][self.day], latest['today'][str(a)])
        self.assertEqual((1, 'fail' != latest['calendar'][old]['status']), (latest['calendar'][old]['passed'], True))
        self.assertEqual((6, 'pass'), (latest['calendar'][self.day]['passed'], latest['calendar'][self.day]['status']))
        retry = latest['history'][0]
        self.assertEqual((token, 'retry', [106]), (retry['id'], retry['source'], self.slots(a)))
        self.assertEqual([102, 103], self.slots(b))
        self.assertEqual(1, len(self.store.history(c)))
        self.assertEqual(3, self.driver.call_count)
        for call in self.driver.call_args_list:
            machine, pkg, steps, folder, *_ = call.args
            self.assertEqual(self.config['steps'], steps)
            self.assertEqual(dict(close=False, auto_install=True), call.kwargs)
            rid = self.store.history(a if pkg == 'org.demo.alpha' else b)[0]['id']
            self.assertEqual(self.root.resolve() / 'runs' / str(rid) / f"may-{machine['slot'] - 100:02}", folder)
            self.assertTrue(folder.is_dir())
        with self.assertRaises(ValueError):
            self.run_many(mode='retry', config=limited)
        self.run_many(config=limited)
        self.assertEqual([106], self.slots(b))
        self.run_many()
        self.assertEqual([104, 105], self.slots(b))
        self.assertEqual(6, self.driver.call_count)
        with self.assertRaises(ValueError):
            self.run_many()
        self.assertTrue(all(v['passed'] == 6 for v in self.store.today(self.day).values()))
        self.run_many(mode='all', config=limited)
        self.assertEqual(18, self.driver.call_count)
        self.assertEqual(saved, self.store.projects())
        self.assertEqual(self.config, self.app.command('data', {})['shared'])
        self.assertEqual([], self.store.due(datetime.now().replace(hour=23, minute=59)))

    def test_only_plugged_in_phones_take_part(self):
        a, b, c = self.ids
        self.record(a, {101: 'fail', 102: 'fail'})
        self.rescan(phone(1), phone(3))
        self.run_many(mode='retry')
        self.assertEqual([101], self.slots(a), 'phone 102 is not on the cable')
        # A phone chosen by name is reported as skipped, without opening a session on it.
        with patch.object(engine.devices, 'keep_open', side_effect=session) as opened:
            self.run_many(pids=[b], config=dict(self.config, slots=[101, 102]))
        self.assertEqual([101], [call.args[0]['slot'] for call in opened.call_args_list])
        self.assertEqual([('pass', ''), ('skip', 'Máy chưa cắm USB.')],
                         [(r['status'], r['message']) for r in self.store.history(b)[0]['results']])
        # Nothing left to do on the phones that are here.
        with self.assertRaisesRegex(ValueError, 'Không còn máy'):
            self.run_many(pids=[b], config=dict(self.config, slots=[101, 102]))
        self.run_many(pids=[b, c], config=dict(self.config, slots=[101, 102]))
        self.assertEqual((1, [101, 102]), (len(self.store.history(b)), self.slots(c)))
        self.rescan()
        with self.assertRaisesRegex(ValueError, 'Chưa có điện thoại nào sẵn sàng'):
            self.run_many()
        self.assertEqual(1, len(self.store.history(c)))

    def test_mumu_results_of_the_day_count_but_are_never_run_again(self):
        a, b, c = self.ids
        db = sqlite3.connect(self.store.path)
        with db:
            for n in (1, 2):
                db.execute("""INSERT INTO profiles(id, kind, serial, name, first_seen, last_seen, hidden)
                              VALUES(?, 'mumu', ?, ?, ?, ?, 1)""", (n, f'mumu-{n:02}', f'MuMu {n:02}', self.day, self.day))
            rid = db.execute("INSERT INTO runs(pid,started,ended,source,status) VALUES(?,?,'x','all','fail')",
                             (a, self.day + ' 00:00:01')).lastrowid
            db.executemany("INSERT INTO results VALUES(?,?,?,'','',1,'','')", [(rid, 1, 'pass'), (rid, 2, 'fail')])
        db.close()
        now = self.app.snapshot()
        self.assertEqual((list(ALL), 'M02'), (now['slots'], now['profiles']['2']['no']))
        with self.assertRaisesRegex(ValueError, 'Không còn máy'):
            self.run_many(mode='retry')
        self.run_many(pids=[a])
        self.assertEqual(list(ALL), self.slots(a))
        self.assertEqual(7, self.store.today(self.day)[str(a)]['passed'])
        with self.assertRaises(ValueError):
            self.run_many(config=dict(self.config, slots=[1]))

    def test_progress_and_cancellation_cover_the_entire_queue(self):
        ready = threading.Event()

        def worker(machine, package, steps, folder, stop, emit, **opts):
            if package == 'org.demo.beta':
                emit('Bấm 3/15')
                ready.set()
                self.release.wait(6)
            return dict(status='cancel' if stop.is_set() else 'pass')

        self.driver.side_effect = worker
        token = self.app.command('run_many', self.request(config=dict(self.config, batch=1, slots=[103, 106])))
        self.assertTrue(ready.wait(4))
        active = self.app.snapshot()['activity']
        self.assertEqual((token, True, 1, 6), (active['run'], active['many'], active['completed'], active['total']))
        self.assertEqual(self.ids, active['pids'])
        self.assertEqual({str(pid): [103, 106] for pid in self.ids}, active['targets'])
        self.assertEqual([103], active['finished'][str(self.ids[0])])
        self.assertEqual('Beta · Bấm 3/15', active['steps']['103'])
        self.assertEqual(1, self.store.today(self.day)[str(self.ids[0])]['passed'])
        with patch.object(self.store, 'due') as due:
            self.app.tick(datetime.now())
            due.assert_not_called()
        for action, data in [('run', {'pid': self.ids[0]}), ('save_shared', self.config),
                             ('run_many', self.request()), ('packages', {'slot': 104})]:
            with self.assertRaises(ValueError):
                self.app.command(action, data)
        self.app.command('stop', {'run': token + 1})
        self.assertFalse(self.app.cancel.is_set())
        self.app.command('stop', {'run': token})
        self.assertTrue(self.app.snapshot()['activity']['cancelling'])
        self.release.set()
        self.join()
        self.assertEqual(2, self.driver.call_count)
        for pid in self.ids:
            run, = self.store.history(pid)
            self.assertEqual(('cancel', [103, 106]), (run['status'], self.slots(pid)))
        self.driver.side_effect = None
        self.run_many(mode='retry')
        self.assertEqual(7, self.driver.call_count)

    def test_one_session_per_phone_and_app_failure_isolation(self):
        rendezvous = threading.Barrier(2, timeout=4)
        finished, started, active, calls = set(), {}, {}, {}
        guard = threading.Lock()

        @contextmanager
        def scope(machine, stop, emit, close):
            slot = machine['slot']
            with guard:
                started[slot] = set(finished)
                active[threading.get_ident()] = slot
                calls[slot] = []
            rendezvous.wait()
            try:
                yield
            finally:
                with guard:
                    finished.add(slot)
                    active.pop(threading.get_ident())

        def driver(machine, package, *args, **kwargs):
            calls[machine['slot']].append((active[threading.get_ident()], package))
            if machine['slot'] == 101 and package == 'org.demo.alpha':
                raise RuntimeError('Intentional app failure')
            return dict(status='pass')

        self.driver.side_effect = driver
        with self.assertLogs('mossqa', 'ERROR'), patch.object(engine.devices, 'keep_open', scope):
            self.run_many(config=dict(self.config, slots=[101, 102, 104, 105], batch=2))
        self.assertEqual({101: set(), 102: set(), 104: {101, 102}, 105: {101, 102}}, started)
        for slot, events in calls.items():
            self.assertEqual([(slot, f'org.demo.{x.lower()}') for x in APPS], events)
        self.assertEqual(['fail', 'pass', 'pass'], [self.store.history(pid)[0]['status'] for pid in self.ids])

    def test_failed_enter_and_exit_retain_correct_per_app_results(self):
        @contextmanager
        def scope(machine, *args, **opts):
            if machine['slot'] == 101:
                raise RuntimeError('occupied')
            yield
            raise RuntimeError('shutdown failed')

        with self.assertLogs('mossqa', 'ERROR'), patch.object(engine.devices, 'keep_open', scope):
            self.run_many(config=dict(self.config, slots=[101, 106]))
        self.assertEqual(3, self.driver.call_count)
        self.assertIn('Galaxy 6 · shutdown failed', self.app.snapshot()['last'])
        for pid in self.ids:
            failed, passed = self.store.history(pid)[0]['results']
            self.assertEqual(('fail', 'occupied'), (failed['status'], failed['message']))
            self.assertEqual('pass', passed['status'])
        self.run_many(mode='retry')
        self.assertEqual([101] * 3, [call.args[0]['slot'] for call in self.driver.call_args_list[3:]])

    def test_invalid_inputs_do_not_create_runs(self):
        a, b, c = self.ids
        self.app.command('archive', {'pid': c, 'archived': True})
        bad_requests = [dict(pids=ids) for ids in ([], [True], ['1'], [a, c], [a, 99], [b, b], None)]
        bad_requests.extend([dict(mode='other'), dict(mode='retry'), dict(day='2000-01-01'),
                             dict(config=None), dict(config=dict(self.config, batch=0)),
                             dict(config=dict(self.config, steps=[{'type': 'bad'}])),
                             dict(config=dict(self.config, steps=[{'type': 'random', 'count': 101}]))])
        for bad in bad_requests:
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                self.run_many(pids=bad.get('pids', [a, b]), **{k: v for k, v in bad.items() if k != 'pids'})
        for pid in self.ids:
            self.assertEqual([], self.store.history(pid))
        self.driver.assert_not_called()

    def test_incomplete_writes_can_be_resumed(self):
        with self.assertLogs('mossqa', 'ERROR'), patch.object(self.store, 'add_result', side_effect=OSError()):
            self.run_many(config=dict(self.config, slots=[103]))
        self.assertEqual(['interrupted'] * 3, [self.store.history(pid)[0]['status'] for pid in self.ids])
        self.run_many(config=dict(self.config, slots=[103]))
        self.assertEqual(['pass'] * 3, [self.store.history(pid)[0]['status'] for pid in self.ids])


if __name__ == '__main__':
    unittest.main()
