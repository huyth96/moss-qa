"""Upgrade of a MuMu database (version 1.5.1), always on a disposable copy."""
from contextlib import closing
from datetime import datetime
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from daily import by_day
from db import Store
from fleet import DEFAULT_STEPS

# The exact tables of 1.5.1. Never update this text together with db.py.
OLD_SCHEMA = """
PRAGMA journal_mode=WAL;
CREATE TABLE projects (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    package TEXT NOT NULL UNIQUE,
    start TEXT NOT NULL,
    time TEXT NOT NULL,
    enabled INTEGER NOT NULL,
    batch INTEGER NOT NULL,
    "close" INTEGER NOT NULL,
    slots TEXT NOT NULL,
    steps TEXT NOT NULL,
    archived INTEGER NOT NULL,
    auto_install INTEGER NOT NULL DEFAULT 0 CHECK(auto_install IN (0,1))
);
CREATE TABLE runs (
    id INTEGER PRIMARY KEY,
    pid INTEGER NOT NULL REFERENCES projects(id),
    started TEXT NOT NULL,
    ended TEXT NOT NULL DEFAULT '',
    source TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'running'
);
CREATE INDEX runs_by_date ON runs(pid, started);
CREATE TABLE results (
    run_id INTEGER NOT NULL REFERENCES runs(id),
    slot INTEGER NOT NULL,
    status TEXT NOT NULL CHECK(status IN ('pass','fail','skip','cancel')),
    message TEXT NOT NULL,
    version TEXT NOT NULL,
    seconds REAL NOT NULL,
    screenshot TEXT NOT NULL,
    log TEXT NOT NULL,
    PRIMARY KEY(run_id, slot)
);
CREATE TABLE notes (
    id INTEGER PRIMARY KEY,
    pid INTEGER NOT NULL REFERENCES projects(id),
    created TEXT NOT NULL,
    text TEXT NOT NULL
);
CREATE INDEX notes_by_project ON notes(pid, id);
CREATE TABLE shared_config (
    id INTEGER PRIMARY KEY CHECK(id=1),
    settings TEXT NOT NULL
);
"""
ALL = list(range(1, 13))
TAP = [dict(type='wait', seconds=10), dict(type='tap', x=50, y=50)]
CHECK = [dict(type='wait', seconds=2.5), dict(type='assert', text='Đã mở'), dict(type='tap', x=22.5, y=90)]
SHARED = dict(slots=ALL, batch=1, steps=TAP, auto_install=True, close=False)
PROJECTS = [
    # name, package, start, time, enabled, batch, close, slots, steps, archived, auto_install
    ('Vườn rêu 🎮', 'vn.moss.garden', '2026-12-20', '07:30', 1, 6, 1, ALL, TAP, 0, 1),
    ("Sổ tay 'A'", 'vn.moss.notes', '2026-12-10', '09:00', 1, 2, 0, [7, 8, 9], CHECK, 0, 0),
    ('Chỉ mở', 'vn.moss.open', '2026-12-01', '23:15', 0, 2, 1, ALL, [], 1, 0),
]
RUNS = [
    # id, pid, started, ended, source, status, {slot: status}
    (1, 1, '2026-12-20 07:30:01', '2026-12-20 07:55:00', 'schedule', 'fail',
     {n: 'fail' if n == 5 else 'pass' for n in ALL}),
    (2, 1, '2026-12-20 08:10:00', '2026-12-20 08:12:00', 'retry', 'pass', {5: 'pass'}),
    (3, 1, '2026-12-21 23:59:59', '2026-12-22 00:09:00', 'all', 'pass', {n: 'pass' for n in range(1, 12)}),
    (4, 2, '2026-12-21 09:00:00', '2026-12-21 09:05:00', 'all', 'skip', {7: 'pass', 8: 'skip', 9: 'skip'}),
    (5, 2, '2026-12-22 09:00:00', '2026-12-22 09:05:00', 'manual', 'cancel', {7: 'cancel', 8: 'pass'}),
    (6, 1, '2026-12-23 07:30:00', '2026-12-25 08:00:00', 'schedule', 'interrupted', {1: 'pass'}),
    (7, 3, '2026-12-02 10:00:00', '2026-12-02 10:01:00', 'manual', 'fail', {3: 'fail'}),
    (9, 1, '2026-12-24 07:30:00', '', 'schedule', 'running', {}),
]
# What the calendar of 1.5.1 showed for these runs.
DAYS = {
    1: {'2026-12-20': ('pass', 12), '2026-12-21': ('partial', 11), '2026-12-23': ('interrupted', 1),
        '2026-12-24': ('running', 0)},
    2: {'2026-12-21': ('skip', 1), '2026-12-22': ('cancel', 1)},
    3: {'2026-12-02': ('fail', 0)},
}
HISTORY = ('runs', 'results', 'notes')
BACKUP = 'mossqa-truoc-khi-dung-may-that.sqlite3'


