"""No live Play traffic, phone, account or real application required."""
from unittest import TestCase
from unittest.mock import Mock, patch
import xml.etree.ElementTree as E
import play_install as play
import devices

PKG="vn.moss.hello"
INTENT="""  * Recent #0: Task{ac90460 #18 type=standard A=10030:com.android.vending U=0 visible=true visibleRequested=true}
    intent={act=android.intent.action.VIEW dat=http://market.android.com/details?id=vn.moss.hello flg=0x10000000 cmp=com.android.vending/com.google.android.finsky.activities.MainActivityPrivate}
"""


def page(button='Install',title='Moss Demo',more=None,second=False,price=False):
    root=E.Element('hierarchy')
    def node(parent,label='',bounds='[0,0][380,380]',kind='View',tap=False):
        return E.SubElement(parent,'node',{'package':play.STORE,'text':label,'enabled':'true',
                          'clickable':str(tap).lower(),'bounds':bounds,'class':'android.widget.'+kind})
    pane=node(root)
    head=node(pane)
    node(head,'Moss QA','[34,22][72,31]','TextView')
    node(head,title,'[34,31][165,45]','TextView')
    node(head,'22 MB','[49,50][67,62]')
    if price:
        node(head,'$2.99','[45,50][72,62]')
    controls=node(pane)
    def action(text):
        block=node(controls,'','[34,65][64,77]','View',True)
        node(node(block,text),text,'[44,69][54,74]','TextView')
        node(block,'','[34,66][64,76]','Button')
    action(button)
    if second:
        action(button)
    node(pane,'About this app','[34,159][60,165]','TextView')
    node(pane,'Sponsored','[240,20][290,40]','TextView')
    if more:
        node(pane,more)
    return E.tostring(root,encoding='utf8')


# Recent task lines as Android versions print them. Only 12 and 13 tell the visibility.
RECENTS = {
    9: "TaskRecord{ac90460 #18 A=com.android.vending U=0 StackId=5 sz=1}",
    11: "Task{ac90460 #18 visible=false type=standard mode=fullscreen translucent=true A=10153:com.android.vending U=0 StackId=18 sz=1}",
    13: "Task{ac90460 #18 type=standard A=10153:com.android.vending U=0 visible=true visibleRequested=true mode=fullscreen translucent=false sz=1}",
    14: "Task{ac90460 #18 type=standard A=10153:com.android.vending}",
    16: "Task{ac90460 #18 type=standard A=10153:com.android.vending nonResizable minWidth=320 minHeight=320}",
}


def recent(task, number=0, package=PKG):
    return (f"  * Recent #{number}: {task}\n    intent={{act=android.intent.action.VIEW "
            f"dat=market://details?id={package} flg=0x10000000 pkg=com.android.vending "
            "cmp=com.android.vending/com.google.android.finsky.activities.MainActivity}\n")


