"""Exercise the HTML interface with the actual local store and a fake Android layer."""
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory, gettempdir
from unittest.mock import patch
import os
import subprocess

from playwright.sync_api import sync_playwright

import bug_report
from engine import Bridge, Coordinator
from main import render_html
import devices

MODELS = [('Samsung', 'SM-A546E', 'Galaxy A54 5G', '14'), ('Xiaomi', '23021RAA2Y', 'Redmi Note 12 Pro+ 5G Phiên bản kỷ niệm', '13'),
          ('OPPO', 'CPH2471', 'OPPO Reno10 5G', '13'), ('vivo', 'V2250', 'vivo V27e', '14'),
          ('Google', 'Pixel 7a', 'Pixel 7a', '15')]
AWAY = 'Mở khóa điện thoại rồi chọn Cho phép gỡ lỗi USB.'


def phone(n, **changes):
    brand, model, label, android = MODELS[(n - 1) % len(MODELS)]
    return dict(dict(serial=f'R58N{n:07}', state='device', ready=True, brand=brand, model=model,
                     android=android, label=label, error=''), **changes)


def locked_phone(n):
    return phone(n, state='unauthorized', ready=False, brand='', model='', android='', label='', error=AWAY)


@contextmanager
def session(machine, stop, emit, close=True):
    yield


@contextmanager
def interface(folder, phones, run, size=(1174, 760)):
    """Open the real page on the real store. `phones` is the list the fake cable returns, live."""
    with patch.object(devices, 'scan', side_effect=lambda: [dict(p) for p in phones]), \
            patch.object(devices, 'run_device', side_effect=run), \
            patch.object(devices, 'keep_open', session), \
            patch.object(devices, 'open_store') as store, \
            patch.object(devices, 'installed_packages', return_value=['vn.demo.extra', 'vn.demo.mobile']), \
            patch.object(os, 'startfile', create=True) as opener, sync_playwright() as pw:
        engine = Coordinator(folder, schedule=False)
        browser = pw.chromium.launch()
        ui = Page(browser, engine, size)
        ui.store, ui.opener = store, opener
        try:
            yield ui
            assert not ui.errors, ui.errors
        finally:
            browser.close()
            engine.exit.set()


class Page:
    def __init__(self, browser, engine, size):
        self.engine, self.browser = engine, browser
        self.page = browser.new_page(viewport=dict(width=size[0], height=size[1]))
        self.page.set_default_timeout(6000)
        self.errors = []
        self.page.on('pageerror', lambda error: self.errors.append(str(error)))
        self.page.expose_function('callBridge', Bridge(engine).invoke)
        self.load()

    def load(self):
        self.page.goto('about:blank')
        self.page.set_content(render_html())
        self.page.evaluate("window.pywebview={api:{invoke:(k,d)=>window.callBridge(k,d)}};"
                           "window.dispatchEvent(new Event('pywebviewready'))")
        self.page.wait_for_function('window.smokeInfo().ready && window.smokeInfo().scanned')
        self.page.evaluate('loadData()')

    def size(self, width, height):
        self.page.set_viewport_size(dict(width=width, height=height))

    def shot(self, name):
        self.page.screenshot(path=str(Path(gettempdir()) / f'mossqa-{name}.png'), animations='disabled')

    def click(self, act, **data):
        extra = ''.join(f'[data-{key}="{value}"]' for key, value in data.items())
        self.page.locator(f'[data-act="{act}"]{extra}:visible').first.click()

    def nav(self, key):
        self.page.locator(f'[data-page="{key}"]').click()

    def close(self):
        self.page.locator('dialog[open] [data-act=dismiss]').first.click()

    def submit(self):
        self.page.click('#submit')
        self.page.wait_for_selector('#dialog', state='hidden')

    def finished(self):
        # Stopping twenty phones writes some two hundred results, slow on a busy PC.
        self.page.wait_for_function('!state.activity && !loading && !dialog.open', timeout=30000)
        assert not self.engine.activity

    def text(self, selector):
        return self.page.inner_text(selector)

    def fits(self):
        """Nothing may be wider than its box, except a clipped name and the table's own scroller."""
        bad = self.page.evaluate("""() => {
          const root=dialog.open?dialog:document.body, seen=[];
          for(const el of root.querySelectorAll('*')){
            const style=getComputedStyle(el), box=el.getBoundingClientRect();
            if(!box.width||el.closest('svg,option,select'))continue;
            const free=el.matches('.ellipsis,.table-scroll')||['inline','contents'].includes(style.display);
            if(!free&&el.scrollWidth>el.clientWidth+1)seen.push([el.tagName,el.className,el.textContent.slice(0,40),el.scrollWidth,el.clientWidth]);
            if(!el.closest('.table-scroll')&&(box.right>innerWidth+1||box.left<-1))seen.push(['outside',el.tagName,el.className,box.left,box.right]);
          }
          return seen;
        }""")
        assert not bad, bad[:6]


