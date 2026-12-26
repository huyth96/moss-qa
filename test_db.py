"""Only isolated SQLite databases in TemporaryDirectory are used here."""
import sqlite3
import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from db import MAX_PASTE, Store, packages_in
from fleet import DEFAULT_STEPS

sqlite3_connect = sqlite3.connect


def phone(n, **kwargs):
    return dict(dict(serial=f'SER{n:02}', brand='samsung', model=f'SM-A{n:02}', android='14',
                     label=f'Galaxy {n:02}'), **kwargs)


class TestStore(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name) / 'Thử nghiệm'
        self.store = Store(self.folder)

    def phones(self, count):
        return [p['id'] for p in self.store.sync_profiles([phone(n) for n in range(1, count + 1)]).values()]

    def add(self, **kwargs):
        return self.store.save({'package': 'vn.moss.testapp', 'start': '2026-12-25',
                                'enabled': True, **kwargs})

    def test_round_trip_and_unique_id(self):
        steps = [{'type': 'tap', 'x': 0, 'y': 100}, {'type': 'wait', 'seconds': 60},
                 {'type': 'assert', 'text': 'Đăng ký'}]
        p = self.add(name='Test 🎮', steps=steps,
                     package='https://play.google.com/store/apps/details?hl=vi&id=vn.moss.testapp&foo=xyz')
        self.assertEqual(p, dict(id=1, name='Test 🎮', package='vn.moss.testapp',
                                 start='2026-12-25', time='09:00', enabled=True,
                                 batch=12, close=True, slots=[],
                                 steps=steps, archived=False, auto_install=False))
        self.assertEqual(Store(self.folder).projects(), [p])
        p2 = self.store.save(dict(id=p['id'], name='Bản cập nhật'))
        self.assertEqual(p2, dict(p, name='Bản cập nhật'))
        with self.assertRaises(ValueError):
            self.add(package='https://play.google.com/apps/testing/vn.moss.testapp?hl=vi')
        self.assertEqual(self.store.project(p['id']), p2)
        test = self.add(package='https://play.google.com/apps/test/com.moss.hello_world/12')
        self.assertEqual(test['package'], 'com.moss.hello_world')
        with self.assertRaises(ValueError):
            self.store.save(dict(test, package=p['package']))

    def test_pasted_list_of_apps(self):
        text = '''Link app nè:   https://play.google.com/apps/testing/vn.demo.one
            2. https://play.google.com/store/apps/details?hl=vi&id=vn.demo.two&gl=VN.

            - vn.demo.three
            * vn.demo.four, vn.demo.five; vn.demo.six
            Game mới (https://play.google.com/apps/testing/vn.demo.seven)
            market://details?id=vn.demo.eight  PLAY.google.com/store/apps/details?id=vn.demo.nine
            \u200bhttps://play.google.com/apps/testing/vn.demo.one\ufeff'''
        names = 'one two three four five six seven eight nine'.split()
        self.assertEqual(packages_in(text), ['vn.demo.' + n for n in names])
        self.assertEqual(packages_in(text.replace('\n', '\r\n')), ['vn.demo.' + n for n in names])
        self.assertEqual(packages_in('vn.demo.one'), ['vn.demo.one'])
        for bad, shown in (('vn.demo.one\nxin chào', 'xin chào'), ('vn.demo.one\nhttps://example.com/x', 'example.com'),
                           ('https://play.google.com/store/apps/dev?id=1', 'dev?id=1'), ('App: vn.demo.one', 'App:'),
                           ('https://play.google.com.evil.com/apps/testing/vn.demo.one', 'evil.com')):
            with self.assertRaises(ValueError) as error:
                packages_in(bad)
            self.assertIn(shown, str(error.exception))
        for bad in ('', ' \n ,; ', None, ['vn.demo.one']):
            with self.assertRaises(ValueError):
                packages_in(bad)
        many = [f'vn.demo.app{n}' for n in range(MAX_PASTE + 1)]
        self.assertEqual(packages_in('\n'.join(many[:-1])), many[:-1])
        with self.assertRaises(ValueError):
            packages_in('\n'.join(many))

    def test_save_many_keeps_existing_apps_and_is_all_or_none(self):
        old = self.add(name='Đang thử')
        stored = self.add(package='vn.demo.stored')
        self.store.set_archived(stored['id'], True)
        settings = dict(start='2026-12-26', time='10:30', enabled=True, batch=3, close=False, auto_install=True,
                        slots=[], steps=[dict(type='random', count=20)], name='Bỏ qua tên này')
        result = self.store.save_many(['vn.demo.one', old['package'], 'vn.demo.stored', 'vn.demo.two'], settings)
        self.assertEqual((result['known'], result['archived']), ([old['package']], ['vn.demo.stored']))
        for pid, package in zip(result['added'], ('vn.demo.one', 'vn.demo.two'), strict=True):
            self.assertEqual(self.store.project(pid), dict(settings, id=pid, name=package, package=package, archived=False))
        self.assertEqual(self.store.project(old['id']), old)
        self.assertTrue(self.store.project(stored['id'])['archived'])
        before = self.store.projects()
        for bad in (dict(settings, time='25:00'), dict(settings, start='26/12'), dict(settings, slots=[5])):
            with self.assertRaises(ValueError):
                self.store.save_many(['vn.demo.three'], bad)
        with self.assertRaises(ValueError):
            self.store.save_many(['vn.demo.three', 'not a package'], settings)
        self.assertEqual(self.store.projects(), before)

    def test_scenario_defaults_to_random_taps_and_may_be_empty(self):
        p = self.add()
        self.assertEqual(p['steps'], [dict(type='random', count=15)])
        self.assertEqual(p['steps'], DEFAULT_STEPS)
        steps = [dict(type='random', count=100), dict(type='wait', seconds=2), dict(type='random', count=100)]
        self.assertEqual(self.store.save(dict(id=p['id'], steps=steps))['steps'], steps)
        self.assertEqual(self.store.save(dict(id=p['id'], steps=[]))['steps'], [])

    def test_slots_are_all_phones_or_a_sorted_selection(self):
        p = self.add()
        self.assertEqual(self.store.save(dict(id=p['id'], slots=[113, 101]))['slots'], [101, 113])
        self.assertEqual(self.store.save(dict(id=p['id'], slots=[]))['slots'], [])

    def test_results_need_a_phone_with_a_profile(self):
        rid = self.store.start_run(self.add()['id'], 'manual')
        known, = self.phones(1)
        for slot in (102, 3, 100, True, '101', None):
            with self.subTest(slot=slot), self.assertRaises(ValueError):
                self.store.add_result(rid, slot, dict(status='pass'))
        self.store.add_result(rid, known, dict(status='pass'))
        self.assertEqual([r['slot'] for r in self.store.history(1)[0]['results']], [101])

    def test_auto_install_is_project_specific(self):
        p = self.add(auto_install=True)
        other = self.add(package='vn.moss.another')
        self.assertIs(p['auto_install'], True)
        self.assertIs(other['auto_install'], False)
        self.store.set_archived(p['id'], True)
        self.store.set_archived(p['id'], False)
        self.assertIs(self.store.project(p['id'])['auto_install'], True)
        self.assertIs(self.store.save(dict(id=p['id'], auto_install=False))['auto_install'], False)
        self.assertEqual(self.store.project(other['id']), other)

    def test_batch_size_round_trip(self):
        p = self.add()
        for size in (1, 2, 12, 30):
            with self.subTest(batch=size):
                self.store.save(dict(id=p['id'], batch=size))
                self.assertEqual(self.store.project(p['id']), dict(p, batch=size))
        self.assertEqual(Store(self.folder).project(p['id'])['batch'], 30)

    def test_invalid_package_and_settings(self):
        invalid = ['vn.test;echo', 'vn.moss..game', '42.app', 'vn.moss.x\ncmd', 'vn',
                   'https://fake.net/store/apps/details?id=vn.test',
                   'https://play.google.com@foo.com/store/apps/details?id=vn.test',
                   'https://play.google.com/store/apps/details?id=vn.test&id=vn.other',
                   'https://play.google.com/apps/testing/vn.foo%3Bcmd']
        for value in invalid:
            with self.subTest(package=value), self.assertRaises(ValueError):
                self.add(package=value)
        for key, values in {'start': ['2026-02-29', '2026-7-01', None],
                            'time': ['1:00', '15:60', '24:01'],
                            'slots': [[3], [100], [101, 12], [101, 101], ['101'], [True], 'abc', None],
                            'batch': [0, 31, 2.5, '6', True, False, None], 'enabled': ['true'],
                            'auto_install': ['true', 1, 0, None]}.items():
            for value in values:
                with self.subTest(key=key, value=value), self.assertRaises(ValueError):
                    self.add(**{key: value})
        self.assertEqual([], self.store.projects())

    def test_invalid_steps(self):
        errors = [[{'type': 'tap', 'x': 40, 'y': 101}], [{'type': 'wait', 'seconds': 0}],
                  [{'type': 'tap', 'x': -1, 'y': 33}], [{'type': 'tap', 'x': 1, 'y': float('nan')}],
                  [{'type': 'wait', 'seconds': 61}], [{'type': 'assert', 'text': ''}],
                  [{'type': 'assert', 'text': 'a'*121}], [{'type': 'shell'}],
                  [{'type': 'wait', 'seconds': 7}]*31, [{'type': 'random'}],
                  [{'type': 'random', 'count': 0}], [{'type': 'random', 'count': 101}],
                  [{'type': 'random', 'count': 15.0}], [{'type': 'random', 'count': True}],
                  [{'type': 'random', 'count': '15'}], [{'type': 'random', 'count': 67}]*3]
        for steps in errors:
            with self.subTest(step=steps), self.assertRaises(ValueError):
                self.add(steps=steps)

    def test_schedule_calendar_boundaries(self):
        pid = self.add()['id']
        inactive = self.add(package='vn.moss.inactive', enabled=False)['id']
        for when, expected in [('2026-12-24 23:59', []), ('2026-12-25 08:59', []),
                               ('2026-12-25 09:00', [pid]), ('2027-01-07 23:59', [pid]),
                               ('2027-01-08 09:00', [])]:
            with self.subTest(when=when):
                self.assertEqual(self.store.due(datetime.fromisoformat(when)), expected)
        with patch('db._stamp', return_value='2026-12-25 07:00:00'):
            rid = self.store.start_run(pid, 'manual')
            self.assertEqual([], self.store.due(datetime(2026, 12, 25, 12)))
            self.assertEqual([], self.store.due(datetime(2026, 12, 26, 12)))
            self.store.end_run(rid, 'fail')
        self.assertEqual([], self.store.due(datetime(2026, 12, 25, 12)))
        self.assertEqual([pid], self.store.due(datetime(2026, 12, 26, 12)))
        self.assertFalse(self.store.project(inactive)['enabled'])

    def test_worker_threads_and_recovery(self):
        pid = self.add()['id']
        rid = self.store.start_run(pid, 'scheduled')
        with self.assertRaises(ValueError):
            self.store.start_run(pid, 'manual')
        def write(slot):
            result = dict(status='pass', message='Đạt', version='2.1.0', seconds=1.0,
                          log='', screenshot=f'{slot}.png')
            self.store.add_result(rid, slot, result)
            return dict(result, slot=slot)
        ids = self.phones(12)
        with ThreadPoolExecutor(max_workers=6) as pool:
            expected = list(pool.map(write, ids))
        self.assertEqual(self.store.history(pid)[0]['results'], expected)
        store = Store(self.folder)
        self.assertEqual(1, store.recover())
        self.assertEqual(0, store.recover())
        row = store.history(pid)[0]
        self.assertEqual('interrupted', row['status'])
        self.assertTrue(row['ended'])
        self.assertEqual(row['results'], expected)
        with self.assertRaises(ValueError):
            write(ids[2])
        other = store.start_run(pid, 'manual')
        store.end_run(other, 'cancel')
        self.assertEqual([r['id'] for r in store.history(pid)], [other, rid])
        self.assertEqual([], store.history(pid)[0]['results'])

    def test_archive_and_notes(self):
        pid = self.add()['id']
        other = self.add(package='vn.moss.second')['id']
        self.store.add_note(pid, 'Lỗi ở màn hình đầu')
        self.store.add_note(pid, "Đã sửa 'A'")
        self.assertEqual([], self.store.notes(other))
        with self.assertRaises(ValueError):
            self.store.add_note(pid, ' ')
        self.store.set_archived(pid, True)
        self.assertTrue(self.store.project(pid)['archived'])
        self.assertEqual([other], self.store.due(datetime(2026, 12, 25, 10)))
        with self.assertRaises(ValueError):
            self.store.start_run(pid, 'manual')
        self.store.set_archived(pid, False)
        self.assertFalse(self.store.project(pid)['enabled'])
        self.assertEqual(["Đã sửa 'A'", 'Lỗi ở màn hình đầu'],
                         [n['text'] for n in self.store.notes(pid)])


