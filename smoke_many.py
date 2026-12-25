"""Exercise the all-apps board, and every page with 0, 1, 5 and 20 phones."""
from datetime import date, datetime
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import threading
from unittest.mock import patch

import devices
import engine
from smoke_ui import interface, locked_phone, phone

RANDOM = [dict(type='random', count=15)]
SIZES = dict(full=(1174, 760), min=(910, 610))


def add_app(c, name, package, **options):
    return c.command('save', dict(dict(name=name, package=package, steps=RANDOM, auto_install=True), **options))['id']


def finish(store, pid, results, status='fail'):
    rid = store.start_run(pid, 'manual')
    for slot, value in results.items():
        store.add_result(rid, slot, dict(status=value, message='Lỗi trên máy <05>' if value == 'fail' else value))
    store.end_run(rid, status)


def mumu_day(folder, day, results):
    """Results the emulators left behind today, as the migration keeps them."""
    db = sqlite3.connect(Path(folder) / 'mossqa.sqlite3')
    with db:
        for n in range(1, 13):
            db.execute("""INSERT INTO profiles(id, kind, serial, name, first_seen, last_seen, hidden)
                          VALUES(?, 'mumu', ?, ?, ?, ?, 1)""", (n, f'mumu-{n:02}', f'MuMu {n:02}', day, day))
        for pid, slots in results.items():
            rid = db.execute("INSERT INTO runs(pid,started,ended,source,status) VALUES(?,?,?,'all','fail')",
                             (pid, day + ' 08:00:00', day + ' 08:20:00')).lastrowid
            db.executemany("""INSERT INTO results(run_id,slot,status,message,version,seconds,screenshot,log)
                              VALUES(?,?,?,'Kết quả MuMu','1.0',12,'','')""",
                           [(rid, slot, status) for slot, status in slots.items()])
    db.close()


