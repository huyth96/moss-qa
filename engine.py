"""Desktop application coordinator. One active run, bounded device workers."""
from concurrent.futures import ThreadPoolExecutor, as_completed
from contextlib import nullcontext
import base64
from datetime import date, datetime
from pathlib import Path
import copy
import logging
import os
import subprocess
import threading
import time

from daily import by_day
import devices
from fleet import is_usb, listed, number
from db import Store, _batch, _package, _slots, packages_in, validate_shared
from reports import export_report
import bug_report

logger = logging.getLogger('mossqa')
_FROM_PROJECT = object()
# A daily run takes the phones that are ready when it starts and uses up the day. So it waits until
# no phone has joined for this many seconds, or the first one plugged in would run alone.
SETTLE = 60
# A phone away for longer counts as joining again. This also covers a night and a sleeping PC.
FORGET = 120
# The idle scan repeats every 10 seconds. An older one says nothing about the cables now.
FRESH = 12


def final_status(outcomes):
    if 'fail' in outcomes:
        return 'fail'
    if 'cancel' in outcomes:
        return 'cancel'
    if not outcomes or 'skip' in outcomes:
        return 'skip'
    return 'pass'


def _problem(phone):
    """Why this phone cannot be used right now, or '' when it can."""
    if phone['ready']:
        return ''
    if phone['state'] == 'unknown':
        return 'Chưa đọc được trạng thái máy. Quét lại rồi thử lại.'
    return phone['error'] or ('Máy chưa sẵn sàng. Đợi máy khởi động xong rồi thử lại.' if phone['online']
                              else 'Máy chưa cắm USB.')


def _machine(phone):
    return {key: phone[key] for key in ('slot', 'serial', 'name')}