def phone_page(facts=("4,7\nsao", "1,2 N bài đánh giá", "22 MB", "Phù hợp với 3 tuổi trở lên", "10 N+\nLượt tải xuống"),
               about=True, before=(), button="Cài đặt", reviews="345 đánh giá"):
    """A Vietnamese listing on a 1080x2400 phone: one column, nested deeper than the tablet panes."""
    root = E.Element('hierarchy', rotation='0')
    def node(parent, label='', bounds='[0,0][1080,2400]', kind='android.view.View', tap=False, desc=''):
        return E.SubElement(parent, 'node', {
            'package': play.STORE, 'text': label, 'content-desc': desc, 'enabled': 'true', 'class': kind,
            'clickable': str(tap).lower(), 'bounds': bounds, 'visible-to-user': 'true'})
    text = 'android.widget.TextView'
    screen = node(node(root, kind='android.widget.FrameLayout'), kind='androidx.compose.ui.platform.ComposeView')
    bar = node(screen, bounds='[0,96][1080,264]')
    node(bar, desc='Di chuyển lên', bounds='[0,96][168,264]', tap=True)
    node(bar, desc='Tìm kiếm trên Google Play', bounds='[744,96][912,264]', tap=True)
    column = node(screen, bounds='[0,264][1080,2400]')
    header = node(column, bounds='[0,264][1080,600]')
    for i, words in enumerate(before):
        node(header, words, f'[312,{266 + i}][1000,{290 + i}]', text)
    node(header, 'Moss Planet', '[312,300][1014,372]', text)
    node(header, 'Moss Studio', '[312,372][640,426]', text, tap=True)
    node(header, 'Chứa quảng cáo', '[312,426][640,474]', text)
    node(header, reviews, '[312,474][640,500]', text)
    row = node(column, bounds='[0,600][1080,760]')
    for i, fact in enumerate(facts):
        node(row, desc=fact, bounds=f'[{66 + i * 200},620][{260 + i * 200},740]')
    item = node(column, bounds='[0,790][1080,960]')
    box = node(item, bounds='[66,800][1014,908]')
    install = node(box, bounds='[66,800][1014,908]', tap=True)
    node(node(install, desc=button, bounds='[470,830][610,878]'), button, '[470,830][610,878]', text)
    node(install, bounds='[66,800][1014,908]', kind='android.widget.Button')
    if about:
        node(column, 'Giới thiệu về ứng dụng này', '[66,1900][700,1970]', text)
    return E.tostring(root, encoding='utf-8')


def split_page(menu='Install on more devices', caption='Install on tablet. More devices available.',
               arrow_box='[52,63][64,75]', text_box='[39,67][49,72]', more=None,
               install='Install', checked=False, duplicate=False):
    """Reproduce the nested Compose controls on the two 380px Play listings."""
    root = E.fromstring(page(button=install, more=more).decode('utf8'))
    row = root.find('node')[1]
    block = row[0]
    block.set('bounds', '[34,63][64,75]')
    block[0].set('bounds', text_box)
    block[0][0].set('bounds', text_box)
    button = block[1]
    button.set('bounds','[34,64][64,74]')
    attrs = dict(package=play.STORE,enabled='true',clickable='false')
    for _ in range(2 if duplicate else 1):
        arrow = E.SubElement(block,'node',{**attrs,'clickable':'true','bounds':arrow_box})
        E.SubElement(arrow,'node',{**attrs,'content-desc':menu,'bounds':arrow_box})
        E.SubElement(arrow,'node',{**attrs,'class':'android.widget.Button','bounds':arrow_box})
    E.SubElement(row, 'node', {**attrs,'text':caption,'bounds':'[34,75][98,79]'})
    if checked:
        E.SubElement(row,'node',{**attrs,'checkable':'true','class':'android.widget.CheckBox'})
    E.SubElement(root.find('node'),'node',{**attrs,'checkable':'true','class':'android.widget.CheckBox'})
    return E.tostring(root, encoding='utf-8')


class Guest:
    def __init__(self):
        self.seconds=0
        self.requests=[]
        self.pages=[page()]
        self.intents=[INTENT]
        self.installed=False
        self.install_after=2
        self.when=None
        self.before_tap=None
        self.stale=''
        self.sticky=False
        self.removed=[]
        self.shade=False
        self.unsure=False
    def pause(self,seconds=0):
        self.seconds+=seconds
    def foreground(self,pkg):
        assert pkg==play.STORE
        return not self.shade
    def close_shade(self):
        self.shade=False
    def dump(self):
        return self.pages.pop(0) if len(self.pages)>1 else self.pages[0]
    def shell(self,cmd,timeout=0):
        if cmd.startswith('am start'):
            assert "market://details?id="+PKG+"'" in cmd and ' -p com.android.vending ' in cmd
            return 'Status: ok\nComplete'
        if cmd=="dumpsys activity recents | grep -F 'Recent #' || true":
            return self.stale
        if cmd.startswith('am stack remove '):
            assert self.when is None
            self.removed.append(cmd)
            if not self.sticky:
                self.stale=''
                self.intents=[INTENT]
            return ''
        if cmd=='am force-stop com.android.vending':
            assert self.when is None
            self.removed.append(cmd)
            self.intents=[INTENT]
            return ''
        if cmd.startswith('dumpsys activity recents'):
            return self.intents.pop(0) if len(self.intents)>1 else self.intents[0]
        if cmd=='pm path '+PKG+' || true':
            if self.when is not None and self.seconds>=self.when+self.install_after:
                self.installed=True
            return 'package:/data/app/demo/base.apk' if self.installed else ''
        raise AssertionError(cmd)
    def input(self,event):
        assert event.startswith('tap '), event
        self.requests.append('input '+event)
        self.when=self.seconds