def check_board():
    calls, failed, hold = [], set(), threading.Event()
    hold.set()

    def run(machine, package, steps, folder, stop, emit, close, auto_install=False):
        calls.append((machine['slot'], package, steps, close, auto_install))
        emit('Bấm 3/15 • “Bắt đầu”')
        hold.wait(5)
        bad = (machine['slot'], package) in failed
        return dict(status='fail' if bad else 'pass', message='Lỗi mẫu' if bad else 'Hoàn thành')

    phones = [phone(n) for n in range(1, 6)]
    with TemporaryDirectory() as tmp, interface(tmp, phones, run) as ui:
        page, c, store = ui.page, ui.engine, ui.engine.store
        a, b, d, old = [add_app(c, name, 'vn.demo.' + key) for name, key in
                        [('App A & Mobile', 'first'), ('com.studio.app.with.long.name', 'second'),
                         ('App C', 'third'), ('Archived', 'last')]]
        c.command('archive', dict(pid=old, archived=True))
        c.command('goal', dict(value=5))
        plans = store.projects()
        finish(store, a, {101: 'pass', 102: 'pass', 103: 'pass', 104: 'pass', 105: 'fail'})
        finish(store, b, {101: 'pass', 102: 'skip', 103: 'cancel'}, 'cancel')
        ui.load()
        ui.nav('allapps')

        def cell(pid, slot):
            return page.locator(f'[data-act=cell][data-pid="{pid}"][data-slot="{slot}"]')

        def count():
            return ui.text('#targetCount')

        page.wait_for_function("document.querySelectorAll('.cell.pass').length===5")
        assert page.locator('.matrix tbody tr').count() == 3 and page.locator('.matrix .cell').count() == 15
        assert page.locator('.matrix thead th').all_inner_texts() == ['Ứng dụng', '01', '02', '03', '04', '05', 'Đạt', 'Hôm nay']
        assert ui.text('.summary-counts').split() == '5 lượt đạt 3 cần chạy bù 7 chưa chạy'.split()
        assert ui.text('[data-act=retryMany]') == 'Chạy bù · 3'
        assert ui.text(f'[data-row="{a}"] .score') == '4/5'
        ui.fits()
        ui.shot('board')

        # One cell: reason, then a run limited to that phone.
        cell(a, 105).click()
        assert 'Lỗi trên máy <05>' in ui.text('.cell-detail') and 'Pixel 7a' in ui.text('.dhead h2')
        ui.click('onePair')
        assert page.evaluate('selected()') == [105] and count() == '1 lượt · 1 máy'
        assert not page.is_checked('#remember')
        ui.close()
        # The same for a phone that is only plugged in once the dialogs are open.
        phones[3]['ready'] = False
        c.refresh()
        page.wait_for_function('usable().length===4')
        cell(b, 104).click()
        assert 'Cắm máy rồi chạy' in ui.text('.cell-detail') and page.is_enabled('[data-act=onePair]')
        ui.click('onePair')
        assert 'chưa cắm' in ui.text('.app-plan') and page.is_disabled('#submit')
        phones[3]['ready'] = True
        c.refresh()
        page.wait_for_function("document.querySelector('#targetCount').textContent==='1 lượt · 1 máy'")
        assert page.is_enabled('#submit')
        ui.close()
        ui.click('oneMany', pid=b)
        assert page.is_checked('[name=scope][value=retry]') and count() == '2 lượt · 2 máy'
        ui.close()
        ui.click('oneMany', pid=d)
        assert page.is_checked('[name=scope][value=pending]') and count() == '5 lượt · 5 máy'
        ui.close()

        # Shared settings, with the daily goal.
        ui.click('common')
        assert page.input_value('#goal') == '5' and page.input_value('.step select') == 'random'
        page.fill('[data-key=count]', '20')
        page.fill('#batch', '4')
        page.fill('#goal', '4')
        page.uncheck('#autoInstall')
        ui.fits()
        ui.shot('common')
        ui.submit()
        page.wait_for_selector('.shared-line:has-text("Mục tiêu 4 máy")')
        assert store.goal() == 4
        assert store.shared() == dict(slots=[], batch=4, close=True, auto_install=False,
                                      steps=[dict(type='random', count=20)])
        assert ui.text(f'[data-row="{a}"]').endswith('Đạt ngày') and store.projects() == plans
        ui.click('common')
        page.fill('#goal', '5')
        ui.submit()
        page.wait_for_selector('.shared-line:has-text("Mục tiêu 5 máy")')

        # Retry only what failed on phones that are plugged in.
        phones[2]['ready'], phones[2]['state'], phones[2]['error'] = False, 'offline', 'Rút cáp rồi cắm lại.'
        c.refresh()
        page.wait_for_function("document.querySelector('[data-act=retryMany]').textContent==='Chạy bù · 2'")
        ui.click('retryMany')
        assert count() == '2 lượt · 2 máy'
        phones[2] = phone(3)
        c.refresh()
        page.wait_for_function("document.querySelector('#targetCount').textContent==='3 lượt · 3 máy'")
        ui.click('appToggle')
        assert page.is_disabled('#submit')
        ui.click('appToggle')
        # Chosen by hand but not plugged in: the footer says what will be recorded, app by app.
        phones[1]['ready'] = False
        c.refresh()
        page.wait_for_function("document.querySelector('#targetCount').textContent==='2 lượt · 2 máy'")
        page.click('#manySettings summary')
        page.check('[name=pick][value=some]')
        for n in (102, 103):
            page.check(f'[name=slot][value="{n}"]')
        page.click('#manySettings summary')
        assert count() == '2 lượt · 2 máy · 1 máy chưa sẵn sàng sẽ ghi Bỏ qua'
        page.uncheck(f'input[name=app][value="{b}"]')
        assert count() == '1 lượt · 1 máy', 'phone 02 has already passed app A'
        page.check(f'input[name=app][value="{b}"]')
        ui.fits()
        ui.shot('launch-away')
        ui.size(*SIZES['min'])
        ui.fits()
        ui.shot('launch-away-min')
        ui.size(*SIZES['full'])
        page.click('#manySettings summary')
        page.check('[name=pick][value=all]')
        page.click('#manySettings summary')
        phones[1]['ready'] = True
        c.refresh()
        page.wait_for_function("document.querySelector('#targetCount').textContent==='3 lượt · 3 máy'")
        page.check('[name=scope][value=all]')
        assert count() == '15 lượt · 5 máy'
        page.check('[name=scope][value=pending]')
        assert count() == '10 lượt · 5 máy'
        ui.fits()
        ui.shot('launch')
        page.check('[name=scope][value=retry]')
        ui.submit()
        ui.finished()
        assert sorted(call[:2] for call in calls) == [(102, 'vn.demo.second'), (103, 'vn.demo.second'), (105, 'vn.demo.first')]
        assert all(call[2:] == ([dict(type='random', count=20)], True, False) for call in calls)
        assert ui.text(f'[data-row="{a}"] .score') == '5/5' and page.is_disabled('[data-act=retryMany]')

        # Run what is left and watch the progress panel.
        ui.click('runMany')
        assert count() == '7 lượt · 5 máy'
        assert page.locator('.app-plan').all_inner_texts().count('Đã đạt') == 1
        page.click('#manySettings summary')
        ui.fits()
        ui.shot('launch-settings')
        hold.clear()
        ui.submit()
        page.wait_for_selector('.live-list:has-text("Bấm 3/15")')
        assert '7 lượt' in ui.text('#activity')
        ui.fits()
        ui.shot('active')
        hold.set()
        ui.finished()
        assert page.locator('.cell.pass').count() == 15 and 'Tất cả app đã đạt' in ui.text('.daily-hero')

        # A forced run that fails keeps the green cell but shows in the history.
        failed.add((105, 'vn.demo.first'))
        ui.click('runMany')
        assert page.is_disabled('#submit')
        page.check('[name=scope][value=all]')
        ui.click('appToggle')
        page.check(f'input[name=app][value="{a}"]')
        page.click('#manySettings summary')
        page.check('[name=pick][value=some]')
        ui.click('toggle')
        page.check('input[name=slot][value="105"]')
        page.uncheck('#remember')
        assert count() == '1 lượt · 1 máy'
        ui.submit()
        ui.finished()
        assert calls[-1][:2] == (105, 'vn.demo.first') and store.history(a)[0]['status'] == 'fail'
        assert page.locator('.cell.pass').count() == 15 and store.shared()['slots'] == []
        cell(a, 105).click()
        ui.click('inspectHistory')
        page.wait_for_selector('.result:has-text("Lỗi mẫu")')
        ui.nav('home')
        assert page.locator('.day.today.pass').inner_text().endswith('5/5')
        assert 'Đạt 1/14 ngày' in ui.text('.project') and store.projects() == plans
        # Every phone has passed but the goal asks for more of them.
        c.command('goal', dict(value=8))
        ui.nav('allapps')
        page.wait_for_selector('.matrix .pill:has-text("Thiếu máy")')
        assert 'hiện có 5' in ui.text('.shared-line')
        ui.fits()
        ui.shot('short-of-phones')


