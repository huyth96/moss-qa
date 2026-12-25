"""Shared profiles and all-app reservations, always in a disposable database."""
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from daily import by_day, summarize
from db import Store, validate_shared


PHONES = range(101, 113)
DAY = '2026-12-16'
TOMORROW = '2026-12-17'


def profile():
    return dict(slots=[112, 103, 101], batch=6, auto_install=True, close=False,
                steps=[dict(type='wait', seconds=2.5), dict(type='tap', x=22.5, y=100),
                       dict(type='assert', text='  Đã mở  '), dict(type='random', count=20)])


class SharedValidationTests(unittest.TestCase):
    def test_normalizes_without_mutating_or_sharing_nested_values(self):
        data = profile()
        clean = validate_shared(data)
        self.assertEqual(data, profile())
        self.assertEqual(clean['slots'], [101, 103, 112])
        self.assertEqual(clean['steps'][2]['text'], 'Đã mở')
        clean['steps'][0]['seconds'] = 55
        clean['slots'].clear()
        self.assertEqual(data, profile())

    def test_profile_has_an_exact_schema_and_valid_device_fields(self):
        for key in profile():
            item = profile()
            del item[key]
            with self.subTest(missing=key), self.assertRaises(ValueError):
                validate_shared(item)
        for field, values in {
            'id': [1], 'package': ['vn.test.app'], 'name': ['Demo'],
            'start': [DAY], 'enabled': [True], 'time': ['07:30'], 'archived': [False],
            'batch': [0, 31, '1', True, 1.0, None],
            'slots': [[0], [3], [100], [False], [101, 101], ['101'], '101', None],
            'auto_install': [1, 'true', None], 'close': [0, 'false', None],
            'steps': [None, [dict(type='shell')], [dict(type='tap', x=101, y=11)],
                      [dict(type='wait', seconds=60)] * 31, [dict(type='assert', text=' ')],
                      [dict(type='random', count=0)], [dict(type='random', count=100)] * 3]}.items():
            for value in values:
                with self.subTest(field=field, value=value), self.assertRaises(ValueError):
                    validate_shared({**profile(), field: value})
        for item in (None, [], 'x'):
            with self.subTest(item=item), self.assertRaises(ValueError):
                validate_shared(item)


class SharedStoreTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name) / 'Cấu hình chung'
        self.store = Store(self.folder)
        self.store.sync_profiles([dict(serial=f'S{n}', brand='', model='', android='', label=f'Máy {n}')
                                  for n in PHONES])
        self.a = self.store.save(dict(package='vn.shared.one', enabled=True, time='07:30',
                                      slots=[103], steps=[dict(type='wait', seconds=8)]))['id']
        self.b = self.store.save(dict(package='vn.shared.two', batch=1, auto_install=False))['id']

    def test_shared_profile_persists_separately_from_project_settings(self):
        before = self.store.projects()
        self.assertIsNone(self.store.shared())
        original = profile()
        saved = self.store.save_shared(original)
        expected = deepcopy(saved)
        self.assertEqual(expected, validate_shared(profile()))
        original['slots'].append(105)
        saved['steps'].clear()
        loaded = Store(self.folder).shared()
        self.assertEqual(loaded, expected)
        loaded['slots'].clear()
        with self.assertRaises(ValueError):
            self.store.save_shared(dict(profile(), batch=31))
        self.assertEqual(self.store.shared(), expected)
        updated = dict(profile(), slots=[], auto_install=False, close=True,
                       batch=30, steps=[])
        self.store.save_shared(updated)
        reopened = Store(self.folder)
        self.assertEqual(reopened.shared(), updated)
        self.assertEqual(reopened.projects(), before)
        self.assertEqual(reopened.history(self.a), [])
        self.assertEqual(reopened.history(self.b), [])

    def test_reservation_is_atomic_if_second_project_is_missing_or_archived(self):
        self.store.set_archived(self.b, True)
        with patch('db._stamp', return_value=DAY + ' 10:00:00'):
            for pids, source in (([self.a, self.b], 'all'), ([self.a, 9876], 'retry'),
                                 ([self.a, self.a], 'all'), ([], 'all'), ([True], 'retry'),
                                 ([self.a], 'manual')):
                with self.subTest(pids=pids, source=source), self.assertRaises(ValueError):
                    self.store.start_many(pids, source, DAY)
                self.assertEqual(self.store.history(self.a), [])
                self.assertEqual(self.store.history(self.b), [])

    def test_one_running_app_blocks_other_reservations_until_recovered(self):
        with patch('db._stamp', return_value=DAY + ' 10:00:00'):
            rid = self.store.start_run(self.a, 'manual')
            with self.assertRaises(ValueError):
                self.store.start_many([self.b], 'retry', DAY)
            self.assertEqual(self.store.history(self.b), [])
            self.store.end_run(rid, 'pass')
            ids = self.store.start_many([self.a, self.b], 'retry', DAY)
            self.assertEqual(set(ids), {self.a, self.b})
            self.assertEqual(len(set(ids.values())), 2)
            for pid, reserved_id in ids.items():
                current = self.store.history(pid)[0]
                self.assertEqual(current['id'], reserved_id)
                self.assertEqual(current['source'], 'retry')
                self.assertEqual(current['status'], 'running')
            self.assertEqual(Store(self.folder).recover(), 2)
            self.assertEqual(self.store.recover(), 0)
        self.assertEqual([self.store.history(pid)[0]['status'] for pid in ids],
                         ['interrupted', 'interrupted'])

    def test_midnight_rejects_a_stale_day_and_preserves_start_date_for_all_apps(self):
        last_second = DAY + ' 23:59:59'
        midnight = TOMORROW + ' 00:00:00'
        with patch('db._stamp', return_value=midnight), self.assertRaises(ValueError):
            self.store.start_many([self.a, self.b], 'retry', DAY)
        self.assertEqual(self.store.history(self.a), [])
        self.assertEqual(self.store.history(self.b), [])
        with patch('db._stamp', side_effect=[last_second, midnight]):
            ids = self.store.start_many([self.b, self.a], 'all', DAY)
        with patch('db._stamp', return_value=midnight):
            for pid, rid in ids.items():
                self.store.add_result(rid, 103, dict(status='pass'))
                self.store.end_run(rid, 'pass')
                row, = self.store.history(pid)
                self.assertEqual(row['started'], last_second)
                self.assertEqual(row['ended'], midnight)
                self.assertEqual(row['source'], 'all')
                self.assertEqual(self.store.today(DAY)[str(pid)]['passed'], 1)
            next_rid = self.store.start_run(self.b, 'schedule')
            self.store.add_result(next_rid, 103, dict(status='fail'))
            self.store.end_run(next_rid, 'fail')
        self.assertEqual(self.store.today(TOMORROW)[str(self.a)], summarize([]))
        self.assertEqual(self.store.today(TOMORROW)[str(self.b)]['status'], 'fail')
        self.assertEqual(self.store.today(DAY)[str(self.b)]['passed'], 1)

    def test_today_matches_history_rollup_for_active_apps_and_each_local_day(self):
        c = self.store.save(dict(package='vn.shared.three'))['id']
        with patch('db._stamp', return_value=DAY + ' 10:00:00'):
            first = self.store.start_many([self.a, self.b, c], 'all', DAY)
            for slot in PHONES:
                self.store.add_result(first[self.a], slot,
                                      dict(status='fail' if slot == 105 else 'pass', message='Lần đầu'))
            self.store.add_result(first[self.b], 105, dict(status='cancel'))
            self.store.add_result(first[c], 112, dict(status='pass'))
            for pid, state in ((self.a, 'fail'), (self.b, 'cancel'), (c, 'pass')):
                self.store.end_run(first[pid], state)
            retry = self.store.start_many([self.a, self.b], 'retry', DAY)
            self.store.add_result(retry[self.a], 105, dict(status='pass', message='Đã sửa'))
            self.store.add_result(retry[self.a], 102, dict(status='fail', message='Lỗi mới'))
            self.store.add_result(retry[self.b], 105, dict(status='skip', message='Chưa cài'))
            self.store.end_run(retry[self.a], 'fail')
            self.store.end_run(retry[self.b], 'skip')
            self.store.set_archived(c, True)
        with patch('db._stamp', return_value=TOMORROW + ' 09:00:00'):
            self.store.start_run(self.a, 'schedule')
        store = Store(self.folder)
        for day in (DAY, TOMORROW):
            view = store.today(day)
            self.assertEqual(set(view), {str(self.a), str(self.b)})
            for pid in (self.a, self.b):
                expected = by_day(store.history(pid)).get(day, summarize([]))
                self.assertEqual(view[str(pid)], expected)
        a, b = (store.today(DAY)[str(pid)] for pid in (self.a, self.b))
        self.assertEqual((a['status'], a['passed']), ('pass', 12))
        self.assertEqual(a['slots']['102']['run'], first[self.a])
        self.assertEqual(a['slots']['105']['message'], 'Đã sửa')
        self.assertEqual(b['slots']['105']['message'], 'Chưa cài')
        self.assertEqual(b['passed'], 0)
        self.assertEqual(store.today(TOMORROW)[str(self.a)]['status'], 'running')
        store.set_archived(c, False)
        self.assertEqual(store.today(DAY)[str(c)]['passed'], 1)


if __name__ == '__main__':
    unittest.main()
