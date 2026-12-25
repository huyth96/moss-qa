"""Apps that are web pages in Chrome. Record formats of Android 9 to 16, invented app and site."""
import unittest
import xml.etree.ElementTree as ET

import web_tab

APP = 'vn.moss.page'
CHROME = 'com.android.chrome/org.chromium.chrome.browser.customtabs.CustomTabActivity'
REC = f'ActivityRecord{{abc u0 {CHROME} t68}}'
WINDOW = f'  mCurrentFocus=Window{{1a u0 {CHROME}}}\n  mFocusedApp={REC}'
TASK = f"""    topResumedActivity={REC}
    * Hist  #1: {REC}
      Intent {{ act=android.intent.action.VIEW dat=https://moss.example/ cmp={CHROME} }}
      rootOfTask=false task=Task{{990 #68 type=standard A=10054:{APP} U=0 visible=true sz=2}}
    * Hist  #0: ActivityRecord{{def u0 {APP}/.LauncherActivity t68}}
      rootOfTask=true task=Task{{990 #68 type=standard A=10054:{APP} U=0 visible=true sz=2}}"""
TAB = web_tab.Tab('abc', CHROME, '68')


def node(kind, *children, **attrs):
    el = ET.Element('node', {'class': 'android.' + kind, 'package': 'com.android.chrome', 'bounds': '[0,0][100,100]',
                             **{key.replace('_', '-'): value for key, value in attrs.items()}})
    el.extend(children)
    return el


class TabTests(unittest.TestCase):
    def test_focused_tab(self):
        self.assertEqual((web_tab.focused_tab(WINDOW), TAB.browser), (TAB, 'com.android.chrome'))
        for other in (WINDOW.replace(CHROME, 'app/Popup', 1), WINDOW.replace('mFocusedApp=', 'previous='),
                      WINDOW.replace(CHROME, 'com.android.chrome/com.google.android.apps.chrome.Main'),
                      WINDOW.replace('com.android.chrome/', 'com.sec.android.app.sbrowser/')):
            with self.subTest(other=other):
                self.assertIsNone(web_tab.focused_tab(other))
        older = WINDOW.replace(REC, f'AppWindowToken{{51 token=Token{{9c {REC}}}}}')
        self.assertEqual(web_tab.focused_tab(older), TAB, 'Android 9 and 10')

    def test_tab_belongs_to_the_app_whose_task_it_is_on(self):
        self.assertTrue(web_tab.hosted(TAB, TASK, APP))
        self.assertTrue(web_tab.hosted(TAB, TASK.replace('\n', '\r\n'), APP))
        self.assertTrue(web_tab.hosted(TAB, TASK.replace(' U=0 visible=true sz=2}', '}'), APP), 'Android 14')
        self.assertTrue(web_tab.hosted(TAB, TASK.replace('rootOfTask', 'frontOfTask').replace('Task{990', 'TaskRecord{990')
                                       .replace('A=10054:', 'A='), APP), 'Android 9')
        for wrong in (TASK.replace(APP, APP + '2'), TASK.replace(APP, 'com.android.chrome'), TASK.replace('abc', 'eee'),
                      TASK.replace('#68', '#69'), ''):
            with self.subTest(wrong=wrong[:60]):
                self.assertFalse(web_tab.hosted(TAB, wrong, APP))


class PageTests(unittest.TestCase):
    def test_page_without_the_toolbar(self):
        page = node('webkit.WebView', node('widget.Button', text='Trang chủ'))
        bar = node('widget.EditText', resource_id='com.android.chrome:id/url_bar', text='https://Moss.Example/a?b')
        tree = node('widget.FrameLayout', bar, page)
        self.assertIs(web_tab.web_view(tree, 'com.android.chrome'), page)
        self.assertEqual(web_tab.address(tree), 'moss.example')
        self.assertIsNone(web_tab.web_view(node('widget.FrameLayout', node('webkit.WebView')), 'com.android.chrome'), 'still empty')
        self.assertEqual(web_tab.address(node('widget.FrameLayout', page)), '')
        self.assertIsNone(web_tab.web_view(None, 'com.android.chrome'))

    def test_what_lies_over_the_page_becomes_a_hole(self):
        page = node('webkit.WebView', node('widget.Button', text='Mua'))
        tree = node('widget.FrameLayout', page, node('widget.Button', text='Lưu', bounds='[60,0][100,20]'))
        web_tab.cover(tree, page)
        self.assertEqual([(n.get('package'), n.get('bounds')) for n in page][1:], [('', '[60,0][100,20]')])

    def test_error_page_of_the_browser(self):
        self.assertTrue(web_tab.error_page(node('webkit.WebView', node('view.View', text='net::ERR_INTERNET_DISCONNECTED'))))
        self.assertTrue(web_tab.error_page(node('webkit.WebView', node('view.View', content_desc='ERR_NAME_NOT_RESOLVED'))))
        self.assertFalse(web_tab.error_page(node('webkit.WebView', node('view.View', text='Error: nhập lại'))))


if __name__ == '__main__':
    unittest.main()