def check_changeover():
    """MuMu results of the day the tool moved to phones stay visible, count, and cannot be run."""
    day = date.today().isoformat()
    with TemporaryDirectory() as tmp, interface(tmp, [phone(n) for n in range(1, 4)],
                                                lambda *a, **k: dict(status='pass')) as ui:
        page, c = ui.page, ui.engine
        a, b = add_app(c, 'Moss Planet', 'vn.demo.moss'), add_app(c, 'Nhà trọ', 'vn.demo.nhatro')
        mumu_day(tmp, day, {a: {n: 'pass' for n in range(1, 13)}, b: {1: 'pass', 2: 'fail', 7: 'pass'}})
        finish(c.store, b, {101: 'pass', 103: 'fail'})
        ui.load()
        ui.nav('allapps')
        page.wait_for_function("document.querySelectorAll('.matrix thead th').length===18")
        heads = page.locator('.matrix thead th').all_inner_texts()[1:-2]
        assert heads == ['01', '02', '03'] + [f'M{n:02}' for n in range(1, 13)]
        assert ui.text(f'[data-row="{a}"]').endswith('Đạt ngày') and ui.text(f'[data-row="{b}"] .score') == '3/12'
        assert ui.text('[data-act=retryMany]') == 'Chạy bù · 1', 'a failed MuMu cell is never retried'
        page.locator(f'[data-act=cell][data-pid="{b}"][data-slot="2"]').click()
        assert 'MuMu 02' in ui.text('.dhead h2') and not page.locator('[data-act=onePair]').count()
        ui.fits()
        ui.close()
        for name, size in SIZES.items():
            ui.size(*size)
            ui.fits()
            ui.shot('changeover-' + name)
        # The day of app A was run on the emulators only, so a new goal does not judge it again.
        c.command('goal', dict(value=15))
        page.wait_for_function('state.goal===15')
        assert ui.text(f'[data-row="{a}"] .score') == '12/12' and ui.text(f'[data-row="{a}"]').endswith('Đạt ngày')
        assert ui.text(f'[data-row="{b}"] .score') == '3/15'
        ui.click('project', pid=a)
        page.wait_for_selector('.day.today.pass:has-text("12/12")')
        ui.fits()
        ui.shot('changeover-home-min')


