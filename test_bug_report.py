"""The zip a user sends must explain the problem and give nothing private away."""
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import zipfile

import bug_report
import db
import devices
import monkey
import version

SERIAL = 'R58M42SECRET'
PHONE = dict(serial=SERIAL, brand='Samsung', model='SM-A536E', android='14', label='Galaxy A53')


class BugReportTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.store = db.Store(self.folder)
        self.store.sync_profiles([PHONE])
        self.pid = self.store.save(dict(package='vn.moss.demo'))['id']
        p = patch.object(bug_report, '_adb', return_value='adb 37')
        p.start()
        self.addCleanup(p.stop)

    def run_once(self, status, message, screen=False):
        run = self.store.start_run(self.pid, 'manual')
        place = self.folder / 'runs' / str(run) / 'may-01'
        place.mkdir(parents=True)
        log = place / 'may-01-abc.txt'
        log.write_text(f'10:00:00  {message}\n{Path.home()}\\x {SERIAL} lan@example.com', encoding='utf-8-sig')
        log.with_suffix('.png').write_bytes(b'PNG')
        if screen:
            log.with_suffix('.xml').write_text('<hierarchy/>', encoding='utf-8')
        self.store.add_result(run, 101, dict(status=status, message=message, version='1.2', seconds=9, log=str(log),
                                             screenshot=str(log.with_suffix('.png'))))
        self.store.end_run(run, status)
        return run

    def create(self):
        row = dict(PHONE, no='01', name='Galaxy A53', state='device', error='')
        return bug_report.create(self.folder, self.store, [row], self.folder / 'Desktop')

    def test_report_has_what_is_needed_to_find_the_fault(self):
        good, bad = self.run_once('pass', 'Đã mở'), self.run_once('fail', 'Ứng dụng gặp sự cố (crash).', screen=True)
        (self.folder / 'MossQA.log').write_text('Traceback …', encoding='utf-8')
        with zipfile.ZipFile(self.create()) as z:
            names = set(z.namelist())
            info, table = (z.read(n).decode('utf-8-sig') for n in ('thong-tin.txt', 'ket-qua.csv'))
        self.assertEqual(names, {'thong-tin.txt', 'ket-qua.csv', 'MossQA.log', f'luot/{good}-may-01-abc.txt',
                                 f'luot/{bad}-may-01-abc.txt', f'luot/{bad}-may-01-abc.xml', f'luot/{bad}-may-01-abc.png'})
        self.assertIn('Moss QA ' + version.VERSION, info.splitlines()[0])
        self.assertIn('01 · Samsung SM-A536E · Android 14', info)
        self.assertIn(',Máy 01,', table)
        self.assertIn('vn.moss.demo', table)
        self.assertIn('crash', table)
        self.assertFalse(list((self.folder / 'Desktop').glob('*.tmp')))

    def test_nothing_private_is_in_it(self):
        self.run_once('fail', f'Lỗi trên {SERIAL} của lan@example.com', screen=True)
        (self.folder / 'MossQA.log').write_text(f'File "{Path.home()}\\a.py" {SERIAL.lower()}', encoding='utf-8')
        with zipfile.ZipFile(self.create()) as z:
            everything = ' '.join(z.read(n).decode('utf-8', 'replace') for n in z.namelist())
        for secret in (SERIAL, SERIAL.lower(), str(Path.home()), Path.home().name + '\\', 'lan@example.com'):
            with self.subTest(secret=secret):
                self.assertNotIn(secret, everything)

    def test_user_folder_in_every_spelling(self):
        home = r'C:\Users\Nguyễn Thị Lan'
        secrets = [(bug_report._folder(home), '%USERPROFILE%')]
        for text in (home + r'\a.py', repr(home + r'\a.py'), home.replace('\\', '/') + '/a.py',
                     'file:///' + home.replace('\\', '/').replace(' ', '%20') + '/a.py', home.upper()):
            with self.subTest(text=text):
                self.assertNotIn('nguyễn', bug_report._clean(text, secrets).casefold())
        self.assertTrue(bug_report._short(Path.home()))

    def test_name_given_to_a_phone_stays_home(self):
        for name, kept in (('Máy của Lan', False), ('A', False), ('Samsung SM-A536E', True), ('SM-A536E (2)', True)):
            with self.subTest(name=name):
                self.store.rename_profile(101, name)
                self.run_once('fail', f'{name} • vn.moss.demo • Android')
                with zipfile.ZipFile(self.create()) as z:
                    text = ' '.join(z.read(n).decode('utf-8', 'replace') for n in z.namelist())
                self.assertEqual(f'{name} • vn.moss.demo' in text, kept)
                self.assertIn('Android', text, 'other words with the same letters are untouched')

    def test_half_an_address_is_an_address(self):
        for text in ('Hộp thư lan.nguyen@gmai…', 'lan.nguyen@example.com', 'gửi tới lan+qa@mail.example.vn nhé'):
            with self.subTest(text=text):
                self.assertNotIn('lan', bug_report._clean(text, []))

    def test_only_files_of_the_program_and_not_too_many(self):
        outside = self.folder.parent / 'mossqa-outside.txt'
        outside.write_text('riêng tư', encoding='utf-8')
        self.addCleanup(outside.unlink)
        run = self.store.start_run(self.pid, 'manual')
        self.store.add_result(run, 101, dict(status='fail', message='x', log=str(outside)))
        self.store.end_run(run, 'fail')
        for _ in range(3):
            self.run_once('fail', 'x', screen=True)
        with patch.object(bug_report, 'MAX_BYTES', 200), zipfile.ZipFile(self.create()) as z:
            self.assertFalse([n for n in z.namelist() if 'outside' in n])
            self.assertLessEqual(sum(z.getinfo(n).file_size for n in z.namelist() if n.startswith('luot/')), 200)

    def test_empty_program(self):
        with zipfile.ZipFile(bug_report.create(self.folder, self.store, [], self.folder)) as z:
            self.assertIn('- không có', z.read('thong-tin.txt').decode('utf-8-sig'))

    def test_saved_screen_has_no_typed_text(self):
        raw = ('<hierarchy rotation="0"><node class="android.widget.EditText" package="a.b" text="0912345678"/>'
               '<node class="android.view.View" package="a.b" password="true" text="matkhau"/>'
               '<node class="android.widget.AutoCompleteTextView" package="a.b" text="ngõ 12" content-desc="ngõ 12"/>'
               '<node class="android.widget.EditText" package="a.b"><node class="android.view.View" package="a.b" text="soạn dở"/></node>'
               '<node class="android.widget.TextView" package="com.android.systemui" text="OTP 482913" bounds="[1,2][3,4]"/>'
               '<node class="android.widget.TextView" package="com.android.vending" content-desc="Visa-4242"/>'
               '<node class="android.widget.TextView" package="a.b" text="Chào lan@example.com" bounds="[0,0][9,9]"/></hierarchy>')
        path = self.folder / 'screen.xml'
        devices._save_screen(raw.encode(), path, 'a.b')
        text = path.read_text(encoding='utf-8')
        for secret in ('0912345678', 'matkhau', 'lan@example.com', 'ngõ', 'soạn', 'OTP', 'Visa'):
            self.assertNotIn(secret, text)
        self.assertIn('Chào', text)
        self.assertIn('[1,2][3,4]', text, 'the shape of a window on top still explains the fault')
        self.assertIsNotNone(monkey.parse(path.read_bytes()), 'it can be used in a test again')
        devices._save_screen(b'', self.folder / 'none.xml', 'a.b')
        self.assertFalse((self.folder / 'none.xml').exists())


if __name__ == '__main__':
    unittest.main()