class Coordinator:
    def __init__(self, folder, schedule=True):
        self.folder = Path(folder).resolve()
        self.store = Store(self.folder)
        self.store.recover()
        self.lock = threading.RLock()
        self.exit = threading.Event()
        self.cancel = threading.Event()
        self.activity = None
        self.revision = 0
        self.last = ''
        self.scanning = False
        self.scanned = False
        self.plugged = None
        self.devices = []
        self.connection = ''
        self.waiting = []
        self.checked = self.grown = 0
        self.seen = {}
        self.live = set()
        self.worker = None
        self._arrange()
        self.refresh()
        if schedule:
            threading.Thread(target=self._timer, name='daily', daemon=True).start()

    def refresh(self):
        def scan():
            rows, problem = None, ''
            try:
                rows = devices.scan()
                # Until it is unlocked and booted a phone cannot tell its name, so it gets no profile yet.
                self.store.sync_profiles([row for row in rows if row['ready']])
            except Exception as exc:
                problem = (str(exc)[:300] if isinstance(exc, RuntimeError) else
                           'Không đọc được danh sách điện thoại. Rút cáp, cắm lại rồi bấm Quét lại.')
                # The scan repeats every few seconds, one entry per kind of failure is enough.
                if problem != self.connection:
                    logger.exception('Phone scan failed')
            with self.lock:
                try:
                    self.connection = problem
                    self.plugged = None if problem else {row['serial']: row for row in rows}
                    self.scanned = self.scanned or not problem
                    self._arrange()
                    self._watch()
                finally:
                    self.scanning = False

        with self.lock:
            if self.scanning or self.exit.is_set():
                return
            self.scanning = True
            threading.Thread(target=scan, name='detect', daemon=True).start()

    def _arrange(self):
        """Merge the last scan with the profiles. Phones not authorised yet have no slot."""
        # Before the first scan and after a failed one nothing is known, so no phone counts as ready.
        absent = dict(state='unknown' if self.plugged is None else '', ready=False, error='')
        plugged = dict(self.plugged or {})
        rows = []
        for p in self.store.profiles():
            if p['kind'] != 'usb':
                continue
            found = plugged.pop(p['serial'], None)
            if p['hidden']:
                continue
            seen = found or absent
            rows.append(dict(slot=p['id'], no=number(p['id']), online=found is not None,
                             **{key: p[key] for key in ('serial', 'name', 'brand', 'model', 'android')},
                             **{key: seen[key] for key in ('state', 'ready', 'error')}))
        for row in plugged.values():
            rows.append(dict(slot=None, no='', serial=row['serial'], name=row['label'] or 'Điện thoại mới',
                             online=True, ready=False,
                             **{key: row[key] for key in ('brand', 'model', 'android', 'state', 'error')}))
        self.devices = rows

    def _watch(self):
        """Note when a phone last joined the ones that are ready."""
        # On Windows this clock keeps counting while the PC sleeps.
        now = self.checked = time.monotonic()
        ready = [d['slot'] for d in self.devices if d['ready']]
        if not ready and self.plugged is not None:  # a failed scan says nothing about the phones
            self.seen = {}
        # A phone with a loose cable comes back within seconds and must not hold the schedule.
        if any(n not in self.seen or now - self.seen[n] > FORGET for n in ready):
            self.grown = now
        self.seen.update(dict.fromkeys(ready, now))

    def _timer(self):
        ticks = 0
        while not self.exit.wait(5):
            try:
                ticks += 1
                if ticks % (3 if self.activity else 2) == 0:
                    self.refresh()
                self.tick(datetime.now())
            except Exception:
                logger.exception('Scheduler error')
                self.last = 'Lỗi đọc lịch chạy. Vui lòng kiểm tra lại cấu hình.'
                self.exit.wait(15)

    def tick(self, now):
        with self.lock:
            clock = time.monotonic()
            if (self.activity or self.exit.is_set() or self.live or not self.scanned
                    or clock - self.checked > FRESH):
                return
            waiting = {}
            for pid in self.store.due(now):
                p = self.store.project(pid)
                phones = self._phones(p['slots'])
                complete = p['slots'] and all(d['ready'] for d in phones.values())
                if phones and (complete or clock - self.grown >= SETTLE):
                    self.start(pid, 'schedule')
                    return
                # A run without a phone would use up the day, so the app stays due.
                if phones:
                    reason = 'Đang đợi cắm thêm máy. Lịch sẽ tự chạy khoảng 1 phút sau khi máy cuối cùng sẵn sàng.'
                elif p['slots']:
                    reason = self._unready(p['slots']) + ' Cắm máy đó hoặc chọn máy khác trong Cấu hình.'
                else:
                    reason = (self._unready([]) + ' Cắm đủ các máy cần thử, '
                              'lịch sẽ tự chạy khoảng 1 phút sau khi máy cuối cùng sẵn sàng.')
                waiting.setdefault(reason, []).append(p['name'])
            self.waiting = [dict(apps=listed(names, 'app'), reason=reason) for reason, names in waiting.items()]

    def _phones(self, chosen):
        """Phones of one run by slot. [] means every ready phone. Empty when none is ready."""
        chosen = _slots(chosen)
        phones = {d['slot']: d for d in self.devices
                  if d['slot'] and (d['slot'] in chosen if chosen else d['ready'])}
        return phones if any(d['ready'] for d in phones.values()) else {}

    def _unready(self, chosen):
        """Why a choice of phones cannot run now. [] means every phone."""
        if not chosen:
            return 'Chưa có điện thoại nào sẵn sàng.'
        names = {p['id']: p['name'] + (' (đang ẩn)' if p['hidden'] else '') for p in self.store.profiles()}
        return f"Máy đã chọn chưa sẵn sàng: {listed([names.get(n, f'Máy {number(n)}') for n in chosen], 'máy')}."

    def _no_phone(self, chosen):
        return ValueError(self._unready(chosen) + (' Cắm máy đó hoặc chọn máy khác.' if chosen else
                                                   ' Cắm máy, bật gỡ lỗi USB rồi thử lại.'))

    def _notify(self, slot, text):
        with self.lock:
            if self.activity:
                self.activity['steps'][str(slot)] = str(text)[:500]

    def _one(self, project, phone, folder, prefix=''):
        if self.cancel.is_set():
            return dict(status='cancel', message='Đã dừng trước khi thử ứng dụng.')
        if not phone['ready']:
            return dict(status='skip', message=_problem(phone))

        def emit(text):
            self._notify(phone['slot'], prefix + str(text))

        emit('Đang kết nối…')
        try:
            result = devices.run_device(_machine(phone), project['package'], project['steps'],
                folder / f"may-{phone['no']}", self.cancel, emit,
                close=project['close'], auto_install=project['auto_install'])
            if result.get('status') not in ('pass', 'fail', 'skip', 'cancel'):
                raise ValueError('Kết quả không hợp lệ.')
            return result
        except Exception as exc:
            logger.exception('Run failed on %d', phone['slot'])
            return dict(status='fail', message=str(exc)[:240] or 'Không kết nối được với thiết bị.')

    def _run(self, project, phones, rid):
        status = 'fail'
        results = []
        try:
            folder = self.folder / 'runs' / str(rid)
            folder.mkdir(parents=True, exist_ok=True)
            with ThreadPoolExecutor(max_workers=project['batch']) as pool:
                slots = project['slots']
                # Each group exits fully before the next starts.
                for offset in range(0, len(slots), project['batch']):
                    group = slots[offset:offset+project['batch']]
                    for n in group:
                        (folder / f"may-{phones[n]['no']}").mkdir(exist_ok=True)
                    tasks = {pool.submit(self._one, project, phones[n], folder): n for n in group}
                    for task in as_completed(tasks):
                        n = tasks[task]
                        res = task.result()
                        self.store.add_result(rid, n, res)
                        results.append(res['status'])
                        with self.lock:
                            self.activity['done'][str(n)] = res['status']
                            self.activity['steps'][str(n)] = res.get('message','')
                            self.revision += 1
                    self.refresh()
            status = final_status(results)
        except Exception:
            logger.exception('Could not finalize run')
        finally:
            with self.lock:
                try:
                    self.store.end_run(rid, status)
                finally:
                    self.activity = None
                    self.revision += 1
                    self.last = ('Đã dừng' if status == 'cancel' else 'Đã kết thúc') + f" · {project['name']} · {results.count('pass')}/{len(project['slots'])} máy đạt."
            self.refresh()

    def start(self, pid, source='manual', subset=_FROM_PROJECT, batch=_FROM_PROJECT):
        with self.lock:
            self._idle()
            p = self.store.project(pid)
            if p['archived']:
                raise ValueError('Hãy khôi phục ứng dụng trước khi chạy.')
            limit = _batch(p['batch'] if batch is _FROM_PROJECT else batch)
            devices.validate_package(p['package'])
            devices.validate_steps(p['steps'])
            chosen = p['slots'] if subset is _FROM_PROJECT else subset
            phones = self._phones(chosen)
            if not phones:
                raise self._no_phone(chosen)
            # Only modify the run's local copy, leaving the saved schedule intact.
            p['slots'] = sorted(phones)
            p['batch'] = min(limit, len(phones))
            rid = self.store.start_run(pid, source)
            self.cancel.clear()
            self.last, self.waiting = '', []
            self.activity = dict(pid=pid, name=p['name'], run=rid, source=source, slots=p['slots'], batch=p['batch'],
                steps={str(i):'Chờ đến lượt' for i in p['slots']}, done={}, cancelling=False)
            self.revision += 1
            self.worker = threading.Thread(target=self._run, args=(p, phones, rid), name='qa-run', daemon=False)
            self.worker.start()
            return rid

    def start_many(self, request):
        """Resolve eligible pairs again at start; never trust a stale UI preview."""
        with self.lock:
            self._idle()
            if not isinstance(request, dict):
                raise ValueError('Yêu cầu kiểm thử không hợp lệ.')
            day, mode, ids = (request.get(key) for key in ('day', 'mode', 'pids'))
            if day != date.today().isoformat():
                raise ValueError('Đã sang ngày mới. Hãy mở lại danh sách để kiểm tra số máy cần chạy.')
            if mode not in ('all', 'pending', 'retry'):
                raise ValueError('Chọn chế độ chạy nhiều ứng dụng.')
            if (not isinstance(ids, list) or not ids or any(type(pid) is not int for pid in ids)
                    or len(set(ids)) != len(ids)):
                raise ValueError('Chọn ít nhất một ứng dụng, mỗi ứng dụng chỉ chọn một lần.')
            config = validate_shared(request.get('config'))
            devices.validate_steps(config['steps'])
            available = {p['id']: p for p in self.store.projects() if not p['archived']}
            if not all(pid in available for pid in ids):
                raise ValueError('Có ứng dụng không tồn tại hoặc đã lưu trữ. Hãy chọn lại.')
            phones = self._phones(config['slots'])
            today = self.store.today(day)
            retryable = {'fail', 'skip', 'cancel', 'unknown'}
            eligible = retryable if mode == 'retry' else retryable | {'blank'}
            projects = {}
            for pid in ids:
                p = available[pid]
                devices.validate_package(p['package'])
                cells = today[str(pid)]['slots']
                targets = [n for n in sorted(phones)
                           if mode == 'all' or cells.get(str(n), {'status': 'blank'})['status'] in eligible]
                # An app that could only be skipped keeps its day free for a real run.
                if any(phones[n]['ready'] for n in targets):
                    # A temporary plan, independent of each app's saved schedule.
                    projects[pid] = dict(p, slots=targets, steps=config['steps'],
                                         auto_install=config['auto_install'], close=config['close'])
            if not phones:
                raise self._no_phone(config['slots'])
            if not projects:
                raise ValueError('Không còn máy nào cần chạy trong lựa chọn này.')
            slots = sorted({n for p in projects.values() for n in p['slots']})
            batch = min(config['batch'], len(slots))
            source = 'retry' if mode == 'retry' else 'all'
            runs = self.store.start_many(list(projects), source, day)
            first = next(iter(projects))
            self.cancel.clear()
            self.last, self.waiting = '', []
            label = 'Chạy bù' if mode == 'retry' else 'Chạy chung'
            self.activity = dict(
                pid=first, run=runs[first], source=source, mode=mode, many=True, day=day,
                name=f'{label} · {len(projects)} ứng dụng', pids=list(projects), slots=slots, batch=batch,
                steps={str(n): 'Chờ đến lượt' for n in slots}, done={}, cancelling=False,
                targets={str(pid): p['slots'] for pid, p in projects.items()},
                finished={str(pid): [] for pid in projects},
                total=sum(len(p['slots']) for p in projects.values()), completed=0)
            self.revision += 1
            self.worker = threading.Thread(target=self._run_many, args=(projects, phones, runs),
                                           name='qa-many', daemon=False)
            try:
                self.worker.start()
            except Exception:
                self.worker = None
                self._finish_many(runs, {pid: [] for pid in projects}, [])
                raise
            return runs[first]

    def _run_many(self, projects, phones, runs):
        """One worker per device, sequential apps per worker, one run ID per app."""
        slots, batch = self.activity['slots'], self.activity['batch']
        outcomes = {pid: [] for pid in projects}
        warnings = []

        def run_slot(slot):
            phone = phones[slot]
            queue = [p for p in projects.values() if slot in p['slots']]
            statuses = []

            def emit(text):
                self._notify(slot, text)

            def record(pid, result):
                with self.lock:
                    self.store.add_result(runs[pid], slot, result)
                    statuses.append(result['status'])
                    outcomes[pid].append(result['status'])
                    self.activity['finished'][str(pid)].append(slot)
                    self.activity['completed'] += 1
                    self.revision += 1

            entered = False
            try:
                session = (nullcontext() if self.cancel.is_set() or not phone['ready'] else
                           devices.keep_open(_machine(phone), self.cancel, emit, close=queue[0]['close']))
                with session:
                    entered = True
                    for p in queue:
                        rid = runs[p['id']]
                        folder = self.folder / 'runs' / str(rid)
                        result = self._one(p, phone, folder, prefix=p['name'] + ' · ')
                        record(p['id'], result)
            except Exception as exc:
                if entered and len(statuses) != len(queue):
                    # A storage failure cannot be presented as an app result.
                    raise
                logger.exception('Device queue failed on %d', slot)
                problem = str(exc)[:200] or 'Không thể điều khiển máy.'
                if entered:
                    # Closing the session failed after results were already recorded.
                    with self.lock:
                        warnings.append(f"{phone['name']} · {problem}")
                else:
                    for p in queue:
                        record(p['id'], dict(status='cancel' if self.cancel.is_set() else 'fail',
                                             message=problem))
            with self.lock:
                self.activity['done'][str(slot)] = final_status(statuses)
                emit(f"{statuses.count('pass')}/{len(queue)} ứng dụng đạt.")
                self.revision += 1

        try:
            for pid, p in projects.items():
                folder = self.folder / 'runs' / str(runs[pid])
                for slot in p['slots']:
                    (folder / f"may-{phones[slot]['no']}").mkdir(parents=True, exist_ok=True)
            with ThreadPoolExecutor(max_workers=batch) as pool:
                for offset in range(0, len(slots), batch):
                    jobs = [pool.submit(run_slot, slot) for slot in slots[offset:offset + batch]]
                    for job in as_completed(jobs):
                        job.result()
                    self.refresh()
        except Exception:
            logger.exception('Multi-app queue interrupted')
        finally:
            with self.lock:
                self._finish_many(runs, outcomes, warnings)
            self.refresh()

    def _finish_many(self, runs, outcomes, warnings):
        interrupted = False
        for pid, rid in runs.items():
            results = outcomes[pid]
            complete = len(results) == len(self.activity['targets'][str(pid)])
            interrupted |= not complete
            try:
                self.store.end_run(rid, final_status(results) if complete else 'interrupted')
            except Exception:
                interrupted = True
                logger.exception('Could not finalize run %d', rid)
        label = 'Gián đoạn' if interrupted else 'Đã dừng' if self.cancel.is_set() else 'Đã kết thúc'
        passed = sum(statuses.count('pass') for statuses in outcomes.values())
        self.last = f"{label} · {passed}/{self.activity['total']} lượt đạt."
        if warnings:
            self.last += ' ' + ' '.join(warnings)
        self.activity = None
        self.revision += 1

    def _idle(self):
        if self.exit.is_set() or self.live or self.activity:
            raise ValueError('Đang có tác vụ khác. Hãy chờ hoàn tất hoặc dừng lượt đang chạy.')

    def _device_action(self, action, data):
        slot = data.get('slot')
        with self.lock:
            self._idle()
            phone = next((d for d in self.devices if d['slot'] == slot), None) if is_usb(slot) else None
            if not phone:
                raise ValueError('Không tìm thấy máy này.')
            if not phone['ready']:
                raise ValueError(_problem(phone))
            self.live.add(slot)
        try:
            if action == 'store':
                p = self.store.project(data['pid'])
                devices.open_store(_machine(phone), p['package'])
                return f"Đã mở trang ứng dụng trong CH Play trên {phone['name']}."
            return devices.installed_packages(_machine(phone))
        finally:
            with self.lock:
                self.live.discard(slot)
            self.refresh()

    def snapshot(self):
        with self.lock:
            profiles = self.store.profiles()
            return dict(day=date.today().isoformat(), goal=self.store.goal(),
                        slots=[p['id'] for p in profiles if p['kind'] == 'usb' and not p['hidden']],
                        profiles={str(p['id']): dict(p, no=number(p['id'])) for p in profiles},
                        devices=self.devices, activity=copy.deepcopy(self.activity),
                        revision=self.revision, last=self.last, waiting=self.waiting, scanning=self.scanning,
                        scanned=self.scanned, connection=self.connection, busy=list(self.live))

    def command(self, action, d):
        if action == 'status':
            return self.snapshot()
        if action == 'rescan':
            self.refresh()
            return self.snapshot()
        if action == 'data':
            with self.lock:
                projects = self.store.projects()
                p = next((p for p in projects if p['id']==d.get('pid')), projects[0] if projects else None)
                snapshot = self.snapshot()
                history = self.store.history(p['id']) if p else []
                return dict(projects=projects, pid=p['id'] if p else None, history=history,
                            calendar=by_day(history, snapshot['goal']), today=self.store.today(snapshot['day']),
                            shared=self.store.shared(), notes=self.store.notes(p['id']) if p else [],
                            **snapshot)
        if action == 'run_many':
            return self.start_many(d)
        if action == 'save_shared':
            with self.lock:
                self._idle()
                result = self.store.save_shared(d)
                self.revision += 1
                return result
        if action == 'save':
            with self.lock:
                self._idle()
                p = dict(d)
                package = _package(p.get('package'))
                devices.validate_package(package)
                if p.get('id') and self.store.project(p['id'])['package'] != package:
                    raise ValueError('Với mã gói khác, hãy thêm ứng dụng mới để tách lịch sử.')
                if not str(p.get('name','')).strip():
                    p['name'] = package
                if len(p['name'])>90:
                    raise ValueError('Tên hiển thị dài tối đa 90 ký tự.')
                p['package'] = package
                p['archived'] = False
                if p.get('steps'):
                    devices.validate_steps(p['steps'])
                result = self.store.save(p)
                self.revision += 1
                return result
        if action == 'save_many':
            with self.lock:
                self._idle()
                packages = packages_in(d.get('package'))
                for package in packages:
                    devices.validate_package(package)
                if d.get('steps'):
                    devices.validate_steps(d['steps'])
                result = self.store.save_many(packages, {k: v for k, v in d.items() if k != 'id'})
                if not result['added']:
                    raise ValueError('Các ứng dụng này đã có trong Moss QA.' + (
                        ' Hãy kiểm tra cả mục lưu trữ.' if result['archived'] else ''))
                self.revision += 1
                return result
        if action == 'archive':
            with self.lock:
                self._idle()
                self.store.set_archived(d['pid'], d['archived'])
                self.revision += 1
                return True
        if action == 'run':
            return self.start(d['pid'], subset=d.get('slots', _FROM_PROJECT), batch=d.get('batch', _FROM_PROJECT))
        if action == 'stop':
            with self.lock:
                if self.activity and type(d.get('run')) is int and d['run'] == self.activity['run']:
                    self.activity['cancelling'] = True
                    self.cancel.set()
            return True
        if action in ('store','packages'):
            return self._device_action(action,d)
        if action == 'profile':
            with self.lock:
                phone = next((p for p in self.devices if p['slot'] == d['slot']), {})
                return dict(self.store.profile_detail(d['slot'], date.today().isoformat()),
                            online=phone.get('online', False), ready=phone.get('ready', False))
        if action in ('rename', 'hide', 'goal'):
            with self.lock:
                if action == 'goal':
                    result = self.store.save_goal(d['value'])
                elif action == 'rename':
                    result = self.store.rename_profile(d['slot'], d['name'])
                else:
                    result = self.store.set_hidden(d['slot'], d['hidden'])
                self._arrange()
                self.revision += 1
                return result
        if action == 'note':
            if len(d['text']) > 4000:
                raise ValueError('Ghi chú dài tối đa 4.000 ký tự.')
            with self.lock:
                self.store.add_note(d['pid'], d['text'])
                self.revision += 1
            return True
        if action == 'export':
            p = self.store.project(d['pid'])
            result = export_report(self.folder, p, self.store.history(p['id']), self.store.notes(p['id']),
                                   {m['id']: m['name'] for m in self.store.profiles()}, self.store.goal())
            os.startfile(str(result))
            return str(result.parent)
        if action == 'bug_report':
            path = bug_report.create(self.folder, self.store, self.snapshot()['devices'], bug_report.desktop())
            subprocess.Popen(['explorer', '/select,', str(path)])
            return path.name
        if action == 'reports':
            location = self.folder / 'reports'
            location.mkdir(exist_ok=True)
            os.startfile(str(location))
            return True
        if action == 'preview':
            # Only return a previously recorded screenshot belonging to this app.
            item = next((r for run in self.store.history(d['pid']) if run['id']==d['run']
                         for r in run['results'] if r['slot']==d['slot']), None)
            if not item or not item['screenshot']:
                raise ValueError('Lượt kiểm thử này chưa có ảnh.')
            path = Path(item['screenshot']).resolve()
            if (not path.is_relative_to(self.folder/'runs'/str(d['run'])) or path.suffix.lower()!='.png'
                    or not path.is_file() or path.stat().st_size>8_000_000 or path.stat().st_nlink!=1):
                raise ValueError('Ảnh bị thiếu hoặc quá lớn. Bạn có thể nhập tọa độ thủ công.')
            data = path.read_bytes()
            if not data.startswith(b'\x89PNG\r\n\x1a\n'):
                raise ValueError('Không mở được ảnh này.')
            return 'data:image/png;base64,' + base64.b64encode(data).decode('ascii')
        if action == 'evidence':
            p = Path(d['file']).resolve()
            if (not p.is_relative_to((self.folder/'runs').resolve()) or not p.is_file()
                    or p.suffix.lower() not in ('.png','.txt','.log')):
                raise ValueError('Không tìm thấy tệp của lượt kiểm thử này.')
            os.startfile(str(p))
            return True
        raise ValueError('Thao tác không hợp lệ.')


class Bridge:
    def __init__(self, engine):
        self._engine = engine

    def invoke(self, action, data=None):
        try:
            return dict(ok=True, value=self._engine.command(action, data or {}))
        except (ValueError, RuntimeError) as exc:
            return dict(ok=False, error=str(exc)[:350])
        except Exception:
            logger.exception('Error in %s', str(action)[:35])
            return dict(ok=False, error='Không thực hiện được thao tác. Quét lại thiết bị rồi thử lại.')