def check_first_start():
    """The first start after the upgrade: MuMu results of this morning, and no phone yet."""
    phones = []
    with TemporaryDirectory() as tmp, interface(tmp, phones, lambda *a, **k: dict(status='pass')) as ui:
        page, c = ui.page, ui.engine
        apps = [add_app(c, f'Ứng dụng {n}', f'vn.demo.app{n}') for n in range(1, 4)]
        mumu_day(tmp, date.today().isoformat(), {pid: {n: 'pass' for n in range(1, 9 + i)} for i, pid in enumerate(apps)})
        ui.load()
        ui.nav('allapps')
        page.wait_for_function("document.querySelectorAll('.matrix thead th').length>10")
        for name, size in SIZES.items():
            ui.size(*size)
            assert 'Phiên bản HyperOS' in ui.text('.connect')
            ui.fits()
            ui.shot('first-start-' + name)
        phones.append(locked_phone(1))
        c.refresh()
        page.wait_for_selector('.reminder:has-text("Mở Thiết bị để xem cách xử lý")')
        assert not page.locator('.connect').count() and page.locator('.matrix').count()
        ui.fits()
        ui.shot('first-start-locked')
        # The first phone appears while a form is open and half filled in.
        ui.click('new')
        page.fill('#package', 'vn.demo.new')
        assert page.is_disabled('[name=pick][value=some]')
        phones[:] = [phone(1)]
        c.refresh()
        page.wait_for_selector('#slotCount:has-text("1 máy sẵn sàng")')
        page.check('[name=pick][value=some]')
        assert ui.text('#slotCount') == '0/1' and page.input_value('#package') == 'vn.demo.new'
        ui.click('toggle')
        assert ui.text('#slotCount') == '1/1' and ui.text('[data-act=toggle]') == 'Bỏ chọn'
        phones.append(phone(2))
        c.refresh()
        page.wait_for_selector('#slotCount:has-text("1/2")')
        assert ui.text('[data-act=toggle]') == 'Chọn tất cả'
        ui.fits()
        ui.close()
        # Hidden phones do not take the instructions away from someone with a new phone.
        phones.clear()
        for slot in (101, 102):
            c.command('hide', dict(slot=slot, hidden=True))
        c.refresh()
        for key in ('home', 'phone', 'allapps'):
            ui.nav(key)
            page.wait_for_selector('.connect:has-text("Bấm Hiện lại")')
            ui.fits()
        ui.nav('phone')
        ui.shot('all-hidden')


def check_fleet(count):
    """Look at every page with this many phones, among them awkward names and states."""
    phones = [phone(n, label=f'Máy {n}' if n % 5 else 'Điện thoại <b>thử nghiệm</b> của chị Lan phòng kỹ thuật tầng 3')
              for n in range(1, count + 1)]
    hold = threading.Event()

    def run(machine, package, steps, folder, stop, emit, **options):
        emit('Bấm 12/15 • “Tiếp tục đến màn hình cài đặt nâng cao”')
        hold.wait(8)
        return dict(status='pass')

    with TemporaryDirectory() as tmp, interface(tmp, phones, run) as ui:
        page, c = ui.page, ui.engine
        apps = [add_app(c, f'Ứng dụng thử nghiệm số {n}', f'vn.demo.app{n}') for n in range(1, 16)]
        if count:
            for i, pid in enumerate(apps[:9]):
                finish(c.store, pid, {100 + n: ('pass', 'pass', 'fail', 'skip')[(n + i) % 4] for n in range(1, count + 1)})
        if count >= 5:
            phones[1:2] = []                      # pulled out
            phones[-1:] = [locked_phone(count)]   # known phone, permission revoked
            phones.append(locked_phone(77))       # never seen before
            c.refresh()
        ui.load()
        for name, size in SIZES.items():
            ui.size(*size)
            for key in ('home', 'allapps', 'phone'):
                ui.nav(key)
                page.wait_for_timeout(60)
                ui.fits()
                ui.shot(f'fleet{count}-{key}-{name}')
            if count:
                ui.nav('phone')
                ui.click('profile', slot=100 + min(count, 5))
                page.wait_for_selector('.facts')
                ui.fits()
                ui.shot(f'fleet{count}-profile-{name}')
                ui.close()
                # The Run button of a card runs what is missing on that one phone.
                button = page.locator('[data-act=runPhone]').first
                slot, label = button.get_attribute('data-slot'), button.inner_text().strip()
                missing = sum(c.store.today(date.today().isoformat())[str(pid)]['slots'].get(slot, {}).get('status') != 'pass'
                              for pid in apps)
                assert label == f'Chạy · {missing}', label
                assert button.evaluate('b=>getComputedStyle(b).color!==getComputedStyle(b).backgroundColor'), 'unreadable label'
                button.click()
                page.wait_for_selector('#manyApps')
                assert page.inner_text('.dhead h2') == 'Chạy riêng một máy'
                assert page.evaluate('selected()') == [int(slot)] and not page.is_disabled('#submit')
                assert not page.is_checked('#remember'), 'one phone must not become the shared choice'
                ui.fits()
                ui.shot(f'fleet{count}-runPhone-{name}')
                ui.close()
            for act in ('common', 'runMany'):
                ui.nav('allapps')
                ui.click(act)
                if act == 'runMany' and not page.evaluate("$('#manySettings').open"):
                    page.click('#manySettings summary')
                if count:
                    page.check('[name=pick][value=some]')
                else:
                    assert page.is_disabled('[name=pick][value=some]')
                    assert page.is_disabled('#submit') == (act == 'runMany')
                ui.fits()
                ui.shot(f'fleet{count}-{act}-{name}')
                ui.close()
        if count:
            ui.nav('allapps')
            ui.click('runMany')
            ui.submit()
            page.wait_for_selector('.live-list:has-text("Bấm 12/15")')
            ui.fits()
            ui.shot(f'fleet{count}-active-min')
            c.command('stop', dict(run=c.activity['run']))
            hold.set()
            ui.finished()
        else:
            assert 'Bật Gỡ lỗi USB' in ui.text('.connect')