def dump(path, tables):
    with closing(sqlite3.connect(path)) as db:
        return {t: db.execute(f'SELECT rowid, * FROM {t} ORDER BY rowid').fetchall() for t in tables}


def tables(path):
    with closing(sqlite3.connect(path)) as db:
        return sorted(r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'"))


class MigrationTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name) / 'Dữ liệu cũ'
        self.folder.mkdir()
        self.path = self.folder / 'mossqa.sqlite3'
        with closing(sqlite3.connect(self.path)) as db, db:
            db.executescript(OLD_SCHEMA)
            for row in PROJECTS:
                row = [json.dumps(v) if isinstance(v, list) else v for v in row]
                db.execute('''INSERT INTO projects(name, package, start, time, enabled, batch, "close",
                              slots, steps, archived, auto_install) VALUES(?,?,?,?,?,?,?,?,?,?,?)''', row)
            for rid, pid, started, ended, source, status, results in RUNS:
                db.execute('INSERT INTO runs VALUES(?,?,?,?,?,?)', (rid, pid, started, ended, source, status))
                for slot, state in results.items():
                    db.execute('INSERT INTO results VALUES(?,?,?,?,?,?,?,?)',
                               (rid, slot, state, f'Lượt {rid} "máy" {slot}', '1.0.4', 12.345,
                                rf'C:\Dữ liệu\runs\{rid}\mumu-{slot:02}\man-hinh.png', ''))
            db.execute("INSERT INTO notes(pid, created, text) VALUES(1, '2026-12-20 10:00:00', 'Đã sửa\nlỗi “đăng ký”')")
            db.execute('INSERT INTO shared_config VALUES(1, ?)', (json.dumps(SHARED),))
        self.old = dump(self.path, ('projects', 'shared_config') + HISTORY)
        self.old_tables = tables(self.path)

    def files(self):
        return sorted(p.name for p in self.folder.iterdir())

    def assert_migrated(self, store):
        self.assertEqual(dump(self.path, HISTORY), {t: self.old[t] for t in HISTORY})
        self.assertEqual([p['name'] for p in store.profiles()], [f'MuMu {n:02}' for n in ALL])
        self.assertEqual([p['slots'] for p in store.projects()], [[], [], []])
        self.assertEqual(store.goal(), 12)

    def test_history_notes_and_schedule_survive_unchanged(self):
        store = Store(self.folder)
        self.assert_migrated(store)
        for pid, (name, package, start, when, enabled, _, close, _, steps, archived, install) in enumerate(PROJECTS, 1):
            self.assertEqual(store.project(pid), dict(
                id=pid, name=name, package=package, start=start, time=when, enabled=bool(enabled), batch=12,
                close=bool(close), slots=[], steps=CHECK if steps is CHECK else DEFAULT_STEPS,
                archived=bool(archived), auto_install=bool(install)))
        self.assertEqual(store.shared(), dict(SHARED, slots=[], batch=12, steps=DEFAULT_STEPS))
        self.assertEqual(store.recover(), 1)
        self.assertEqual(store.due(datetime(2026, 12, 25, 9)), [1])
        self.assertEqual(store.due(datetime(2026, 12, 23, 9)), [2])

    def test_every_old_day_keeps_its_status(self):
        store = Store(self.folder)
        for goal in (store.goal(), 1, 5, 15):
            for pid, expected in DAYS.items():
                with self.subTest(goal=goal, pid=pid):
                    days = by_day(store.history(pid), goal)
                    self.assertEqual({day: (d['status'], d['passed']) for day, d in days.items()}, expected)
        today = store.today('2026-12-20')['1']
        self.assertEqual((today['status'], today['passed'], today['slots']['5']['run']), ('pass', 12, 2))

    def test_emulators_become_hidden_read_only_profiles(self):
        store = Store(self.folder)
        profiles = {p['id']: p for p in store.profiles()}
        self.assertEqual(list(profiles), ALL)
        self.assertEqual({(p['kind'], p['hidden']) for p in profiles.values()}, {('mumu', True)})
        self.assertEqual(profiles[7]['serial'], 'mumu-07')
        self.assertEqual((profiles[7]['first_seen'], profiles[7]['last_seen']),
                         ('2026-12-20 07:30:01', '2026-12-22 09:00:00'))
        self.assertEqual((profiles[3]['first_seen'], profiles[3]['last_seen']),
                         ('2026-12-02 10:00:00', '2026-12-21 23:59:59'))
        for change in (lambda: store.rename_profile(3, 'Máy mới'), lambda: store.set_hidden(3, False),
                       lambda: store.add_result(9, 3, dict(status='pass')),
                       lambda: store.save(dict(id=1, slots=[3]))):
            with self.assertRaises(ValueError):
                change()
        self.assertEqual(profiles, {p['id']: p for p in store.profiles()})
        detail = store.profile_detail(8, '2026-12-22')
        self.assertEqual([r['run'] for r in detail['results']], [5, 4, 3, 1])
        self.assertEqual(detail['days'][-1], dict(day='2026-12-22', passed=1, failed=0, tested=1))

    def test_phones_continue_the_changeover_day(self):
        store = Store(self.folder)
        found = store.sync_profiles([dict(serial='R58N', brand='samsung', model='A55', android='15', label='Galaxy A55')])
        self.assertEqual(found['R58N']['id'], 101)
        store.add_result(9, 101, dict(status='pass'))
        day = store.today('2026-12-24')['1']
        self.assertEqual((day['passed'], set(day['slots'])), (1, {'101'}))
        self.assertEqual(dump(self.path, ['results'])['results'][:-1], self.old['results'])

    def test_backup_is_the_whole_old_database(self):
        Store(self.folder)
        backup = self.folder / BACKUP
        self.assertEqual(tables(backup), self.old_tables)
        self.assertEqual(dump(backup, self.old), self.old)
        self.assertEqual([n for n in self.files() if not n.startswith('mossqa.sqlite3')], [BACKUP])

    def test_runs_once_and_never_replaces_an_existing_backup(self):
        (self.folder / BACKUP).write_bytes(b'ban sao cu')
        store = Store(self.folder)
        second = BACKUP.replace('.sqlite3', '-2.sqlite3')
        self.assertEqual((self.folder / BACKUP).read_bytes(), b'ban sao cu')
        self.assertEqual(dump(self.folder / second, self.old), self.old)
        store.save_goal(5)
        store.save(dict(id=1, batch=3, steps=TAP))
        before, files = dump(self.path, ('projects', 'profiles', 'settings', 'shared_config')), self.files()
        again = Store(self.folder)
        self.assertEqual(dump(self.path, before), before)
        self.assertEqual(self.files(), files)
        self.assertEqual((again.goal(), again.project(1)['steps']), (5, TAP))

    def test_error_midway_changes_nothing_and_the_next_start_finishes(self):
        with closing(sqlite3.connect(self.path)) as db, db:
            # The shared config is converted after the profiles and the projects.
            db.execute('''CREATE TRIGGER broken BEFORE UPDATE ON shared_config
                          BEGIN SELECT RAISE(ABORT, 'disk'); END''')
        with self.assertRaises(sqlite3.Error):
            Store(self.folder)
        self.assertEqual(tables(self.path), self.old_tables)
        self.assertEqual(dump(self.path, self.old), self.old)
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute('DROP TRIGGER broken')
        self.assert_migrated(Store(self.folder))

    def test_process_killed_midway_changes_nothing_and_the_next_start_finishes(self):
        code = '''
import os, sys, db
rows = []
def die(steps):
    rows.append(steps)
    if len(rows) == 3:
        os._exit(7)
    return steps
db._phone_steps = die
db.Store(sys.argv[1])
'''
        done = subprocess.run([sys.executable, '-c', code, str(self.folder)], timeout=40,
                              cwd=Path(__file__).resolve().parent)
        self.assertEqual(done.returncode, 7)
        self.assertEqual(tables(self.path), self.old_tables)
        self.assertEqual(dump(self.path, self.old), self.old)
        self.assert_migrated(Store(self.folder))

    def test_failed_backup_stops_the_upgrade(self):
        # A folder in the way of the temporary copy makes the backup impossible.
        (self.folder / BACKUP.replace('.sqlite3', '.tmp')).mkdir()
        with self.assertRaisesRegex(RuntimeError, 'Dữ liệu vẫn còn nguyên'):
            Store(self.folder)
        self.assertEqual(tables(self.path), self.old_tables)
        self.assertEqual(dump(self.path, self.old), self.old)

    def test_older_database_without_auto_install(self):
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute('ALTER TABLE projects DROP COLUMN auto_install')
        store = Store(self.folder)
        self.assert_migrated(store)
        self.assertEqual([p['auto_install'] for p in store.projects()], [False] * 3)
        self.assertTrue(store.save(dict(id=1, auto_install=True))['auto_install'])

    def test_shared_config_alone_is_converted_too(self):
        with closing(sqlite3.connect(self.path)) as db, db:
            for table in ('notes', 'results', 'runs', 'projects'):
                db.execute(f'DELETE FROM {table}')
        self.assertEqual(Store(self.folder).shared()['slots'], [])


class FreshDatabaseTests(unittest.TestCase):
    def test_new_or_empty_database_has_no_legacy_rows_and_no_backup(self):
        for empty_old in (False, True):
            with self.subTest(empty_old=empty_old), TemporaryDirectory() as temp:
                path = Path(temp) / 'mossqa.sqlite3'
                if empty_old:
                    with closing(sqlite3.connect(path)) as db, db:
                        db.executescript(OLD_SCHEMA)
                store = Store(temp)
                self.assertEqual((store.profiles(), store.projects(), store.shared(), store.goal()), ([], [], None, 12))
                self.assertEqual([p.name for p in Path(temp).glob('mossqa-*')], [])
                self.assertEqual(Store(temp).save(dict(package='vn.moss.first'))['id'], 1)


if __name__ == '__main__':
    unittest.main()