def check():
    phones = [phone(1), phone(2), phone(3), locked_phone(9)]
    images = {}
    calls = []

    def run(machine, package, steps, folder, stop, emit, close, auto_install=False):
        calls.append((machine['slot'], steps, close, auto_install))
        emit('Bấm 3/15 • “Bắt đầu”')
        stop.wait(0.12)
        photo = folder / 'screen.png'
        photo.write_bytes(images[machine['slot'] == 103])
        log = folder / 'log.txt'
        log.write_text('Bấm 3/15', encoding='utf-8')
        return dict(status='pass', message='Đã mở ứng dụng và bấm ngẫu nhiên 15 lần.', seconds=3.46,
                    version='1.0.2', screenshot=str(photo), log=str(log))

    with TemporaryDirectory() as tmp, interface(tmp, phones, run) as ui:
        page, c = ui.page, ui.engine
        canvas = ui.browser.new_page(viewport=dict(width=540, height=960))
        canvas.set_content('<body style="background:#163b48;color:white;font:36px Arial">Moss Lab</body>')
        images[False] = canvas.screenshot()
        canvas.set_viewport_size(dict(width=960, height=540))
        images[True] = canvas.screenshot()
        canvas.close()

        # Overview: three phones with a profile, one that still has to be authorised.
        ui.shot('welcome')
        ui.fits()
        assert page.locator('.device').count() == 4
        assert ui.text('#online') == '3/3 máy sẵn sàng' and ui.text('[data-page=phone] b') == '3'
        assert AWAY in page.locator('.device').last.inner_text()
        assert not page.locator('.device').last.get_attribute('data-act')

        # New app: every plugged-in phone and fifteen random taps by default.
        ui.click('new')
        assert 'Dán cả danh sách' in ui.text('#manyHint') and ui.text('#submit') == 'Thêm ứng dụng'
        assert page.is_checked('[name=pick][value=all]') and page.is_hidden('#slots')
        assert page.evaluate('selected()') == [] and ui.text('#slotCount') == '3 máy sẵn sàng'
        assert page.input_value('#batch') == '12' and ui.text('#batchPlan') == 'Cả 3 máy cùng lúc'
        assert page.input_value('.step select') == 'random' and page.input_value('[data-key=count]') == '15'
        assert page.is_checked('#autoInstall') and 'tắt màn hình' in ui.text('label:has(#shutdown)')
        ui.fits()
        ui.shot('editor')
        page.fill('#batch', '2')
        assert ui.text('#batchPlan') == '2 nhóm · nhóm cuối 1 máy'
        page.fill('#batch', '31')
        assert ui.text('#batchPlan') == 'Nhập từ 1 đến 30'
        page.fill('#batch', '5')
        page.check('[name=pick][value=some]')
        assert page.evaluate('selected()') == [101, 102, 103], 'plugged-in phones start selected'
        ui.click('toggle')
        assert page.evaluate('selected()') == [] and page.is_disabled('#submit')
        assert page.locator('.slots label').last.inner_text().startswith('03 · OPPO Reno10 5G')
        for n in (101, 103):
            page.check(f'[name=slot][value="{n}"]')
        ui.fits()
        ui.click('pick')
        ui.click('packages')
        page.fill('#search', 'mobile')
        ui.click('pkg')
        assert page.input_value('#package') == 'vn.demo.mobile'
        page.fill('#package', 'https://play.google.com/apps/testing/vn.demo.lab')
        page.fill('#name', 'Moss Lab')
        for kind in ('wait', 'assert', 'tap'):
            page.click(f'[data-kind="{kind}"]')
        page.fill('[data-key=text]', 'Kiểm tra')
        page.fill('[data-key=count]', '20')
        page.locator('[data-act=up]').last.click()
        ui.click('point')
        assert 'chạy thử một lần' in ui.text('#pointPicker')
        ui.click('closePoint')
        page.locator('.step').last.scroll_into_view_if_needed()
        ui.fits()
        ui.shot('steps')
        ui.submit()
        page.wait_for_selector('.project')
        p, = c.store.projects()
        assert p['steps'] == [dict(type='random', count=20), dict(type='wait', seconds=3),
                              dict(type='tap', x=50, y=50), dict(type='assert', text='Kiểm tra')], p['steps']
        assert (p['slots'], p['batch'], p['auto_install'], p['close']) == ([101, 103], 5, True, True)
        page.evaluate("document.getElementById('toast').hidden=true")
        ui.fits()
        ui.shot('dashboard')
        assert '2 máy · tối đa 5 máy cùng lúc' in ui.text('.meta')
        # The app is limited to two phones and can never reach the default goal of twelve.
        assert 'App này chỉ chạy trên 2 máy, mục tiêu là 12 máy' in ui.text('.goal-gap')
        assert 'Chưa đủ máy, bỏ qua hoặc dừng' in ui.text('.legend')

        # A whole list pasted at once: a line that cannot be read adds nothing, known apps are kept.
        ui.click('new')
        links = [f'https://play.google.com/apps/testing/vn.demo.{n}' for n in ('lab', 'one', 'two', 'three')]
        page.fill('#package', '\n'.join([*links, 'không phải link']))
        assert page.is_hidden('#nameBox') and ui.text('#submit') == 'Thêm các ứng dụng'
        ui.fits()
        ui.shot('paste-many')
        page.click('#submit')
        page.wait_for_selector('#formError:has-text("không phải link")')
        assert len(c.store.projects()) == 1 and page.is_enabled('#submit')
        page.fill('#package', links[1])
        assert page.is_visible('#nameBox') and ui.text('#submit') == 'Thêm ứng dụng'
        page.fill('#package', '\n'.join(links))
        ui.submit()
        page.wait_for_selector('#toast:has-text("Đã thêm 3 ứng dụng. 1 app có sẵn được giữ nguyên.")')
        assert [x['package'] for x in c.store.projects()] == ['vn.demo.three', 'vn.demo.two', 'vn.demo.one', 'vn.demo.lab']
        assert c.store.project(p['id']) == p and page.locator('[data-page=allapps].active, [data-page=allapps][aria-current]').count()
        ui.fits()
        ui.shot('paste-done')
        for x in c.store.projects()[:3]:
            with c.store._db(write=True) as db:
                db.execute('DELETE FROM projects WHERE id=?', (x['id'],))
        c.revision += 1
        ui.nav('home')
        page.evaluate(f"loadData({p['id']})")
        page.wait_for_selector('.project')

        # Back to "every phone"; an app with a schedule.
        ui.click('edit')
        assert page.evaluate('selected()') == [101, 103]
        page.check('[name=pick][value=all]')
        page.uncheck('#autoInstall')
        page.check('#enabled')
        page.fill('#time', '18:35')
        ui.submit()
        page.wait_for_selector('.meta:has-text("18:35")')
        assert 'Tất cả máy đang cắm' in ui.text('.meta') and c.store.project(p['id'])['slots'] == []

        # Run now on one phone, with a second one pulled out while the dialog is open.
        ui.click('run')
        assert 'Đã tắt tự cài' in ui.text('.install-summary')
        page.check('[name=pick][value=some]')
        phones[1:2] = []
        c.refresh()
        page.wait_for_selector('.slots label:has-text("chưa cắm")')
        assert '1 máy chưa sẵn sàng' in ui.text('#slotNote') and ui.text('#batchPlan') == 'Cả 2 máy cùng lúc'
        ui.fits()
        ui.shot('run-pick')
        page.uncheck('[name=slot][value="103"]')
        page.uncheck('[name=slot][value="101"]')
        assert ui.text('#slotNote') == 'Máy đã chọn chưa sẵn sàng. Cắm máy đó hoặc chọn máy khác.' and page.is_disabled('#submit')
        page.uncheck('[name=slot][value="102"]')
        page.check('[name=slot][value="101"]')
        assert ui.text('#batchPlan') == 'Chạy 1 máy'
        ui.submit()
        page.wait_for_function('state.history.length===1 && !state.activity')
        assert [call[0] for call in calls] == [101] and calls[0][3] is False
        assert page.locator('.day.today.partial').inner_text().endswith('1/12')
        ui.click('run')
        assert ui.text('#slotCount') == '2 máy sẵn sàng'
        ui.submit()
        page.wait_for_function('state.history.length===2 && !state.activity')
        assert sorted(call[0] for call in calls[1:]) == [101, 103]

        # Point picker over a screenshot of an earlier run.
        latest = c.store.history(p['id'])[0]
        ui.click('edit')
        ui.click('point')
        image = page.locator('#pointPicker img')
        image.wait_for()
        page.locator('#pointPicker select').select_option(f"{latest['id']}-103")
        page.wait_for_function("document.querySelector('#pointPicker img')?.alt.includes('Reno10')")
        page.locator('#pointPicker select').select_option(f"{latest['id']}-101")
        page.wait_for_function("document.querySelector('#pointPicker img')?.alt.includes('Galaxy A54 5G')")
        box = image.bounding_box()
        image.click(position=dict(x=box['width'] / 4, y=box['height'] * 0.75))
        x, y = (float(page.input_value(f'[data-key={key}]')) for key in 'xy')
        assert abs(x - 25) < 1 and abs(y - 75) < 1, (x, y)
        ui.fits()
        ui.shot('point')
        page.keyboard.press('Escape')
        assert not page.locator('#pointPicker').count() and page.is_visible('#dialog')
        ui.submit()

        # Notes, history and report.
        ui.nav('note')
        page.fill('#draft', 'Đã kiểm tra <ảnh>.')
        ui.click('note')
        page.wait_for_selector('.note')
        ui.nav('history')
        assert page.locator('.result').count() == 3
        ui.fits()
        ui.shot('history')
        ui.click('export')
        page.wait_for_selector('#toast:has-text("Đã xuất")')
        assert Path(ui.opener.call_args[0][0]).is_file()

        # Phones: rename, profile, hide, show again, Play page.
        page.evaluate("document.getElementById('toast').hidden=true")
        ui.nav('phone')
        ui.fits()
        ui.shot('phones')
        assert page.locator('.inventory h3').all_inner_texts()[2:] == ['03 · OPPO Reno10 5G', 'Điện thoại mới']
        assert [t.strip() for t in page.locator('.inventory .pill').all_inner_texts()] == ['Sẵn sàng', 'Đang rút', 'Sẵn sàng', 'Chưa cấp quyền']
        # The card runs the tests. The Play page only opens a page, so it is not offered here.
        assert page.locator('.inventory [data-act=store]').count() == 0
        assert [t.strip() for t in page.locator('.inventory [data-act=runPhone]').all_inner_texts()] == ['Đã đạt hết'] * 2
        ui.nav('allapps')
        page.locator('[data-act=cell][data-slot="103"]').first.click()
        ui.shot('cell')
        ui.click('store', slot=103)
        page.wait_for_selector('#toast:has-text("OPPO Reno10")')
        assert not page.evaluate('dialog.open')
        assert ui.store.call_args.args == (dict(slot=103, serial=phone(3)['serial'], name='OPPO Reno10 5G'), 'vn.demo.lab')
        ui.nav('phone')
        ui.click('profile', slot=101)
        page.wait_for_selector('.facts')
        assert 'SM-A546E' in ui.text('.facts') and phone(1)['serial'] in ui.text('.facts')
        assert ui.text('.facts div').split() == ['Số', 'hồ', 'sơ', '01']
        assert page.locator('.profile .day').count() == 14 and ui.text('.profile .day.today b') == '1/1'
        assert page.locator('#phoneResults .result').count() == 2
        ui.fits()
        ui.shot('profile')
        phones[0]['ready'] = False
        c.refresh()
        page.wait_for_selector('#phoneState:has-text("Đang khởi động")')
        phones[0]['ready'] = True
        c.refresh()
        page.wait_for_selector('#phoneState:has-text("Sẵn sàng")')
        ui.click('file')
        ui.opener.assert_called()
        page.fill('#phoneName', '<b>Máy Lan</b>')
        page.click('#submit')
        page.wait_for_selector('.rename small:has-text("Đã lưu")')
        assert page.inner_text('.dhead h2') == '<b>Máy Lan</b>' and c.store.profiles()[0]['name'] == '<b>Máy Lan</b>'
        # The name of another phone, then hiding the only phone an app may use.
        page.fill('#phoneName', 'oppo reno10 5g')
        page.click('#submit')
        page.wait_for_selector('#formError:has-text("Tên này đã dùng")')
        c.store.save(dict(id=p['id'], slots=[101]))
        ui.click('hidePhone')
        page.wait_for_selector('#formError:has-text("máy duy nhất được chọn cho Moss Lab")')
        ui.fits()
        ui.shot('hide-refused')
        c.store.save(dict(id=p['id'], slots=[101, 103]))
        ui.click('hidePhone')
        page.wait_for_selector('.hidden-phones')
        assert c.store.project(p['id'])['slots'] == [103]
        c.store.save(dict(id=p['id'], slots=[]))
        assert page.locator('.inventory .device').count() == 3 and ui.text('#online') == '1/2 máy sẵn sàng'
        assert '<b>Máy Lan</b>' in ui.text('.hidden-phones')
        ui.fits()
        ui.click('unhide', slot=101)
        page.wait_for_selector('.hidden-phones', state='detached')
        ui.nav('history')
        assert '<b>Máy Lan</b>' in ui.text('#body')

        # Replugging the same phone brings back the same profile.
        phones.insert(1, phone(2))
        ui.nav('phone')
        ui.click('rescan')
        page.wait_for_function("document.querySelectorAll('.inventory .pill.pass').length===3")
        assert len([q for q in c.store.profiles() if q['kind'] == 'usb']) == 3

        # Archive, restore, help, smallest window.
        ui.nav('home')
        ui.click('edit')
        ui.click('archive')
        page.wait_for_selector('[data-act=restore]')
        ui.click('restore')
        page.wait_for_selector('[data-act=edit]')
        assert not c.store.project(p['id'])['enabled']
        ui.nav('help')
        for words in ('Phiên bản HyperOS', 'Godot', 'Bỏ qua', 'Gặp lỗi?'):
            assert words in ui.text('.help'), words
        with patch.object(bug_report, 'desktop', return_value=Path(tmp) / 'Desktop'), patch.object(bug_report, '_adb', return_value='adb'), \
                patch.object(subprocess, 'Popen') as explorer:
            ui.click('bugReport')
            page.wait_for_selector('#toast:has-text("MossQA-log-")')
        assert Path(explorer.call_args.args[0][2]).is_file()
        ui.size(910, 610)
        ui.fits()
        ui.shot('help-min')
        for key in ('home', 'phone', 'history', 'note'):
            ui.nav(key)
            ui.fits()
            ui.shot(key + '-min')
        ui.nav('home')
        for act in ('edit', 'run'):
            ui.click(act)
            page.check('[name=pick][value=some]')
            ui.fits()
            ui.shot(act + '-min')
            ui.close()
        print('UI FLOW PASS')


if __name__ == '__main__':
    check()