def check_troubles():
    """No adb, then a daily run that is due while no phone is plugged in."""
    phones = []
    with TemporaryDirectory() as tmp, interface(tmp, phones, lambda *a, **k: dict(status='pass')) as ui:
        page, c = ui.page, ui.engine
        pid = add_app(c, 'Moss Planet', 'vn.demo.moss', enabled=True, time='00:00')
        now = datetime.now()
        c.tick(now)
        page.wait_for_selector('.waiting:has-text("Moss Planet"):has-text("Chưa có điện thoại nào sẵn sàng")')
        assert not c.store.history(pid)
        ui.fits()
        ui.shot('waiting')
        with patch.object(devices, 'scan', side_effect=RuntimeError('Không tìm thấy adb. Cài Android Studio hoặc platform-tools.')):
            c.refresh()
            page.wait_for_function('window.smokeInfo().error')
            for key in ('phone', 'home', 'allapps'):
                ui.nav(key)
                assert 'Không tìm thấy adb' in ui.text('#body') and not page.locator('.connect').count()
                ui.fits()
            ui.shot('no-adb')
        phones.extend([phone(1), phone(2)])
        c.refresh()
        page.wait_for_function('!window.smokeInfo().error && usable().length===2')
        others = [add_app(c, f'Ứng dụng {n}', f'vn.demo.app{n}', enabled=True, time='00:00', slots=[102]) for n in range(1, 6)]
        phones.pop()
        c.refresh()
        page.wait_for_function('usable().length===1')
        c.tick(now)
        page.wait_for_selector('.waiting:has-text("Đang đợi cắm thêm máy")')
        assert 'Ứng dụng 1, Ứng dụng 2, Ứng dụng 3 và 2 app khác' in ui.text('.waiting')
        assert 'Máy đã chọn chưa sẵn sàng: Redmi Note 12' in ui.text('.waiting')
        for name, size in SIZES.items():
            ui.size(*size)
            ui.nav('home')
            ui.fits()
            ui.shot('waiting-both-' + name)
        assert not any(c.store.history(n) for n in [pid, *others])
        with patch.object(engine, 'SETTLE', 0):
            c.tick(now)
        page.wait_for_function(f'!state.activity && dayOf({pid})?.passed===1')
        assert c.store.history(pid)[0]['source'] == 'schedule'
        c.tick(now)
        page.wait_for_function('state.waiting.length===1')
        assert 'Moss Planet' not in ui.text('.waiting')


def check():
    check_board()
    print('BOARD PASS')
    check_changeover()
    print('CHANGEOVER PASS')
    check_first_start()
    print('FIRST START PASS')
    check_troubles()
    print('TROUBLES PASS')
    for count in (0, 1, 5, 20):
        check_fleet(count)
        print(f'{count} PHONES PASS')


if __name__ == '__main__':
    check()
