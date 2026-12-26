"""Local QA projects, phone profiles, calendar scheduling and run history. Times are local."""

from fleet import (DEFAULT_BATCH, DEFAULT_GOAL, DEFAULT_STEPS, MAX_BATCH, MAX_GOAL, MUMU, USB_BASE,
                   is_usb, legacy_name, listed, number)
from daily import summarize
import json
import re
import sqlite3
from contextlib import contextmanager
from datetime import date, datetime, timedelta
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlsplit


# Run one statement at a time: executescript would commit the open transaction.
_SCHEMA = """
CREATE TABLE IF NOT EXISTS projects (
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
CREATE TABLE IF NOT EXISTS runs (
    id INTEGER PRIMARY KEY,
    pid INTEGER NOT NULL REFERENCES projects(id),
    started TEXT NOT NULL,
    ended TEXT NOT NULL DEFAULT '',
    source TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'running'
);
CREATE INDEX IF NOT EXISTS runs_by_date ON runs(pid, started);
CREATE TABLE IF NOT EXISTS results (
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
CREATE TABLE IF NOT EXISTS notes (
    id INTEGER PRIMARY KEY,
    pid INTEGER NOT NULL REFERENCES projects(id),
    created TEXT NOT NULL,
    text TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS notes_by_project ON notes(pid, id);
CREATE TABLE IF NOT EXISTS shared_config (
    id INTEGER PRIMARY KEY CHECK(id=1),
    settings TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS profiles (
    id INTEGER PRIMARY KEY,
    kind TEXT NOT NULL CHECK(kind IN ('usb','mumu')),
    serial TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    brand TEXT NOT NULL DEFAULT '',
    model TEXT NOT NULL DEFAULT '',
    android TEXT NOT NULL DEFAULT '',
    first_seen TEXT NOT NULL,
    last_seen TEXT NOT NULL,
    hidden INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
)
"""
_BACKUP = 'mossqa-truoc-khi-dung-may-that'
MAX_PASTE = 100


def _stamp():
    return datetime.now().strftime('%Y-%m-%d %H:%M:%S')


def _package(value):
    """Keep just the Android application ID, discarding any URL parameters."""
    error = 'Nhập mã gói Android hoặc liên kết ứng dụng trên Google Play hợp lệ.'
    if not isinstance(value, str):
        raise ValueError(error)
    value = value.strip()
    if value.lower().startswith('play.google.com/'):
        value = 'https://' + value
    if '://' in value:
        try:
            u = urlsplit(value)
            path = unquote(u.path).rstrip('/')
            play = u.scheme in ('https', 'http') and u.netloc.lower() == 'play.google.com'
            test = re.fullmatch(r'/apps/(?:testing|test)/([^/]+)(?:/\d+)?', path)
            if play and test:
                value = test[1]
            elif (play and path == '/store/apps/details') or (
                u.scheme == 'market' and u.netloc == 'details' and not path
            ):
                values = parse_qs(u.query, keep_blank_values=True).get('id', [])
                value = values[0] if len(values) == 1 else ''
            else:
                value = ''
        except ValueError:
            raise ValueError(error) from None
    if len(value) > 255 or not re.fullmatch(r'[A-Za-z][A-Za-z0-9_]*(\.[A-Za-z][A-Za-z0-9_]*)+', value):
        raise ValueError(error)
    return value


def packages_in(text):
    """Every app in a pasted list, in order and once each. Words around a link in a chat message are ignored."""
    if not isinstance(text, str):
        raise ValueError('Danh sách ứng dụng không hợp lệ.')
    found = {}
    # Chat apps slip invisible characters into copied text.
    for line in re.sub('[\u200b-\u200f\u2060\ufeff]', '', text).splitlines():
        words = re.split(r'[\s,;]+', re.sub(r'^\s*(?:\d+[.)]|[-*•+])\s+', '', line).strip(' \t,;'))
        links = [w for w in words if re.search(r'play\.google\.com/|^market:', w, re.I)]
        for word in links or filter(None, words):
            try:
                found[_package(word.strip('<>()[]"\'').rstrip('.:') if links else word)] = True
            except ValueError:
                raise ValueError(f'Không đọc được dòng “{line.strip()[:80]}”. '
                                 'Mỗi dòng cần một link CH Play hoặc tên gói.') from None
    if not found:
        raise ValueError('Hãy dán ít nhất một link CH Play hoặc tên gói.')
    if len(found) > MAX_PASTE:
        raise ValueError(f'Mỗi lần thêm tối đa {MAX_PASTE} ứng dụng.')
    return list(found)


