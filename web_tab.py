"""Apps that are a web page: Chrome shows them in a Custom Tab on the app's own task, Android 9 to 16.

Pure parsers. Raw dumps, page contents and URLs stay out of the run log.
"""
from __future__ import annotations

from dataclasses import dataclass
import re
import xml.etree.ElementTree as ET


BROWSERS = {'com.android.chrome': 'Chrome', 'com.android.chromium': 'Chromium'}
_COMPONENTS = {f'{browser}/org.chromium.chrome.browser.customtabs.{name}'
               for browser in BROWSERS for name in ('CustomTabActivity', 'TranslucentCustomTabActivity')}


@dataclass(frozen=True)
class Tab:
    token: str
    component: str
    task: str

    @property
    def browser(self) -> str:
        return self.component.partition('/')[0]


def focused_tab(displays: str) -> Tab | None:
    focus = re.search(r'mCurrentFocus=Window\{\S+ u0 (\S+?)\}', displays)
    # Android 9 and 10 wrap the record: AppWindowToken{… token=Token{… ActivityRecord{…}}}.
    active = re.search(r'mFocusedApp=[^\r\n]*?\bActivityRecord\{([a-fA-F0-9]+) u0 (\S+) t(\d+)\}', displays)
    if not focus or not active or focus[1] != active[2] or active[2] not in _COMPONENTS:
        return None
    return Tab(*active.groups())


def hosted(tab: Tab, activities: str, package: str) -> bool:
    """The tab lies on the app's own task: an app that is a web page shown by the browser."""
    record = rf'ActivityRecord\{{{tab.token} u0 {re.escape(tab.component)} t{tab.task}'
    for part in re.split(r'(?m)^[ \t]*\* Hist +#\d+:[ \t]*', activities)[1:]:
        if re.match(record, part):
            task = re.search(r'(?m)^[ \t]*(?:root|front)OfTask=\w+ task=Task(?:Record)?\{[^}\n]+}', part)
            return bool(task and re.search(rf' #{tab.task} (?:.* )?A=(?:\d+:)?{re.escape(package)}[ }}]', task[0]))
    return False


def web_view(tree, browser: str):
    """The web page inside the browser's window, without its toolbar. None while it is empty."""
    for node in tree.iter('node') if tree is not None else ():
        if (node.get('package') == browser and node.get('class') == 'android.webkit.WebView'
                and node.get('visible-to-user') != 'false' and len(node)):
            return node
    return None


def cover(tree, page):
    """Add what the browser draws over the page (translate bar, 'Lưu mật khẩu?') as places not to tap."""
    parents = {child: parent for parent in tree.iter() for child in parent}
    skip, node = set(page.iter()), page
    while node is not None:
        skip.add(node)
        node = parents.get(node)
    for bounds in [n.get('bounds', '') for n in tree.iter('node') if n not in skip and n.get('visible-to-user') != 'false']:
        ET.SubElement(page, 'node', {'bounds': bounds, 'package': '', 'class': ''})


def error_page(tree) -> bool:
    """The browser's own page for a site that cannot be reached."""
    return any(re.search(r'\b(?:net::)?ERR_(?:INTERNET|NAME|CONNECTION|TIMED|ADDRESS|NETWORK|SSL|CERT|PROXY)_', node.get(key, ''))
               for node in tree.iter('node') for key in ('text', 'content-desc'))


def address(tree) -> str:
    """Host in the toolbar of the tab, '' when the app shows its page without one."""
    for node in tree.iter('node') if tree is not None else ():
        if node.get('resource-id', '').endswith(':id/url_bar') and node.get('text'):
            return re.sub(r'^\w+://|[/?#].*$|\s', '', node.get('text')).casefold()
    return ''