def real_sheet(caption="Cài đặt trên điện thoại. Còn thiết bị khác."):
    """Read from a vivo 1907 (Android 12): Play opens a sheet, and spells 'Cài đặt' with combining marks."""
    install = "Ca\u0300i \u0111\u0103\u0323t"
    root = E.Element('hierarchy')
    def node(parent, box, kind='view.View', text='', desc='', tap=False):
        return E.SubElement(parent, 'node', {'package': play.STORE, 'class': 'android.' + kind, 'text': text, 'content-desc': desc,
                            'clickable': str(tap).lower(), 'checkable': 'false', 'enabled': 'true', 'password': 'false', 'bounds': box})
    page = node(root, '[0,0][1080,2141]', 'widget.FrameLayout')
    node(page, '[0,84][1080,936]', desc='Đóng trang tính', tap=True)
    sheet = node(page, '[0,936][1080,2141]')
    body = node(sheet, '[0,1107][1080,2141]')
    head = node(body, '[36,1143][1044,1491]')
    node(head, '[324,1143][1044,1335]', 'widget.TextView', 'Moss Demo (Truy cập sớm)')
    node(head, '[324,1293][560,1395]', 'widget.TextView', 'Moss QA', tap=True)
    node(head, '[324,1395][598,1443]', 'widget.TextView', 'Chứa quảng cáo')
    node(head, '[324,1443][753,1491]', 'widget.TextView', 'Mua hàng trong ứng dụng')
    node(body, '[36,1527][484,1719]', desc='19 MB')
    node(body, '[583,1527][1032,1719]', desc='Mức phân loại nội dung 3 tuổi trở lên', tap=True)
    block = node(body, '[37,1755][1044,1899]', tap=True)
    node(node(block, '[404,1797][545,1857]', desc=install), '[404,1797][545,1857]', 'widget.TextView', install)
    arrow = node(block, '[900,1755][1044,1899]', tap=True)
    node(arrow, '[900,1767][1044,1887]', desc='Cài đặt trên thiết bị khác')
    node(arrow, '[900,1767][1044,1887]', 'widget.Button')
    node(block, '[37,1767][1044,1887]', 'widget.Button')
    node(body, '[366,1899][1044,1947]', 'widget.TextView', caption)
    node(body, '[132,2019][996,2141]', 'widget.TextView', 'Ứng dụng này đang trong giai đoạn phát triển.')
    bar = node(sheet, '[0,936][1080,1104]')
    node(node(bar, '[924,948][1068,1092]', tap=True), '[960,984][1032,1056]', desc='Đóng')
    return E.tostring(root, encoding='utf8')