def _steps(items):
    if not isinstance(items, list) or len(items) > 30:
        raise ValueError('Mỗi kịch bản có tối đa 30 bước.')
    steps = []
    taps = 0
    for i, item in enumerate(items, 1):
        if not isinstance(item, dict):
            raise ValueError(f'Bước {i} không hợp lệ.')
        kind = item.get('type')
        if kind == 'wait':
            seconds = item.get('seconds')
            if type(seconds) not in (int, float) or not 1 <= seconds <= 60:
                raise ValueError(f'Bước {i} cần thời gian chờ từ 1 đến 60 giây.')
            steps.append(dict(type=kind, seconds=seconds))
        elif kind == 'tap':
            x, y = item.get('x'), item.get('y')
            if not all(type(v) in (int, float) and 0 <= v <= 100 for v in (x, y)):
                raise ValueError(f'Tọa độ ở bước {i} phải nằm trong khoảng 0 đến 100%.')
            steps.append(dict(type=kind, x=x, y=y))
        elif kind == 'assert':
            text = item.get('text')
            if not isinstance(text, str) or not 1 <= len(text.strip()) <= 120:
                raise ValueError(f'Bước {i} cần nội dung kiểm tra từ 1 đến 120 ký tự.')
            steps.append(dict(type=kind, text=text.strip()))
        elif kind == 'random':
            count = item.get('count')
            if type(count) is not int or not 1 <= count <= 100:
                raise ValueError(f'Bước {i} cần số lần bấm từ 1 đến 100.')
            taps += count
            if taps > 200:
                raise ValueError('Mỗi kịch bản bấm ngẫu nhiên tối đa 200 lần.')
            steps.append(dict(type=kind, count=count))
        else:
            raise ValueError(f'Loại thao tác ở bước {i} không được hỗ trợ.')
    return steps


def _batch(value):
    if type(value) is not int or not 1 <= value <= MAX_BATCH:
        raise ValueError(f'Số máy chạy cùng lúc phải từ 1 đến {MAX_BATCH}.')
    return value


def _slots(value):
    """An empty list means every phone that is plugged in when the run starts."""
    if not isinstance(value, list) or not all(is_usb(n) for n in value) or len(set(value)) != len(value):
        raise ValueError('Danh sách máy không hợp lệ. Hãy chọn lại máy, mỗi máy chỉ chọn một lần.')
    return sorted(value)


def validate_shared(data):
    """Only device options and test steps may be shared, never a project's identity or schedule."""
    if not isinstance(data, dict) or set(data) != {'slots','batch','steps','auto_install','close'}:
        raise ValueError('Cấu hình chung thiếu thông tin hoặc có trường không hợp lệ.')
    if type(data['close']) is not bool or type(data['auto_install']) is not bool:
        raise ValueError('Thiết lập bật hoặc tắt không hợp lệ.')
    return dict(slots=_slots(data['slots']), batch=_batch(data['batch']), steps=_steps(data['steps']),
                auto_install=data['auto_install'], close=data['close'])


def _params(data):
    package = _package(data.get('package'))
    name = data.get('name', package)
    if not isinstance(name, str) or not name.strip():
        raise ValueError('Nhập tên dự án.')
    start = data.get('start', date.today().isoformat())
    try:
        if date.fromisoformat(start).isoformat() != start:
            raise ValueError
    except (ValueError, TypeError):
        raise ValueError('Ngày bắt đầu không hợp lệ. Dùng định dạng YYYY-MM-DD.') from None
    when = data.get('time', '09:00')
    if not isinstance(when, str) or not re.fullmatch(r'(?:[01][0-9]|2[0-3]):[0-5][0-9]', when):
        raise ValueError('Giờ chạy không hợp lệ. Dùng định dạng HH:MM.')
    slots = _slots(data.get('slots', []))
    batch = _batch(data.get('batch', DEFAULT_BATCH))
    enabled = data.get('enabled', False)
    close = data.get('close', True)
    auto_install = data.get('auto_install', False)
    archived = data.get('archived', False)
    if not all(isinstance(v, bool) for v in (enabled, close, auto_install, archived)):
        raise ValueError('Thiết lập bật hoặc tắt không hợp lệ.')
    return dict(name=name.strip(), package=package, start=start, time=when,
                enabled=enabled and not archived, batch=batch, close=close,
                slots=json.dumps(slots), steps=json.dumps(_steps(data.get('steps', DEFAULT_STEPS))),
                archived=archived, auto_install=auto_install)