class TestProfiles(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)
        self.store = Store(self.folder)

    def sync(self, *rows, at='2026-12-25 09:00:00'):
        with patch('db._stamp', return_value=at):
            return self.store.sync_profiles(list(rows))

    def test_each_phone_gets_one_profile_for_good(self):
        self.assertEqual(self.sync(), {})
        found = self.sync(phone(1))
        self.assertEqual(found, {'SER01': dict(
            id=101, kind='usb', serial='SER01', name='Galaxy 01', brand='samsung', model='SM-A01', android='14',
            first_seen='2026-12-25 09:00:00', last_seen='2026-12-25 09:00:00', hidden=False)})
        self.assertEqual(self.store.profiles(), list(found.values()))
        # Another cable order, another day, another process: numbers never move.
        self.store = Store(self.folder)
        found = self.sync(phone(2), phone(1), at='2026-12-26 08:00:00')
        self.assertEqual({s: p['id'] for s, p in found.items()}, {'SER01': 101, 'SER02': 102})
        self.assertEqual((found['SER01']['first_seen'], found['SER01']['last_seen']),
                         ('2026-12-25 09:00:00', '2026-12-26 08:00:00'))
        self.store.set_hidden(102, True)
        found = self.sync(phone(3), phone(2), at='2026-12-26 08:00:05')
        self.assertEqual((found['SER03']['id'], found['SER02']['id'], found['SER02']['hidden']), (103, 102, True))
        self.assertEqual(list(found.values()), sorted(self.store.profiles()[1:], key=lambda p: -p['id']))

    def test_default_names_are_distinct_and_never_empty(self):
        rows = [phone(n, label='Redmi Note 13') for n in (1, 2, 3)] + [phone(4, label=''), phone(5, label=None)]
        self.sync(*rows)
        self.assertEqual([p['name'] for p in self.store.profiles()],
                         ['Redmi Note 13', 'Redmi Note 13 (2)', 'Redmi Note 13 (3)', 'Máy 04', 'Máy 05'])

    def test_sync_refreshes_facts_but_not_the_chosen_name(self):
        self.sync(phone(1), phone(2))
        self.assertEqual(self.store.rename_profile(101, '  Máy  của\nLan ')['name'], 'Máy của Lan')
        self.store.set_hidden(101, True)
        found = self.sync(phone(1, android='15', model='', label='Tên khác'), phone(2), at='2026-12-25 09:00:09')
        lan = found['SER01']
        self.assertEqual((lan['name'], lan['hidden'], lan['android'], lan['model'], lan['last_seen']),
                         ('Máy của Lan', True, '15', 'SM-A01', '2026-12-25 09:00:09'))
        self.assertEqual(self.store.profiles()[0], lan)
        self.assertEqual(found['SER02']['last_seen'], '2026-12-25 09:00:00')

    def test_repeated_scan_does_not_need_the_write_lock(self):
        first = self.sync(phone(1), phone(2))
        with self.store._db(write=True):
            # A run is writing. Waiting for its lock here would raise after the timeout.
            with patch('db.sqlite3.connect', side_effect=lambda path, **_: sqlite3_connect(path, timeout=0)):
                self.assertEqual(self.sync(phone(1), phone(2), at='2026-12-25 09:00:55'), first)
                with self.assertRaises(sqlite3.OperationalError):
                    self.sync(phone(1), phone(2), at='2026-12-25 09:01:00')
        later = self.sync(phone(1), phone(2), at='2026-12-25 09:01:00')
        self.assertEqual({p['last_seen'] for p in later.values()}, {'2026-12-25 09:01:00'})

    def test_simultaneous_scans_and_results(self):
        rows = [phone(n) for n in range(1, 11)]
        pid = self.store.save(dict(package='vn.moss.busy'))['id']
        self.sync(phone(1))
        rid = self.store.start_run(pid, 'manual')
        def work(n):
            if n % 2:
                return {s: p['id'] for s, p in self.store.sync_profiles(rows).items()}
            self.store.add_result(rid, 101, dict(status='pass', message=str(n)))
        with ThreadPoolExecutor(max_workers=8) as pool:
            maps = [m for m in pool.map(work, range(40)) if m]
        self.assertEqual(len(self.store.profiles()), 10)
        self.assertTrue(all(m == {f'SER{n:02}': 100 + n for n in range(1, 11)} for m in maps))

    def test_rename_and_hide_reject_bad_input(self):
        self.sync(phone(1))
        before = self.store.profiles()
        for pid, name in ((101, ' '), (101, 'a' * 61), (101, None), (102, 'Máy'), (None, 'Máy')):
            with self.subTest(pid=pid, name=name), self.assertRaises(ValueError):
                self.store.rename_profile(pid, name)
        for pid, hidden in ((101, 1), (102, True)):
            with self.subTest(pid=pid, hidden=hidden), self.assertRaises(ValueError):
                self.store.set_hidden(pid, hidden)
        self.assertEqual(self.store.profiles(), before)
        self.assertEqual(self.store.rename_profile(101, 'a' * 60)['name'], 'a' * 60)

    def test_two_machines_never_share_a_name(self):
        self.sync(phone(1, label='Galaxy A14'), phone(2, label='Galaxy A14'))
        self.store.set_hidden(101, True)
        with self.store._db(write=True) as db:
            db.execute("""INSERT INTO profiles(id, kind, serial, name, first_seen, last_seen, hidden)
                          VALUES(3, 'mumu', 'mumu-03', 'MuMu 03', '2026-12-01', '2026-12-01', 1)""")
        for name in ('Galaxy A14', ' galaxy  a14', 'mumu 03'):
            with self.subTest(name=name), self.assertRaisesRegex(ValueError, 'kể cả máy đang ẩn'):
                self.store.rename_profile(102, name)
        self.assertEqual(self.store.profiles()[2]['name'], 'Galaxy A14 (2)')
        self.assertEqual(self.store.rename_profile(101, 'GALAXY a14')['name'], 'GALAXY a14')
        self.assertEqual(self.sync(phone(3, label='Galaxy A14'))['SER03']['name'], 'Galaxy A14 (3)')

    def test_hiding_a_phone_takes_it_out_of_the_chosen_lists(self):
        self.sync(phone(1), phone(2), phone(3))
        pids = [self.store.save(dict(package=f'vn.moss.{x}', name=x.upper(), slots=slots))['id']
                for x, slots in (('a', [101, 102]), ('b', []), ('c', [103]), ('d', [101]))]
        self.store.save_shared(dict(slots=[101, 103], batch=2, steps=[], auto_install=True, close=False))
        def lists():
            return [self.store.project(pid)['slots'] for pid in pids] + [self.store.shared()['slots']]
        before = lists()
        # An empty list would send app D to every phone.
        with self.assertRaisesRegex(ValueError, 'duy nhất được chọn cho D[.]'):
            self.store.set_hidden(101, True)
        self.assertEqual((before, False), (lists(), self.store.profiles()[0]['hidden']))
        # An archived app does not run, so it cannot stand in the way. It keeps its choice.
        self.store.set_archived(pids[3], True)
        self.store.set_hidden(101, True)
        self.assertEqual([[102], [], [103], [101], [103]], lists())
        with self.assertRaisesRegex(ValueError, 'duy nhất được chọn cho Cấu hình chung, C[.]'):
            self.store.set_hidden(103, True)
        self.store.set_hidden(101, False)
        self.assertEqual([[102], [], [103], [101], [103]], lists())

    def test_goal(self):
        self.assertEqual(self.store.goal(), 12)
        for value in (0, 51, True, 5.0, '5', None):
            with self.subTest(value=value), self.assertRaises(ValueError):
                self.store.save_goal(value)
        self.store.save_goal(2)
        self.assertEqual(Store(self.folder).goal(), 2)
        pid = self.store.save(dict(package='vn.moss.goal'))['id']
        self.sync(phone(1), phone(2), phone(3))
        with patch('db._stamp', return_value='2026-12-25 10:00:00'):
            rid = self.store.start_run(pid, 'manual')
            for slot, status in ((101, 'pass'), (102, 'pass'), (103, 'fail')):
                self.store.add_result(rid, slot, dict(status=status))
            self.store.end_run(rid, 'fail')
        day = self.store.today('2026-12-25')[str(pid)]
        self.assertEqual((day['status'], day['passed'], day['goal'], set(day['slots'])),
                         ('pass', 2, 2, {'101', '102', '103'}))

    def test_profile_detail_counts_apps_not_attempts(self):
        self.sync(phone(1), phone(2))
        a, b, c = (self.store.save(dict(package=f'vn.moss.{x}', name=x.upper()))['id'] for x in 'abc')
        def run(pid, when, *results, source='manual'):
            with patch('db._stamp', return_value=when):
                rid = self.store.start_run(pid, source)
                for slot, status in results:
                    self.store.add_result(rid, slot, dict(status=status, message='Ghi', version='1.2', seconds=3,
                                                          screenshot='a.png', log='a.txt'))
                self.store.end_run(rid, 'pass')
                return rid
        run(a, '2026-12-11 23:59:59', (101, 'pass'))
        run(a, '2026-12-12 00:00:00', (101, 'fail'))
        run(a, '2026-12-25 08:00:00', (101, 'fail'), (102, 'pass'))
        run(a, '2026-12-25 09:00:00', (101, 'pass'))
        run(a, '2026-12-25 09:30:00', (101, 'fail'))
        run(b, '2026-12-25 10:00:00', (101, 'fail'))
        last = run(c, '2026-12-25 11:00:00', (101, 'skip'), source='retry')
        self.store.set_archived(c, True)
        run(b, '2026-12-26 00:00:00', (101, 'pass'))
        detail = self.store.profile_detail(101, '2026-12-25')
        self.assertEqual(detail['profile'], self.store.profiles()[0])
        days = detail['days']
        self.assertEqual((len(days), days[0]), (14, dict(day='2026-12-12', passed=0, failed=1, tested=1)))
        self.assertEqual(days[-1], dict(day='2026-12-25', passed=1, failed=2, tested=3))
        self.assertEqual([d['tested'] for d in days[1:-1]], [0] * 12)
        self.assertEqual(len(detail['results']), 8)
        self.assertEqual(detail['results'][1], dict(
            run=last, pid=c, app='C', package='vn.moss.c', started='2026-12-25 11:00:00', source='retry',
            status='skip', message='Ghi', version='1.2', seconds=3.0, screenshot='a.png', log='a.txt'))
        self.assertEqual([d['tested'] for d in self.store.profile_detail(102, '2026-12-25')['days']], [0] * 13 + [1])
        with self.store._db(write=True) as db:
            for n in range(60):
                rid = db.execute("INSERT INTO runs(pid, started, source, status) VALUES(?, ?, 'manual', 'pass')",
                                 (b, f'2026-12-26 01:00:{n:02}')).lastrowid
                db.execute("INSERT INTO results VALUES(?, 101, 'pass', '', '', 0, '', '')", (rid,))
        results = self.store.profile_detail(101, '2026-12-26')['results']
        self.assertEqual((len(results), results[0]['started'], results[-1]['started']),
                         (60, '2026-12-26 01:00:59', '2026-12-26 01:00:00'))
        with self.assertRaises(ValueError):
            self.store.profile_detail(103, '2026-12-25')


if __name__ == '__main__':
    unittest.main()