class InstallTests(TestCase):
    def setUp(self):
        self.s=Guest()
        clock=patch.object(play.time,'monotonic',side_effect=lambda:self.s.seconds)
        clock.start()
        self.addCleanup(clock.stop)

    def run_install(self):
        play.install(self.s,PKG,lambda _:None)

    def test_open_notification_shade_does_not_hide_the_listing(self):
        self.s.shade=True
        self.run_install()
        self.assertEqual(len(self.s.requests),1)

    def test_leave_listing_never_goes_back_on_a_different_task(self):
        for tokens, count in [([None], 0), (['18', '99'], 0),
                              (['18', '18', None], 1), (['18', '18', '18'], 2)]:
            guest = Mock()
            guest.foreground.return_value = True
            with patch.object(play, 'current_task', side_effect=tokens):
                play.leave_listing(guest, PKG)
            self.assertEqual([c.args for c in guest.input.call_args_list], [('keyevent KEYCODE_BACK',)] * count)

    def test_no_back_when_store_loses_focus(self):
        guest = Mock()
        guest.foreground.side_effect = [True, False]
        with patch.object(play, 'current_task', return_value='18'):
            play.leave_listing(guest, PKG)
        guest.input.assert_not_called()

    def test_listing_left_by_a_failed_app_does_not_block_the_next_one(self):
        # Seen in real use: "Item not found" for one app, then Play showed the
        # next listing inside the same task, still named after the first app.
        self.s.stale = """  * Recent #0: Task{6d5daaa #291 type=standard A=10030:com.android.vending U=0 visible=true}
  * Recent #1: Task{1b5da11 #290 type=home I=com.sec.android.app.launcher/.activities.LauncherActivity U=0 visible=false}
  * Recent #2: Task{2c5da22 #283 type=standard A=10030:com.android.vending U=0 visible=false}
  * Recent #3: Task{3d5da33 #270 type=standard A=10099:com.android.vending.other U=0 visible=false}
"""
        self.s.intents = [INTENT.replace(PKG, 'com.failed.app')]
        self.run_install()
        self.assertEqual(self.s.removed, ['am stack remove 291 || true', 'am stack remove 283 || true'])
        self.assertEqual(self.s.requests, ['input tap 49 71'])
        self.assertTrue(self.s.installed)

    def test_stack_is_removed_before_android_12_and_the_task_since(self):
        for version, token in ((9, '5'), (11, '18'), (13, '18'), (14, '18'), (16, '18')):
            with self.subTest(android=version):
                self.s.removed.clear()
                self.s.stale = f'  * Recent #0: {RECENTS[version]}\n'
                play.close_old_listings(self.s)
                self.assertEqual(self.s.removed, [f'am stack remove {token} || true'])

    def test_play_is_stopped_only_when_its_old_window_survives(self):
        self.s.stale, self.s.sticky = f'  * Recent #0: {RECENTS[14]}\n', True
        self.run_install()
        self.assertEqual(self.s.removed, ['am stack remove 18 || true', 'am force-stop com.android.vending'])
        self.assertTrue(self.s.installed)
        # A task without a window has no stack to remove. Never guess another number.
        self.s.removed.clear()
        self.s.when = None
        self.s.stale = '  * Recent #3: ' + RECENTS[9].replace('StackId=5', 'StackId=-1')
        play.close_old_listings(self.s)
        self.assertEqual(self.s.removed, ['am force-stop com.android.vending'])

    def test_slow_play_start_is_given_time_to_come_forward(self):
        self.s.foreground = lambda pkg: self.s.seconds >= 7
        self.run_install()
        self.assertEqual(self.s.requests, ['input tap 49 71'])
        self.assertTrue(self.s.installed)

    def test_play_that_never_comes_forward_is_skipped_without_a_tap(self):
        self.s.foreground = lambda pkg: False
        with self.assertRaisesRegex(play.InstallUnavailable, 'phía trước'):
            self.run_install()
        self.assertEqual(self.s.requests, [])
        self.assertLess(self.s.seconds, 25)

    def test_no_window_is_closed_when_play_was_not_open(self):
        self.run_install()
        self.assertEqual(self.s.removed, [])

    def test_visible_task_exact_package(self):
        self.assertEqual(play.details_task(INTENT,PKG),'18')
        for bad in [INTENT.replace(PKG,PKG+'.other'),INTENT.replace('visible=true','visible=false'),
                    INTENT.replace('cmp=com.android.vending','cmp=another.app'),
                    INTENT.replace('market.android.com','market.android.com.example'),
                    INTENT.replace(PKG,PKG+'&id='+PKG),INTENT.replace('Recent #0','Recent #3'),
                    INTENT.replace(PKG,'vn.wrong.app')+INTENT.replace('Recent #0','Recent #1')]:
            self.assertIsNone(play.details_task(bad,PKG))

    def test_listing_task_on_each_android_version(self):
        for version, task in RECENTS.items():
            with self.subTest(android=version):
                self.assertEqual(play.details_task(recent(task), PKG), '18')
                self.assertIsNone(play.details_task(recent(task, package='vn.wrong.app'), PKG))
                self.assertIsNone(play.details_task(recent(task, number=1), PKG))
        self.assertIsNone(play.details_task(recent(RECENTS[13].replace('visible=true', 'visible=false')), PKG))

    def test_vietnamese_phone_layout(self):
        action = play.parse_page(phone_page())
        self.assertIsInstance(action, play.Action)
        self.assertEqual(action.bounds, (66, 800, 1014, 908))
        self.assertIn('moss planet', action.identity)
        self.s.pages = [phone_page()]
        self.run_install()
        self.assertEqual(self.s.requests, ['input tap 540 854'])
        self.assertTrue(self.s.installed)

    def test_real_phone_sheet_with_combining_marks(self):
        self.s.pages = [real_sheet()]
        self.run_install()
        self.assertEqual(self.s.requests, ['input tap 474 1827'])
        with self.assertRaises(play.InstallUnavailable):
            play.parse_page(real_sheet(caption="Cài đặt trên máy tính. Còn thiết bị khác."))

    def test_short_phone_without_the_sections_below_the_screenshots(self):
        self.assertIsInstance(play.parse_page(phone_page(about=False)), play.Action)
        # Without that landmark one number alone does not make a listing.
        self.assertIsNone(play.parse_page(phone_page(facts=('22 MB',), about=False)))
        self.assertIsNone(play.parse_page(phone_page(facts=(), about=True)))

    def test_phone_offer_that_is_an_ad_or_costs_money(self):
        for before in (['Được tài trợ'], ['Đề xuất cho bạn'], ['49.000 ₫'], ['49.000đ'], ['12 đ']):
            with self.subTest(before=before):
                self.assertIsNone(play.parse_page(phone_page(before=before)))
        for button in ('Mở', 'Chơi', 'Cập nhật', 'Đăng ký trước'):
            self.assertIsNone(play.parse_page(phone_page(button=button)))
        self.assertEqual(play.parse_page(phone_page(before=['Đang tải xuống…'], button='Huỷ')), 'pending')

    def test_click_once_only_on_the_main_install_control(self):
        self.s.pages=[b'loading...',page(),page()]
        self.run_install()
        self.assertEqual(self.s.requests,['input tap 49 71'])
        self.assertTrue(self.s.installed)
        self.assertIsInstance(play.parse_page(page('Cài đặt')),play.Action)

    def test_other_app_and_markup_cannot_supply_controls(self):
        self.assertIsNone(play.parse_page(page().replace(b'com.android.vending',b'vn.moss.spoof')))
        self.assertIsNone(play.parse_page(page('Install on more devices') .replace(b'Install on more devices',b'Add to wishlist')))
        self.assertIsNone(play.parse_page(b'not xml'))
        self.assertIsNone(play.parse_page(page(price=True)))
        self.assertIsNone(play.parse_page(page().replace(b'22 MB',b'')))

    def test_more_devices_arrow_is_not_the_install_target(self):
        self.s.pages = [split_page()]
        self.run_install()
        self.assertEqual(self.s.requests, ['input tap 44 69'])
        self.assertTrue(self.s.installed)
        viet = split_page(menu='Cài đặt trên các thiết bị khác', install='Cài đặt',
                          caption='Cài đặt trên máy tính bảng. Có thêm thiết bị.')
        self.assertEqual(play.parse_page(viet).bounds, (39,67,49,72))

    def test_ambiguous_or_remote_install_must_not_click(self):
        for raw in (split_page(more='Choose a device'), split_page(more='Select a device'),
                    split_page(more='Chọn thiết bị để cài đặt'), split_page(caption=''),
                    split_page(caption='Install on another device'),
                    split_page(arrow_box='[47,63][64,75]'), split_page(text_box='[0,0][100,100]'),
                    split_page(duplicate=True), split_page(checked=True),
                    split_page(menu='Install on more devices: phone'),
                    page(more='Install on more devices'), page(button='Install on more devices')):
            with self.subTest(raw=raw[-140:]):
                self.s.pages=[raw]
                with self.assertRaises(play.InstallUnavailable):
                    self.run_install()
                self.assertEqual(self.s.requests, [])

    def test_split_button_must_be_stable_and_not_prompt_for_sign_in(self):
        self.s.pages=[split_page(),split_page(text_box='[37,67][47,72]'),
                      split_page(more='Authentication is required. You need to sign in.')]
        with self.assertRaisesRegex(play.InstallUnavailable,'đăng nhập'):
            self.run_install()
        self.assertEqual(self.s.requests, [])

    def test_payment_login_approval_and_multiple_buttons_do_not_get_tapped(self):
        for xml in [page('$2.99'),page(more='Sign in'),page(more='Confirm your identity'),
                    page(more='Add a payment method'),page(more='Choose a device'),page(second=True),
                    page(more='Not compatible with this device'),page(more='Xác minh danh tính')]:
            with self.subTest(xml=xml[:20]):
                self.s.pages=[xml]
                with self.assertRaises(play.InstallUnavailable):
                    self.run_install()
                self.assertFalse(self.s.requests)

    def test_lost_listing_before_press(self):
        self.s.intents=[INTENT,INTENT,INTENT.replace(PKG,PKG+'.wrong')]
        with self.assertRaises(play.InstallUnavailable):
            self.run_install()
        self.assertFalse(self.s.requests)

    def test_stale_offer_and_timeout(self):
        self.s.intents=[INTENT.replace(PKG,PKG+'.wrong')]
        with self.assertRaises(play.InstallUnavailable):
            self.run_install()
        self.assertFalse(self.s.requests)
        self.s.intents=[INTENT]
        self.s.install_after=400
        with self.assertRaisesRegex(play.InstallUnavailable,'5 phút'):
            self.run_install()
        self.assertEqual(self.s.requests,['input tap 49 71'])

    def test_lost_install_tap_is_checked_and_repeated(self):
        real, lost = self.s.input, []
        def tap(event):
            if not lost:
                lost.append(event)
                self.s.unsure = True
            else:
                real(event)
        self.s.input = tap
        self.run_install()
        self.assertTrue(self.s.installed)
        self.assertEqual(len(self.s.requests), 1)
        self.assertLess(self.s.seconds, 60)

    def test_pending_is_not_clicked_again(self):
        self.s.pages=[page('Cancel',more='Pending')]
        self.s.when=0
        self.s.install_after=5
        self.run_install()
        self.assertTrue(self.s.installed)
        self.assertEqual(self.s.requests,[])

    def test_cancel_while_downloading(self):
        pause=self.s.pause
        def stop(seconds=0):
            if self.s.when is not None:
                raise devices._Cancelled()
            pause(seconds)
        self.s.pause=stop
        with self.assertRaises(devices._Cancelled):
            self.run_install()
        self.assertEqual(self.s.requests,['input tap 49 71'])

    def test_new_title_needs_fresh_identity_check(self):
        self.s.pages=[page(),page(title='Other'),page(more='Verify your account')]
        with self.assertRaises(play.InstallUnavailable):
            self.run_install()
        self.assertEqual(self.s.requests,[])