def _decode(row):
    if row is None:
        raise ValueError('Không tìm thấy dự án.')
    obj = dict(row)
    for key in ('enabled', 'close', 'archived', 'auto_install'):
        obj[key] = bool(obj[key])
    for key in ('slots', 'steps'):
        obj[key] = json.loads(obj[key])
    return obj


def _phone_steps(steps):
    """Timed taps aimed at one fixed emulator screen. Only a scenario that checks a text is worth keeping."""
    return steps if any(step['type'] == 'assert' for step in steps) else DEFAULT_STEPS


def _profile(row):
    if row is None:
        raise ValueError('Không tìm thấy hồ sơ máy.')
    return dict(row, hidden=bool(row['hidden']))


class Store:
    """Use one short-lived connection per call, safe for concurrent worker threads."""

    def __init__(self, folder: Path):
        self.folder = Path(folder)
        self.folder.mkdir(parents=True, exist_ok=True)
        self.path = self.folder / 'mossqa.sqlite3'
        with self._db() as db:
            # The journal mode cannot change inside the transaction opened by _db.
            db.executescript('PRAGMA journal_mode=WAL')
        # Everything else is one transaction, so a crash leaves the old database as it was.
        with self._db(write=True) as db:
            self._upgrade(db)

    def _upgrade(self, db):
        """Create the tables, or move a database of the MuMu version to real phones, once."""
        tables = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if 'settings' in tables and db.execute("SELECT 1 FROM settings WHERE key='schema'").fetchone():
            return
        legacy = any(name in tables and db.execute(f'SELECT 1 FROM {name} LIMIT 1').fetchone()
                     for name in ('projects', 'runs', 'shared_config'))
        if legacy:
            try:
                self._backup()
            except (OSError, sqlite3.Error) as exc:
                raise RuntimeError('Không sao lưu được dữ liệu cũ nên chưa nâng cấp. Dữ liệu vẫn còn nguyên. '
                                   'Kiểm tra dung lượng ổ đĩa rồi mở lại Moss QA.') from exc
        for statement in _SCHEMA.split(';'):
            db.execute(statement)
        if 'auto_install' not in {r['name'] for r in db.execute('PRAGMA table_info(projects)')}:
            db.execute('''ALTER TABLE projects ADD COLUMN auto_install
                          INTEGER NOT NULL DEFAULT 0 CHECK(auto_install IN (0,1))''')
        if legacy:
            self._leave_mumu(db)
        db.executemany('INSERT OR REPLACE INTO settings(key, value) VALUES(?, ?)',
                       [('schema', '2'), ('goal', str(DEFAULT_GOAL))])

    def _backup(self):
        """Keep a full copy that the MuMu version can still open."""
        target = self.folder / f'{_BACKUP}.sqlite3'
        n = 1
        while target.exists():
            n += 1
            target = self.folder / f'{_BACKUP}-{n}.sqlite3'
        part = target.with_suffix('.tmp')
        part.unlink(missing_ok=True)
        # SQLite refuses to copy from the connection that holds the write lock.
        source = sqlite3.connect(self.path, timeout=15)
        copy = sqlite3.connect(part)
        try:
            source.backup(copy)
        finally:
            copy.close()
            source.close()
        part.rename(target)

    @staticmethod
    def _leave_mumu(db):
        """Keep the emulators as read-only history. Runs, results and notes are not touched."""
        now = _stamp()
        seen = {r['slot']: r for r in db.execute('''
            SELECT x.slot, min(r.started) AS first, max(r.started) AS last
            FROM results x JOIN runs r ON r.id=x.run_id GROUP BY x.slot''')}
        for n in MUMU:
            row = seen.get(n, dict(first=now, last=now))
            db.execute('''INSERT OR IGNORE INTO profiles(id, kind, serial, name, first_seen, last_seen, hidden)
                          VALUES(?, 'mumu', ?, ?, ?, ?, 1)''',
                       (n, f'mumu-{n:02}', legacy_name(n), row['first'], row['last']))
        for row in db.execute('SELECT id, steps FROM projects').fetchall():
            db.execute("UPDATE projects SET slots='[]', batch=?, steps=? WHERE id=?",
                       (DEFAULT_BATCH, json.dumps(_phone_steps(json.loads(row['steps']))), row['id']))
        for row in db.execute('SELECT id, settings FROM shared_config').fetchall():
            old = json.loads(row['settings'])
            new = dict(old, slots=[], batch=DEFAULT_BATCH, steps=_phone_steps(old['steps']))
            db.execute('UPDATE shared_config SET settings=? WHERE id=?',
                       (json.dumps(new, ensure_ascii=False), row['id']))

    @contextmanager
    def _db(self, write=False):
        db = sqlite3.connect(self.path, timeout=15)
        db.row_factory = sqlite3.Row
        try:
            db.execute('PRAGMA foreign_keys=ON')
            with db:
                db.execute('BEGIN IMMEDIATE' if write else 'BEGIN')
                yield db
        finally:
            db.close()

    @staticmethod
    def _project(db, pid):
        return _decode(db.execute('SELECT * FROM projects WHERE id=?', (pid,)).fetchone())

    def project(self, pid):
        with self._db() as db:
            return self._project(db, pid)

    def projects(self):
        with self._db() as db:
            return [_decode(r) for r in db.execute('SELECT * FROM projects ORDER BY archived, id DESC')]

    def shared(self):
        with self._db() as db:
            row = db.execute('SELECT settings FROM shared_config WHERE id=1').fetchone()
        return validate_shared(json.loads(row[0])) if row else None

    def save_shared(self, data):
        settings = validate_shared(data)
        with self._db(write=True) as db:
            db.execute('INSERT OR REPLACE INTO shared_config(id, settings) VALUES(1, ?)',
                       (json.dumps(settings, ensure_ascii=False),))
        return settings

    @staticmethod
    def _goal(db):
        return int(db.execute("SELECT value FROM settings WHERE key='goal'").fetchone()[0])

    def goal(self):
        with self._db() as db:
            return self._goal(db)

    def save_goal(self, value):
        if type(value) is not int or not 1 <= value <= MAX_GOAL:
            raise ValueError(f'Mục tiêu mỗi ngày phải từ 1 đến {MAX_GOAL} máy.')
        with self._db(write=True) as db:
            db.execute("UPDATE settings SET value=? WHERE key='goal'", (str(value),))
        return value

    def profiles(self):
        with self._db() as db:
            return [_profile(r) for r in db.execute('SELECT * FROM profiles ORDER BY id')]

    @staticmethod
    def _sync_plan(db, rows, now):
        """Compare the phones on the cable with their profiles. Reads only."""
        known = {r['serial']: _profile(r) for r in db.execute("SELECT * FROM profiles WHERE kind='usb'")}
        new, changed = [], []
        for row in rows:
            old = known.get(row['serial'])
            if old is None:
                new.append(row)
                continue
            # A property that could not be read this time must not erase the known one.
            info = {key: row.get(key) or old[key] for key in ('brand', 'model', 'android')}
            if now[:16] != old['last_seen'][:16] or any(old[key] != info[key] for key in info):
                old.update(info, last_seen=now)
                changed.append(old)
        return known, new, changed

    def sync_profiles(self, rows):
        """Give each authorised phone its own profile, keyed by serial.

        Called every few seconds beside running tests, so take the write lock
        only when a phone is new, changed, or not yet seen in this minute.
        """
        rows = list({row['serial']: row for row in rows}.values())
        if not rows:
            return {}
        now = _stamp()
        with self._db() as db:
            known, new, changed = self._sync_plan(db, rows, now)
        if new or changed:
            with self._db(write=True) as db:
                known, new, changed = self._sync_plan(db, rows, now)
                db.executemany('''UPDATE profiles SET brand=:brand, model=:model, android=:android,
                                  last_seen=:last_seen WHERE id=:id''', changed)
                names = {p['name'].casefold() for p in known.values()}
                # Profiles are only ever hidden, never deleted, so a number is never reused.
                last = max((p['id'] for p in known.values()), default=USB_BASE)
                for n, row in enumerate(new, last + 1):
                    base = ' '.join((row.get('label') or '').split())[:50] or f'Máy {number(n)}'
                    name, copy = base, 1
                    while name.casefold() in names:
                        copy += 1
                        name = f'{base} ({copy})'
                    names.add(name.casefold())
                    p = dict(id=n, kind='usb', serial=row['serial'], name=name, brand=row.get('brand') or '',
                             model=row.get('model') or '', android=row.get('android') or '',
                             first_seen=now, last_seen=now, hidden=False)
                    db.execute('''INSERT INTO profiles
                        (id, kind, serial, name, brand, model, android, first_seen, last_seen, hidden)
                        VALUES(:id,:kind,:serial,:name,:brand,:model,:android,:first_seen,:last_seen,:hidden)''', p)
                    known[p['serial']] = p
        return {row['serial']: known[row['serial']] for row in rows}

    @staticmethod
    def _change_profile(db, pid, column, value):
        if not db.execute(f"UPDATE profiles SET {column}=? WHERE id=? AND kind='usb'", (value, pid)).rowcount:
            raise ValueError('Không tìm thấy hồ sơ máy.')
        return _profile(db.execute('SELECT * FROM profiles WHERE id=?', (pid,)).fetchone())

    def rename_profile(self, pid, name):
        name = ' '.join(name.split()) if isinstance(name, str) else ''
        if not 1 <= len(name) <= 60:
            raise ValueError('Tên máy cần từ 1 đến 60 ký tự.')
        with self._db(write=True) as db:
            # Reports identify a machine by its name alone, the hidden and the MuMu ones included.
            if any(r['name'].casefold() == name.casefold()
                   for r in db.execute('SELECT name FROM profiles WHERE id<>?', (pid,))):
                raise ValueError('Tên này đã dùng cho máy khác, kể cả máy đang ẩn. Hãy đặt tên khác.')
            return self._change_profile(db, pid, 'name', name)

    def set_hidden(self, pid, hidden):
        if not isinstance(hidden, bool):
            raise ValueError('Trạng thái ẩn không hợp lệ.')
        with self._db(write=True) as db:
            if hidden:
                self._unselect(db, pid)
            return self._change_profile(db, pid, 'hidden', hidden)

    @staticmethod
    def _unselect(db, pid):
        """Take a phone out of every list that names it.

        An empty list would mean every phone, so the last one of a list has to stay.
        """
        visible = {r['id'] for r in db.execute("SELECT id FROM profiles WHERE kind='usb' AND hidden=0")} - {pid}
        only = []
        for row in db.execute('SELECT id, settings FROM shared_config').fetchall():
            settings = json.loads(row['settings'])
            if pid in settings['slots']:
                rest = [n for n in settings['slots'] if n in visible]
                if rest:
                    db.execute('UPDATE shared_config SET settings=? WHERE id=?',
                               (json.dumps(dict(settings, slots=rest), ensure_ascii=False), row['id']))
                else:
                    only.append('Cấu hình chung')
        for row in db.execute('SELECT id, name, slots, archived FROM projects ORDER BY id').fetchall():
            slots = json.loads(row['slots'])
            if pid in slots:
                rest = [n for n in slots if n in visible]
                if rest:
                    db.execute('UPDATE projects SET slots=? WHERE id=?', (json.dumps(rest), row['id']))
                elif not row['archived']:
                    only.append(row['name'])
        if only:
            raise ValueError(f"Máy này là máy duy nhất được chọn cho {listed(only, 'app')}. "
                             'Đổi máy trong Cấu hình trước khi ẩn.')

    def profile_detail(self, pid, day):
        """One machine across all apps. An app counts as failed on a day when no result there is a pass."""
        end = date.fromisoformat(day)
        days = {}
        for back in range(13, -1, -1):
            key = (end - timedelta(days=back)).isoformat()
            days[key] = dict(day=key, passed=0, failed=0, tested=0)
        with self._db() as db:
            profile = _profile(db.execute('SELECT * FROM profiles WHERE id=?', (pid,)).fetchone())
            for row in db.execute('''
                SELECT substr(r.started,1,10) AS day, max(x.status='pass') AS passed
                FROM results x JOIN runs r ON r.id=x.run_id
                WHERE x.slot=? AND r.started>=? AND r.started<?
                GROUP BY 1, r.pid''', (pid, min(days), (end + timedelta(days=1)).isoformat())):
                item = days[row['day']]
                item['passed' if row['passed'] else 'failed'] += 1
                item['tested'] += 1
            results = [dict(r) for r in db.execute('''
                SELECT r.id AS run, r.pid, p.name AS app, p.package, r.started, r.source,
                       x.status, x.message, x.version, x.seconds, x.screenshot, x.log
                FROM results x JOIN runs r ON r.id=x.run_id JOIN projects p ON p.id=r.pid
                WHERE x.slot=? ORDER BY r.id DESC LIMIT 60''', (pid,))]
        return dict(profile=profile, days=list(days.values()), results=results)

    def today(self, day):
        """Read a single day's device results for all active apps in one snapshot."""
        tomorrow = (date.fromisoformat(day) + timedelta(days=1)).isoformat()
        with self._db() as db:
            goal = self._goal(db)
            apps = {str(r[0]): {} for r in db.execute('SELECT id FROM projects WHERE archived=0')}
            for row in db.execute('''
                SELECT r.pid, r.id, r.status AS run_status, x.slot, x.status, x.message
                FROM runs r JOIN projects p ON p.id=r.pid LEFT JOIN results x ON r.id=x.run_id
                WHERE p.archived=0 AND r.started>=? AND r.started<?
                ORDER BY r.id,x.slot''', (day, tomorrow)):
                runs = apps[str(row['pid'])]
                rid = row['id']
                if rid not in runs:
                    runs[rid] = dict(id=rid,status=row['run_status'],results=[])
                if row['slot'] is not None:
                    runs[rid]['results'].append(dict(slot=row['slot'],status=row['status'],message=row['message']))
        return {pid: summarize(runs.values(), goal) for pid,runs in apps.items()}

    def start_many(self, pids, source, day):
        """Reserve every app atomically with the same local start time, even near midnight."""
        if (source not in ('all','retry') or not pids or
                any(type(n) is not int for n in pids) or len(pids)!=len(set(pids))):
            raise ValueError('Chọn ít nhất một ứng dụng, mỗi ứng dụng chỉ chọn một lần.')
        with self._db(write=True) as db:
            now = _stamp()
            if now[:10] != day:
                raise ValueError('Đã sang ngày mới. Hãy mở lại danh sách để kiểm tra trước khi chạy.')
            if db.execute("SELECT 1 FROM runs WHERE status='running'").fetchone():
                raise ValueError('Vẫn còn lượt kiểm thử đang chạy.')
            ids = {}
            for pid in pids:
                if self._project(db, pid)['archived']:
                    raise ValueError('Ứng dụng đã được lưu trữ.')
                ids[pid] = db.execute('INSERT INTO runs(pid,started,source) VALUES (?,?,?)',
                                      (pid, now, source)).lastrowid
        return ids

    def save(self, data):
        if not isinstance(data, dict):
            raise ValueError('Thông tin dự án không hợp lệ.')
        pid = data.get('id')
        with self._db(write=True) as db:
            old = self._project(db, pid) if pid else {}
            p = _params({**old, **data})
            if db.execute('SELECT 1 FROM projects WHERE package=? AND id<>?',
                          (p['package'], pid or 0)).fetchone():
                raise ValueError('Mã gói này đã có trong một dự án. Hãy kiểm tra cả mục lưu trữ.')
            if pid:
                db.execute('''UPDATE projects SET name=:name, package=:package, start=:start,
                           time=:time, enabled=:enabled, batch=:batch, "close"=:close, slots=:slots,
                           steps=:steps, archived=:archived, auto_install=:auto_install
                           WHERE id=:id''', dict(p, id=pid))
            else:
                pid = self._insert(db, p)
            return self._project(db, pid)

    @staticmethod
    def _insert(db, p):
        return db.execute('''INSERT INTO projects
            (name, package, start, time, enabled, batch, "close", slots, steps, archived, auto_install)
            VALUES (:name,:package,:start,:time,:enabled,:batch,:close,:slots,:steps,:archived,:auto_install)''', p).lastrowid

    def save_many(self, packages, data):
        """Add every new app with the same settings, all or none. Apps already here are left as they are."""
        added, known, archived = [], [], []
        with self._db(write=True) as db:
            for package in packages:
                row = db.execute('SELECT archived FROM projects WHERE package=?', (package,)).fetchone()
                if row:
                    (archived if row[0] else known).append(package)
                else:
                    added.append(self._insert(db, _params(dict(data, package=package, name=package, archived=False))))
        return dict(added=added, known=known, archived=archived)

    def set_archived(self, pid, archived):
        if not isinstance(archived, bool):
            raise ValueError('Trạng thái lưu trữ không hợp lệ.')
        self.save(dict(id=pid, archived=archived))

    def due(self, now: datetime):
        """Calendar days 1 through 14. No catch-up for missed days or running projects."""
        day = now.date()
        with self._db() as db:
            return [r[0] for r in db.execute('''
                SELECT id FROM projects p
                WHERE enabled=1 AND archived=0 AND start BETWEEN ? AND ? AND time<=?
                  AND NOT EXISTS (
                    SELECT 1 FROM runs r WHERE r.pid=p.id
                    AND (r.status='running' OR (r.started>=? AND r.started<?))
                  ) ORDER BY time,id
            ''', ((day-timedelta(days=13)).isoformat(), day.isoformat(), now.strftime('%H:%M'),
                  day.isoformat(), (day+timedelta(days=1)).isoformat()))]

    def recover(self):
        with self._db(write=True) as db:
            return db.execute("UPDATE runs SET status='interrupted', ended=? WHERE status='running'",
                              (_stamp(),)).rowcount

    def start_run(self, pid, source):
        with self._db(write=True) as db:
            if self._project(db, pid)['archived']:
                raise ValueError('Hãy khôi phục dự án trước khi chạy.')
            if db.execute("SELECT 1 FROM runs WHERE pid=? AND status='running'", (pid,)).fetchone():
                raise ValueError('Dự án này đang chạy.')
            return db.execute('INSERT INTO runs(pid,started,source) VALUES (?,?,?)',
                              (pid, _stamp(), source)).lastrowid

    def add_result(self, run_id, slot, result):
        if not is_usb(slot):
            raise ValueError('Máy thử nghiệm không hợp lệ.')
        if result.get('status') not in ('pass', 'fail', 'skip', 'cancel'):
            raise ValueError('Kết quả thử nghiệm không hợp lệ.')
        with self._db(write=True) as db:
            if not db.execute("SELECT 1 FROM runs WHERE id=? AND status='running'", (run_id,)).fetchone():
                raise ValueError('Lượt thử nghiệm không còn chạy.')
            if not db.execute('SELECT 1 FROM profiles WHERE id=?', (slot,)).fetchone():
                raise ValueError('Máy thử nghiệm chưa có hồ sơ.')
            db.execute('''INSERT OR REPLACE INTO results
                (run_id, slot, status, message, version, seconds, screenshot, log)
                VALUES (?,?,?,?,?,?,?,?)''',
                (run_id, slot, result['status'], result.get('message') or '', result.get('version') or '',
                 float(result.get('seconds') or 0), str(result.get('screenshot') or ''), str(result.get('log') or '')))

    def end_run(self, run_id, status):
        if not status or status == 'running':
            raise ValueError('Trạng thái kết thúc không hợp lệ.')
        with self._db(write=True) as db:
            db.execute("UPDATE runs SET status=?, ended=? WHERE id=? AND status='running'",
                       (status, _stamp(), run_id))

    def history(self, pid):
        with self._db() as db:
            runs = {r['id']: dict(r, results=[]) for r in db.execute('''
                SELECT id,started,ended,source,status FROM runs WHERE pid=? ORDER BY id DESC
            ''', (pid,))}
            for row in db.execute('''SELECT x.* FROM results x JOIN runs r ON r.id=x.run_id
                                     WHERE r.pid=? ORDER BY x.run_id DESC, x.slot''', (pid,)):
                item = dict(row)
                runs[item.pop('run_id')]['results'].append(item)
            return list(runs.values())

    def add_note(self, pid, text):
        if not isinstance(text, str) or not text.strip():
            raise ValueError('Nhập nội dung ghi chú.')
        with self._db(write=True) as db:
            self._project(db, pid)
            db.execute('INSERT INTO notes(pid,created,text) VALUES(?,?,?)', (pid, _stamp(), text.strip()))

    def notes(self, pid):
        with self._db() as db:
            return [dict(r) for r in db.execute(
                'SELECT created,text FROM notes WHERE pid=? ORDER BY id DESC', (pid,))]