def installed_page(first='Update', second='Uninstall', more=None, enabled=True, others=True, extra=(), news='', device=()):
    """The listing of an installed app, read from a tablet: another device below it still offers Install."""
    root = E.Element('hierarchy', rotation='0')
    def node(parent, label='', box='[0,0][380,380]', kind='view.View', tap=False, on=True):
        return E.SubElement(parent, 'node', {'package': play.STORE, 'class': 'android.' + kind, 'text': '', 'content-desc': label,
                            'clickable': str(tap).lower(), 'enabled': str(on).lower(), 'password': 'false', 'bounds': box})
    def button(parent, label, box, inner, on=True):
        block = node(parent, box=box, tap=True, on=on)
        node(node(block, label, inner), label, inner, 'widget.TextView')
        node(block, box=box, kind='widget.Button')
    column = node(root, box='[31,20][231,380]')
    node(column, 'Moss QA', '[34,22][48,31]', 'widget.TextView', True)
    node(column, 'Moss Demo (Early Access)', '[34,31][162,45]', 'widget.TextView')
    node(column, '352 MB', '[49,50][63,61]')
    row = node(column, box='[31,61][231,77]')
    if first:
        button(row, first, '[34,65][64,77]', '[44,69][55,74]', enabled)
    if second:
        button(row, second, '[68,65][98,77]', '[76,69][90,74]')
    if others:
        node(column, 'Available on more devices', '[34,179][80,185]', 'widget.TextView')
        button(column, 'Install', '[211,193][231,205]', '[216,197][226,202]')
    if device:  # the same account has the app on another phone too
        node(column, 'Redmi 9', '[47,264][78,270]', 'widget.TextView')
        node(column, 'Installed', '[51,271][66,275]', 'widget.TextView')
        for i, words in enumerate(device):
            button(column, words, f'[{211 - 34 * i},263][{231 - 34 * i},275]', f'[{212 - 34 * i},267][{226 - 34 * i},272]')
    for i, words in enumerate(extra):  # apps that Play advertises beside the listing
        button(root, words, f'[320,{60 + 20 * i}][368,{76 + 20 * i}]', f'[330,{64 + 20 * i}][360,{72 + 20 * i}]')
    if news:
        node(column, news, '[34,205][90,211]', 'widget.TextView')
    if more:
        node(column, more, '[34,217][90,223]', 'widget.TextView')
    return E.tostring(root, encoding='utf8')


class UpdateGuest(Guest):
    """The app is installed. Play replaces it `install_after` seconds after the tap."""
    def __init__(self):
        super().__init__()
        self.pages = [installed_page()]
        self.install_after = 60
        self.missing = False  # Android has no package for a moment while it is replaced
    def shell(self, cmd, timeout=0):
        if cmd.startswith(f'dumpsys package {PKG} '):
            done = self.when is not None and self.seconds >= self.when + self.install_after
            if done and self.missing:
                self.missing = False
                return ''
            code, day = (547, '2026-12-28 09:00:00') if done else (532, '2026-12-18 18:00:05')
            return f'    versionCode={code} minSdk=24 targetSdk=36\n    lastUpdateTime={day}'
        return super().shell(cmd, timeout)


class UpdateTests(TestCase):
    def setUp(self):
        self.s = UpdateGuest()
        clock = patch.object(play.time, 'monotonic', side_effect=lambda: self.s.seconds)
        clock.start()
        self.addCleanup(clock.stop)
        self.notes = []

    def run_update(self):
        play.update(self.s, PKG, self.notes.append)

    def refused(self, words):
        with self.assertRaises(play.InstallUnavailable) as error:
            self.run_update()
        self.assertIn(words, str(error.exception))

    def test_update_is_pressed_once_and_waited_for(self):
        self.s.missing = True
        self.s.pages = [installed_page()] * 4 + [installed_page('Cancel', 'Open', more='12% of 352 MB')]
        self.run_update()
        self.assertEqual(self.s.requests, ['input tap 49 71'])
        self.assertGreaterEqual(self.s.seconds, self.s.when + 60)
        self.assertEqual(self.notes[-1], 'Đã cập nhật ứng dụng từ CH Play.')

    def test_only_update_beside_uninstall_counts(self):
        there = play.Action((34, 65, 64, 77), ((68, 65, 98, 77),))
        self.assertEqual(play.parse_update(installed_page()), there)
        self.assertEqual(play.parse_update(installed_page('Cập nhật', 'Gỡ cài đặt')), there)
        self.assertEqual(play.parse_update(installed_page('Ca\u0323\u0302p nha\u0323\u0302t', 'Gỡ cài đặt')), there)
        self.assertEqual(play.parse_update(installed_page('Uninstall', 'Update')),
                         play.Action((68, 65, 98, 77), ((34, 65, 64, 77),)))
        for offer in (installed_page('Open'), installed_page('Mở', 'Gỡ cài đặt')):
            self.assertEqual(play.parse_update(offer), 'none')
        for unsure in (installed_page(second=''), installed_page(enabled=False), installed_page('Open', extra=('Update',)),
                       installed_page('Open', extra=('Update', 'Update')), installed_page('Install', ''), b'', b'<hierarchy></hierarchy>', page()):
            self.assertIsNone(play.parse_update(unsure))
        self.assertEqual(play.parse_update(installed_page(extra=('Update', 'Install'))), there)
        self.assertEqual(play.parse_update(installed_page('Cancel', 'Open', more='12% of 352 MB')), 'pending')

    def test_buttons_for_another_device_are_never_used(self):
        there = play.Action((34, 65, 64, 77), ((68, 65, 98, 77),))
        for device in (('Uninstall',), ('Uninstall', 'Update')):
            self.assertEqual(play.parse_update(installed_page(device=device)), there)
            # The header has no Uninstall, or Play offers nothing for this phone: never fall back to the other one.
            for page_ in (installed_page('Update', '', device=device), installed_page('Open', '', device=device),
                          installed_page('', '', device=device), installed_page('Open', device=device)):
                self.assertNotIsInstance(play.parse_update(page_), play.Action)
        self.assertEqual(play.parse_update(installed_page('Open', device=('Uninstall',))), 'none')

    def test_notes_of_the_new_version_are_not_a_prompt(self):
        there = play.Action((34, 65, 64, 77), ((68, 65, 98, 77),))
        for words in ('Đăng nhập nhận quà 7 ngày', 'Sign in with Google added', 'Not enough space warning fixed'):
            self.assertEqual(play.parse_update(installed_page(more=words)), there)
            self.assertEqual(play.parse_update(installed_page('Open', more=words)), 'none')
            self.assertEqual(play.parse_update(installed_page('Cancel', 'Open', more=words, news="What's new")), 'pending')

    def test_no_update_on_play(self):
        self.s.pages = [installed_page('Open')]
        self.refused('chưa có bản mới')
        self.assertEqual(self.s.requests, [])
        self.assertLess(self.s.seconds, 20)

    def test_update_that_play_already_started_is_not_pressed(self):
        self.s.pages = [installed_page('Cancel', 'Open')]
        self.s.when, self.s.install_after = 0, 30
        self.run_update()
        self.assertEqual(self.s.requests, [])

    def test_wrong_page_sign_in_and_lost_focus_are_never_pressed(self):
        self.s.pages = [installed_page('Cancel', '', others=False, more='Verify your account')]
        self.refused('đăng nhập')
        self.s = UpdateGuest()
        self.s.intents = [INTENT.replace(PKG, 'vn.other.app')]
        self.refused('Không xác minh được đúng trang')
        self.s = UpdateGuest()
        self.s.foreground = lambda _: False
        self.refused('không còn ở phía trước')
        self.assertEqual(self.s.requests, [])

    def test_update_that_does_not_start_or_never_ends(self):
        self.s.install_after = 10 ** 6
        self.refused('không tải bản mới')
        self.assertLess(self.s.seconds, 120)
        self.s = UpdateGuest()
        self.s.install_after = 10 ** 6
        self.s.pages = [installed_page()] * 2 + [installed_page('Cancel', 'Open')]
        self.refused('Quá 15 phút')
        self.assertEqual(len(self.s.requests), 1)

    def test_update_tap_is_never_repeated_after_a_lost_connection(self):
        tap = self.s.input
        def lost(event):
            tap(event)
            self.s.unsure = True
            self.s.seconds += 60
        self.s.input, self.s.install_after = lost, 90
        self.s.pages = [installed_page()] * 6 + [installed_page('Cancel', 'Open')]
        self.run_update()
        self.assertEqual(len(self.s.requests), 1)

    def test_cancel_while_updating(self):
        pause = self.s.pause
        def stop(seconds=0):
            if self.s.when is not None:
                raise devices._Cancelled()
            pause(seconds)
        self.s.pause = stop
        with self.assertRaises(devices._Cancelled):
            self.run_update()
        self.assertEqual(len(self.s.requests), 1)
