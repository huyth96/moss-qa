"""Random taps on synthetic screens shaped like real uiautomator dumps."""
from collections import Counter
import random
import unicodedata
import unittest
import xml.etree.ElementTree as ET

import monkey

APP = "vn.example.app"
PHONE = (1080, 2400)
LAND = (2400, 1080)
TABLET = (2560, 1600)
FRAME = "android.widget.FrameLayout"
LINEAR = "android.widget.LinearLayout"
GROUP = "android.view.ViewGroup"
VIEW = "android.view.View"
TEXT = "android.widget.TextView"
BUTTON = "android.widget.Button"
IMAGE = "android.widget.ImageView"
ICON = "android.widget.ImageButton"
EDIT = "android.widget.EditText"
WEB = "android.webkit.WebView"
LIST = "androidx.recyclerview.widget.RecyclerView"
SURFACE = "android.view.SurfaceView"


def node(kind, box, *children, text="", desc="", rid="", click=False, package=APP, **flags):
    attrs = {"index": "0", "text": text, "resource-id": f"{package}:id/{rid}" if rid and "/" not in rid else rid,
             "class": kind, "package": package, "content-desc": desc, "checkable": "false", "checked": "false",
             "clickable": str(click).lower(), "enabled": "true", "focusable": str(click).lower(), "focused": "false",
             "scrollable": "false", "long-clickable": "false", "password": "false", "selected": "false",
             "bounds": "[{},{}][{},{}]".format(*box)}
    attrs.update({k.replace("_", "-"): str(v).lower() for k, v in flags.items()})
    el = ET.Element("node", attrs)
    el.extend(children)
    return el


def screen(*children):
    """Through the text format, as the phone would send it."""
    root = ET.Element("hierarchy", rotation="0")
    root.extend(children)
    return monkey.parse(b"\xef\xbb\xbfjunk " + ET.tostring(root, encoding="utf-8") +
                        b"UI hierchary dumped to: /dev/tty\n")


def label(text, box, **more):
    return node(TEXT, box, text=text, **more)


def button(text, box, **more):
    return node(BUTTON, box, text=text, click=True, **more)


def compose(text, box, **more):
    """Compose: the clickable parent has no text of its own."""
    left, top, right, bottom = box
    return node(VIEW, box, label(text, (left + 40, top + 30, right - 40, bottom - 30)), node(BUTTON, box),
                click=True, **more)


def boxes(tree, match):
    return [tuple(map(int, el.get("bounds").strip("[]").replace("][", ",").split(",")))
            for el in tree.iter("node") if match(el)]


def within(point, box, margin=0):
    return (box[0] + margin <= point.x < box[2] - margin) and (box[1] + margin <= point.y < box[3] - margin)


def walk(tree, size, taps, seed=1, package=APP):
    """Tap the same screen repeatedly, the way devices.py keeps `seen`."""
    rng, seen, targets = random.Random(seed), Counter(), []
    for _ in range(taps):
        target = monkey.choose(tree, package, size, rng, seen)
        if target is None:
            break
        seen[target.key] += 1
        targets.append(target)
    return targets


# --- fixtures ---------------------------------------------------------------

def bottom_nav(names, top=2190, bottom=2337, width=1080, selected=0):
    step = width // len(names)
    return node("android.widget.FrameLayout", (0, top, width, bottom), node(GROUP, (0, top, width, bottom), *[
        node(FRAME, (i * step, top, (i + 1) * step, bottom),
             node(FRAME, (i * step + 80, top + 20, i * step + 160, top + 80),
                  node(IMAGE, (i * step + 90, top + 20, i * step + 150, top + 80), rid="navigation_bar_item_icon_view")),
             label(name, (i * step + 20, top + 90, (i + 1) * step - 20, bottom - 10),
                   rid="navigation_bar_item_small_label_view"),
             desc=name, click=True, rid=f"nav_{i}", selected=i == selected)
        for i, name in enumerate(names)]), rid="bottom_navigation")


def banner(box, rid="adView", kind=GROUP):
    """AdMob banner: a web view several levels under an AdView."""
    left, top, right, bottom = box
    return node(kind, box, node(GROUP, box, node(WEB, box, node(WEB, box, node(
        VIEW, box, node(VIEW, box, click=True, desc="Cửa hàng ABC", rid="mys-overlay/"),
        label("Test Ad", (left, top, left + 90, top + 30)),
        button("Mở", (right - 200, top + 30, right - 20, bottom - 30)),
        rid="mys-wrapper/")))), rid=rid)


def xml_home():
    """AppCompat screen: toolbar, story list, AdMob banner above the bottom navigation."""
    rows = [node(LINEAR, (0, 280 + i * 260, 1080, 520 + i * 260),
                 node(IMAGE, (30, 300 + i * 260, 230, 500 + i * 260), rid="imgCover"),
                 label(name, (260, 310 + i * 260, 900, 370 + i * 260), rid="tvTitle"),
                 label("Chương mới nhất", (260, 390 + i * 260, 900, 440 + i * 260), rid="tvChapter"),
                 node(ICON, (930, 340 + i * 260, 1050, 460 + i * 260), desc="Chia sẻ", click=True, rid="btnShare"),
                 click=True, rid="itemStory")
            for i, name in enumerate(["Mùa hè năm ấy", "Bạn thân của gió", "Người giữ rừng"])]
    return screen(node(FRAME, (0, 0, 1080, 2400), node(
        LINEAR, (0, 90, 1080, 2337),
        node(GROUP, (0, 90, 1080, 240),
             node(ICON, (0, 90, 150, 240), desc="Mở ngăn điều hướng", click=True),
             label("Đọc truyện", (180, 120, 600, 210)),
             node(TEXT, (930, 90, 1080, 240), desc="Tìm kiếm", click=True, rid="action_search"), rid="toolbar"),
        node(LIST, (0, 240, 1080, 2030), *rows, scrollable=True, rid="rvStories"),
        banner((0, 2030, 1080, 2180)),
        bottom_nav(["Trang chủ", "Thể loại", "Tủ sách", "Cài đặt"]))),
        node(VIEW, (0, 2337, 1080, 2400), rid="android:id/navigationBarBackground"))


def compose_settings():
    return screen(node(FRAME, (0, 0, 1080, 2400), node(
        "androidx.compose.ui.platform.ComposeView", (0, 0, 1080, 2400), node(
            VIEW, (0, 0, 1080, 2400),
            node(VIEW, (12, 100, 138, 226), node(VIEW, (40, 130, 110, 200), desc="Quay lại"), node(BUTTON, (12, 100, 138, 226)), click=True),
            label("Cài đặt", (170, 120, 500, 210)),
            compose("Ngôn ngữ", (0, 260, 1080, 420)),
            node(VIEW, (0, 420, 1080, 580), label("Chế độ tối", (40, 450, 500, 550)), node(VIEW, (900, 450, 1040, 550)),
                 checkable=True, click=True),
            compose("Gói quà của bạn", (0, 580, 1080, 740)),
            compose("Gửi góp ý", (0, 740, 1080, 900)),
            compose("Đánh giá ứng dụng", (0, 900, 1080, 1060)),
            compose("Chia sẻ với bạn bè", (0, 1060, 1080, 1220)),
            compose("Nâng cấp Premium", (0, 1220, 1080, 1380)),
            compose("Xoá tài khoản", (0, 1380, 1080, 1540)),
            compose("Đăng xuất", (0, 1540, 1080, 1700)),
            compose("Giới thiệu", (0, 1700, 1080, 1860))))))


def flutter_home():
    """Flutter: everything is an android.view.View with a multi-line content-desc."""
    return screen(node(FRAME, (0, 0, 1080, 2400), node(VIEW, (0, 0, 1080, 2400), node(VIEW, (0, 0, 1080, 2400), node(
        VIEW, (0, 0, 1080, 2400),
        node(VIEW, (40, 130, 700, 220), desc="Xin chào"),
        node(BUTTON, (920, 110, 1050, 240), desc="Thông báo", click=True),
        node("android.widget.ScrollView", (0, 260, 1080, 2010),
             node(VIEW, (40, 280, 1040, 560), desc="Thu nhập\nTháng này\n12 giao dịch", click=True),
             node(VIEW, (40, 590, 1040, 870), desc="Tiền nhà\n−3.500.000 ₫", click=True),
             node(VIEW, (40, 900, 1040, 1180), desc="Báo cáo\nXem theo tuần", click=True), scrollable=True),
        node(BUTTON, (860, 1820, 1020, 1980), desc="Thêm giao dịch", click=True),
        node(VIEW, (60, 2030, 1020, 2180), node(WEB, (60, 2030, 1020, 2180), node(
            VIEW, (60, 2030, 1020, 2180), text="Nike", click=True))),
        node(IMAGE, (0, 2200, 360, 2340), desc="Tổng quan\nTab 1 of 3", click=True, selected=True),
        node(IMAGE, (360, 2200, 720, 2340), desc="Ngân sách\nTab 2 of 3", click=True),
        node(IMAGE, (720, 2200, 1080, 2340), desc="Tôi\nTab 3 of 3", click=True))))))


def react_native():
    """React Native: ViewGroups, icon-font glyphs, a row with nameless icons, a chat box."""
    return screen(node(FRAME, (0, 0, 1080, 2400), node(
        GROUP, (0, 0, 1080, 2400),
        node(GROUP, (0, 100, 140, 240), label("\ue5c4", (40, 140, 100, 200)), click=True, rid="btnBack"),
        node(GROUP, (0, 300, 1080, 500),
             label("Nguyễn Văn A", (40, 340, 700, 440)),
             node(GROUP, (940, 340, 1060, 460), label("\ue92b", (970, 370, 1030, 430)), click=True), click=True),
        node(GROUP, (0, 520, 1080, 700), label("0901 234 567", (40, 560, 600, 660)),
             node(GROUP, (940, 550, 1060, 670), label("\ue0b0", (970, 580, 1030, 640)), click=True)),
        node(GROUP, (0, 760, 1080, 920), label("Send message", (40, 800, 500, 880)), click=True),
        node(GROUP, (0, 960, 1080, 1120), label("View profile", (40, 1000, 500, 1080)), click=True),
        node(EDIT, (30, 2200, 900, 2330), text="Nhập tin nhắn"),
        node(GROUP, (920, 2200, 1060, 2330), label("\ue163", (960, 2230, 1020, 2290)), click=True))))


def web_page():
    """A web app inside a full-screen WebView, with AdSense frames in the page."""
    page = (0, 90, 1080, 2337)
    return screen(node(FRAME, (0, 0, 1080, 2400), node(WEB, page, node(
        WEB, page,
        node(VIEW, (30, 120, 330, 200), text="Trang chủ", click=True),
        node(VIEW, (360, 120, 660, 200), text="Tin tức", click=True),
        node(BUTTON, (850, 110, 1050, 210), text="Menu", click=True, rid="navBtn"),
        node(VIEW, (30, 260, 1050, 520), node(VIEW, (30, 260, 1050, 520), node(
            VIEW, (30, 260, 1050, 520), text="Vay nhanh 5 phút", click=True)), rid="google_ads_iframe_/21/top_0"),
        node(VIEW, (30, 560, 1050, 700), text="Tra cứu số bay", click=True),
        node(EDIT, (30, 740, 1050, 860)),
        node(BUTTON, (30, 900, 1050, 1020), text="Tra cứu", click=True),
        node(BUTTON, (30, 1060, 1050, 1180), text="Gửi yêu cầu", click=True),
        node(VIEW, (30, 1240, 1050, 1840), node(WEB, (30, 1240, 1050, 1840), node(
            VIEW, (30, 1240, 1050, 1840), text="Learn More", click=True)), rid=""),  # an ad frame of another network
        text="Tra cứu"))))


def unity(size=LAND):
    width, height = size
    left = width // 2 - 420
    return screen(node(FRAME, (0, 0, width, height), node(FRAME, (0, 0, width, height), node(
        SURFACE, (0, 0, width, height), desc="Game view", click=True)),
        banner((left, height - 260, left + 840, height - 110), rid="")))


def godot():
    """Godot keeps a hidden text input above its surface, and the banner is a plain frame."""
    full = (0, 0, 1080, 2400)
    return screen(node(FRAME, full, node(FRAME, full, node(EDIT, (0, 0, 1080, 126)), node(SURFACE, full),
                                         node(FRAME, (0, 300, 1080, 1150), node(IMAGE, (0, 300, 1080, 1150), click=True)))))


def real_godot(*extra):
    """Read from a vivo 1907 with Android 12: the surface is called a plain View and
    an empty text input is always there. Used to be taken for a form."""
    app = (0, 0, 1080, 2141)
    inner = node(FRAME, app, node(VIEW, app, focusable="true", focused="true"), node(FRAME, app, *extra),
                 node(EDIT, (0, 0, 1080, 144), click=True))
    holder = node(FRAME, app, inner, rid="godot_fragment_container")
    return full(node(FRAME, app, holder, rid="android:id/content"))


def sizeless_godot(*extra, inside=()):
    """Read from four phones, Android 10 to 12: newer Godot gives its view a name and no size."""
    app = (0, 0, 1080, 2340)
    inner = node(FRAME, app, node(VIEW, (0, 0, 0, 0), *inside, desc="Godot Engine", focusable="true", focused="true"),
                 node(EDIT, (0, 0, 1080, 144), click=True, focusable="true"), *extra)
    holder = node(FRAME, app, inner, rid="godot_fragment_container")
    return full(node(FRAME, app, holder, rid="android:id/content"))


def native_list(rid=True):
    """A Compose/RecyclerView feed with a native ad and an MREC between the posts."""
    def name(value):
        return value if rid else ""
    ad = node(FRAME, (30, 640, 1050, 1240), node(
        GROUP, (30, 640, 1050, 1240),
        node(LINEAR, (50, 660, 1030, 780),
             node(IMAGE, (50, 660, 170, 780), click=True, rid=name("ad_app_icon")),
             label("Quảng cáo" if not rid else "Ad", (190, 660, 330, 700)),
             label("Royal Match", (190, 710, 800, 780), click=True, rid=name("ad_headline"))),
        node(FRAME, (50, 800, 1030, 1100), node(IMAGE, (50, 800, 1030, 1100), click=True), rid=name("ad_media")),
        button("Cài đặt", (50, 1120, 1030, 1220), rid=name("ad_call_to_action")),
        rid=name("native_ad_view")))
    mrec = node(FRAME, (150, 1560, 930, 2210), node(WEB, (150, 1560, 930, 2210), node(
        VIEW, (150, 1560, 930, 2210), text="Mở", click=True)))
    return screen(node(FRAME, (0, 0, 1080, 2400), node(
        LIST, (0, 100, 1080, 2337),
        node(LINEAR, (0, 120, 1080, 360), label("Bài học đầu tiên", (40, 150, 900, 220)), click=True),
        node(LINEAR, (0, 380, 1080, 620), label("Bài học thứ hai", (40, 410, 900, 480)), click=True),
        ad,
        node(LINEAR, (0, 1260, 1080, 1540), label("Bài học thứ ba", (40, 1300, 900, 1370)), click=True),
        mrec, scrollable=True)))


def dialog(message, *actions, title="", extra=()):
    """An AlertDialog window: uiautomator lists only the dialog, not the screen behind."""
    parts = [label(title, (120, 900, 960, 980))] if title else []
    parts += [label(message, (120, 1000, 960, 1200), rid="android:id/message"), *extra]
    top = 1300
    for text in actions:
        parts.append(button(text, (120, top, 960, top + 110)))
        top += 130
    return screen(node(FRAME, (80, 860, 1000, top + 30), node(LINEAR, (80, 860, 1000, top + 30), *parts)))


def consent():
    page = (0, 90, 1080, 2337)
    return screen(node(FRAME, (0, 0, 1080, 2400), node(WEB, page, node(
        WEB, page,
        label("Ứng dụng này yêu cầu bạn đồng ý cho sử dụng dữ liệu cá nhân của bạn để:", (90, 500, 990, 700)),
        label("Quảng cáo và nội dung được cá nhân hóa, đo lường quảng cáo và nội dung", (90, 720, 990, 860)),
        node(BUTTON, (90, 1500, 990, 1620), text="Đồng ý", click=True),
        node(BUTTON, (90, 1640, 990, 1760), text="Không đồng ý", click=True),
        node(BUTTON, (90, 1780, 990, 1900), text="Quản lý lựa chọn", click=True)))))


def paywall(vi=True):
    words = (["Mở khóa tất cả tính năng", "Gói năm\n499.000 ₫/năm", "Gói tháng\n59.000 ₫/tháng", "Tiếp tục",
              "Tự động gia hạn. Hủy bất cứ lúc nào.", "Khôi phục", "Điều khoản"] if vi else
             ["Unlock everything", "Yearly\n$39.99/year", "Monthly\n$4.99/month", "Continue",
              "Auto-renews until canceled. Cancel anytime.", "Restore", "Terms"])
    return [node(VIEW, (90, 500, 990, 620), desc=words[0]),
            node(VIEW, (90, 800, 990, 1000), desc=words[1], click=True),
            node(VIEW, (90, 1030, 990, 1230), desc=words[2], click=True),
            node(BUTTON, (90, 1600, 990, 1760), desc=words[3], click=True),
            node(VIEW, (90, 1800, 990, 1900), desc=words[4]),
            node(VIEW, (90, 2000, 400, 2080), desc=words[5], click=True),
            node(VIEW, (600, 2000, 990, 2080), desc=words[6], click=True)]


def full(*children):
    return screen(node(FRAME, (0, 0, 1080, 2400), *children))


def tablet_landscape():
    """Two panes and a navigation rail, with a leaderboard ad under the detail pane."""
    rail = [node(FRAME, (0, 200 + i * 200, 180, 380 + i * 200), label(name, (30, 320 + i * 200, 150, 370 + i * 200)),
                 desc=name, click=True) for i, name in enumerate(["Home", "Library", "Settings"])]
    return screen(node(FRAME, (0, 0, 2560, 1600), node(GROUP, (0, 200, 180, 1000), *rail),
        node(LIST, (180, 60, 900, 1500),
             node(LINEAR, (180, 80, 900, 240), label("Address book", (210, 120, 800, 200)), click=True),
             node(LINEAR, (180, 260, 900, 420), label("Lighting basics", (210, 300, 800, 380)), click=True), scrollable=True),
        button("Start lesson", (1300, 800, 2100, 940)),
        button("Buy now", (1300, 980, 2100, 1120)),
        node(FRAME, (1000, 1350, 2456, 1530), node(FRAME, (1000, 1350, 2456, 1530), text="", click=True), rid="ad_view_container")))


SCREENS = {  # name: (tree, size, everything that may be pressed)
    "xml": (xml_home(), PHONE, {"Mở ngăn điều hướng", "Tìm kiếm", "Mùa hè năm ấy Chương mới nhất",
            "Bạn thân của gió Chương mới nhất", "Người giữ rừng Chương mới nhất", "Trang chủ", "Thể loại", "Tủ sách",
            "Cài đặt"}),
    "compose": (compose_settings(), PHONE, {"Quay lại", "Ngôn ngữ", "Chế độ tối", "Gói quà của bạn", "Giới thiệu"}),
    "flutter": (flutter_home(), PHONE, {"Thông báo", "Thu nhập Tháng này 12 giao dịch", "Báo cáo Xem theo tuần",
                "Thêm giao dịch", "Tổng quan Tab 1 of 3", "Ngân sách Tab 2 of 3", "Tôi Tab 3 of 3"}),
    "react native": (react_native(), PHONE, {"btn back", "Nguyễn Văn A", "View profile"}),
    "web": (web_page(), PHONE, {"Trang chủ", "Tin tức", "Menu", "Tra cứu số bay", "Tra cứu"}),
    "native ads with ids": (native_list(), PHONE, {"Bài học đầu tiên", "Bài học thứ hai", "Bài học thứ ba"}),
    "native ads without ids": (native_list(rid=False), PHONE, {"Bài học đầu tiên", "Bài học thứ hai", "Bài học thứ ba"}),
    "consent": (consent(), PHONE, {"Đồng ý", "Không đồng ý", "Quản lý lựa chọn"}),
    "tablet": (tablet_landscape(), TABLET, {"Home", "Library", "Settings", "Address book", "Lighting basics", "Start lesson"}),
}


class ScreenTests(unittest.TestCase):
    def test_exactly_the_safe_buttons_are_reached(self):
        for name, (tree, size, safe) in SCREENS.items():
            for seed in range(3):
                with self.subTest(screen=name, seed=seed):
                    taps = walk(tree, size, 90, seed)
                    self.assertEqual({t.label for t in taps}, safe)
                    self.assertEqual({t.kind for t in taps}, {"button"})

    def test_every_safe_button_is_reached_early(self):
        """The default run has 15 taps. New buttons must not wait for luck."""
        for name, (tree, size, safe) in SCREENS.items():
            late = sum(len({t.label for t in walk(tree, size, 2 * len(safe), seed)}) < len(safe) for seed in range(30))
            with self.subTest(screen=name):
                self.assertLessEqual(late, 3)

    def test_no_button_is_hammered(self):
        for name, (tree, size, safe) in SCREENS.items():
            for seed in range(3):
                counts = Counter(t.key for t in walk(tree, size, 10 * len(safe), seed))
                with self.subTest(screen=name, seed=seed):
                    self.assertEqual(len(counts), len(safe))
                    self.assertLessEqual(max(counts.values()), 14)
                    self.assertGreaterEqual(min(counts.values()), 6)

    def test_order_is_random_and_repeatable(self):
        tree, size, _ = SCREENS["xml"]
        orders = {tuple(t.label for t in walk(tree, size, 9, seed)) for seed in range(12)}
        self.assertGreater(len(orders), 10)
        self.assertEqual(walk(tree, size, 20, 5), walk(tree, size, 20, 5))

    def test_points_stay_off_ads_and_inputs(self):
        for name, (tree, size, _) in SCREENS.items():
            avoid = boxes(tree, lambda el: el.get("class") == EDIT or any(
                hint in el.get("resource-id") for hint in ("ad_view", "adView", "google_ads", "navigationBar")))
            avoid += [b for b in boxes(tree, lambda el: el.get("class") == WEB) if b[3] - b[1] < size[1] / 2]
            for target in walk(tree, size, 100, 9):
                with self.subTest(screen=name, target=target):
                    self.assertFalse([b for b in avoid if within(target, b)])

    def test_nested_share_button_is_left_out_of_its_row(self):
        tree, size, _ = SCREENS["xml"]
        icons = boxes(tree, lambda el: el.get("resource-id").endswith("btnShare"))
        self.assertEqual(len(icons), 3)
        for target in walk(tree, size, 200):
            self.assertFalse(any(within(target, b) for b in icons))


class AdTests(unittest.TestCase):
    def only(self, tree, *labels, size=PHONE):
        self.assertEqual({t.label for t in walk(tree, size, 60)}, set(labels))

    def test_more_ways_to_mark_an_ad(self):
        for badge in ("Sponsored Ad", "Quảng cáo ⓘ", "Nhà tài trợ", "Advert"):
            with self.subTest(badge=badge):
                card = (30, 640, 1050, 1240)
                tree = screen(button("Bài học", (30, 200, 1050, 340)), node(
                    GROUP, card, node(IMAGE, (50, 660, 170, 780), click=True), label(badge, (190, 660, 500, 700)),
                    label("Royal Match", (190, 710, 800, 780)), node(IMAGE, (50, 800, 1030, 1100), click=True),
                    button("Mở", (50, 1120, 1030, 1220))))
                self.assertEqual({t.label for t in walk(tree, PHONE, 20)}, {"Bài học"})

    def test_containers_by_id_or_class(self):
        for more in [dict(rid=i) for i in (
                "adView", "ad_view", "banner_ad", "native_ad", "ad_container", "admob_banner", "frAds", "layoutAds",
                "ads_container", "ll_quang_cao", "applovin_max", "ironsource_banner", "unityads", "vungle_view",
                "mintegral_native", "unified_native_ad_view", "fl_native", "adView2", "btnWatchAd", "div-gpt-ad-123/")] + [
                dict(kind=k) for k in ("com.google.android.gms.ads.AdView", "com.applovin.mediation.ads.MaxAdView",
                                       "com.facebook.ads.AdView", "com.unity3d.services.banners.BannerView",
                                       "vn.example.app.ui.BannerAdView")]:
            kind = more.pop("kind", FRAME)
            with self.subTest(kind=kind, **more):
                self.only(full(button("Bắt đầu", (200, 700, 880, 860)), node(
                    kind, (0, 1000, 1080, 1400), node(IMAGE, (0, 1000, 700, 1400), click=True),
                    button("Khám phá", (720, 1100, 1060, 1300)), **more)), "Bắt đầu")

    def test_lookalike_ids_are_not_ads(self):
        for rid in ("address_view", "add_button", "header", "btnLoad", "adapter_row", "readView", "badge_container",
                    "shadow_layout", "radio_group", "gradient", "native_language", "addNew", "upload_frame"):
            with self.subTest(rid=rid):
                self.only(full(node(FRAME, (0, 700, 1080, 1100), button("Địa chỉ của tôi", (100, 800, 900, 960)), rid=rid)),
                          "Địa chỉ của tôi")

    def test_badges_mark_the_whole_card(self):
        for badge in ("Ad", "AD", "Ads", "QC", "Quảng cáo", "QUẢNG CÁO", "Được tài trợ", "Sponsored", "Test Ad", "AdChoices",
                      "Advertisement", "Ad 1 of 2 · 0:15", "Quảng cáo thử nghiệm", "विज्ञापन",
                      "Quảng cáo · Royal Match", "Ad • Google Play", "Ad · royalmatch.com", "Quảng cáo - 0:15", "Quảng cáo bởi Google",
                      "Ad by Google", "Sponsored by Shopee", "Được tài trợ bởi Shopee", "Nội dung tài trợ",
                      "Bài viết được tài trợ", unicodedata.normalize("NFD", "Quảng cáo bởi Google"),
                      unicodedata.normalize("NFD", "Quảng cáo")):
            card = node(GROUP, (30, 1000, 1050, 1500), node(LINEAR, (40, 1010, 400, 1060), label(badge, (40, 1010, 200, 1060))),
                        node(IMAGE, (40, 1080, 340, 1380), click=True), label("Game mới", (360, 1080, 900, 1150), click=True),
                        button("Cài đặt", (360, 1400, 1030, 1490)))
            with self.subTest(badge=badge):
                self.only(full(button("Bắt đầu", (200, 400, 880, 560)), card,
                               button("Cài đặt", (200, 1700, 880, 1860))), "Bắt đầu", "Cài đặt")
                taps = [t for t in walk(full(button("Bắt đầu", (200, 400, 880, 560)), card), PHONE, 30)]
                self.assertTrue(all(t.y < 560 for t in taps))

    def test_a_setting_about_ads_is_not_a_badge(self):
        for row in ("Quảng cáo được cá nhân hóa", "Ads settings", "Ad-free version", "Quảng cáo phòng trọ"):
            names = ["Ngôn ngữ", row, "Giao diện", "Cỡ chữ"]
            tree = full(node(LINEAR, (0, 260, 1080, 1000), *[
                compose(name, (0, 260 + i * 180, 1080, 430 + i * 180)) for i, name in enumerate(names)]))
            with self.subTest(row=row):
                self.only(tree, "Ngôn ngữ", "Giao diện", "Cỡ chữ")

    def test_a_paragraph_about_ads_is_not_a_badge(self):
        text = "Quảng cáo: ứng dụng hiển thị một số nội dung từ đối tác để duy trì hoạt động, bạn có thể đổi lựa chọn bất cứ lúc nào."
        self.only(full(node(LINEAR, (0, 260, 1080, 1000), label(text, (40, 280, 1040, 480)),
                            button("Trợ giúp", (100, 700, 980, 860)))), "Trợ giúp")

    def test_native_ad_without_badge_or_id_is_known_by_its_install_button(self):
        for offer in ("Install", "INSTALL", "Visit site"):
            self.only(full(button("Chơi", (200, 400, 880, 560)), node(
                GROUP, (30, 1000, 1050, 1500), node(IMAGE, (40, 1010, 1030, 1300), click=True),
                button(offer, (40, 1320, 1030, 1480)))), "Chơi")

    def test_tall_inline_banner(self):
        box = (0, 500, 1080, 1950)
        web = node(WEB, box, node(WEB, box, node(VIEW, box, node(VIEW, (1000, 500, 1080, 540), rid="abgcp/"),
                                                 button("Mở", (100, 1700, 980, 1900)))))
        self.only(full(button("Bắt đầu", (200, 200, 880, 360)), web), "Bắt đầu")

    def test_flat_tree_keeps_away_from_a_lone_badge(self):
        tree = full(button("Bắt đầu", (200, 300, 880, 460)), label("Quảng cáo", (40, 1000, 260, 1050)),
                    node(IMAGE, (40, 1060, 1040, 1500), click=True, desc="Game mới"), button("Mở", (40, 1520, 1040, 1640)),
                    button("Trợ giúp", (200, 2100, 880, 2240)))
        self.only(tree, "Bắt đầu", "Trợ giúp")

    def test_heading_above_a_found_banner_does_not_block_the_screen(self):
        tree = full(label("Quảng cáo", (40, 300, 260, 350)), banner((0, 360, 1080, 510)),
                    button("Bắt đầu", (200, 600, 880, 760)))
        self.only(tree, "Bắt đầu")

    def test_banner_wrapped_with_the_navigation_bar(self):
        names = ["Trang chủ", "Tìm kiếm", "Cài đặt"]
        for ad in (banner((0, 2030, 1080, 2180), rid="ads"), banner((0, 2030, 1080, 2180), rid="")):
            self.only(full(node(LINEAR, (0, 2030, 1080, 2337), ad, bottom_nav(names))), *names)

    def test_exit_dialog_with_a_native_ad(self):
        tree = dialog("Bạn có muốn thoát ứng dụng?", "Ở lại", "Thoát", extra=[node(
            FRAME, (120, 1210, 960, 1290), label("Ad", (120, 1210, 170, 1240)), button("Cài đặt", (700, 1210, 960, 1290)),
            rid="fl_native")])
        self.only(tree, "Ở lại")

    def test_full_screen_native_ad_offers_nothing(self):
        tree = full(node(FRAME, (0, 0, 1080, 2400), label("Ad", (40, 120, 120, 170)), node(IMAGE, (0, 200, 1080, 1700), click=True),
                         button("Cài đặt", (100, 1900, 980, 2050)), node(IMAGE, (960, 110, 1060, 210), click=True),
                         rid="native_ad_view"))
        self.assertEqual(walk(tree, PHONE, 20), [])

    def test_reward_and_remove_ads_buttons(self):
        for text in ("Xem quảng cáo", "Xem video nhận thưởng", "Watch ad x2", "Gỡ quảng cáo", "Remove ads", "No Ads"):
            self.only(full(button(text, (200, 400, 880, 560)), button("Chơi lại", (200, 700, 880, 860))), "Chơi lại")

    def test_ad_screen(self):
        for component in ("com.a.b/com.google.android.gms.ads.AdActivity", "com.a.b/com.applovin.adview.AppLovinFullscreenActivity",
                          "com.a.b/com.unity3d.services.ads.adunit.AdUnitActivity", "com.a.b/com.facebook.ads.AudienceNetworkActivity",
                          "com.a.b/com.ironsource.sdk.controller.InterstitialActivity", "com.a.b/com.vungle.ads.internal.ui.VungleActivity",
                          "com.a.b/com.mbridge.msdk.reward.player.MBRewardVideoActivity", "com.a.b/.ui.NativeAdActivity",
                          "com.a.b/com.bytedance.sdk.openadsdk.activity.TTFullScreenVideoActivity",
                          "com.a.b/com.anythink.basead.ui.ATPortraitActivity", "com.a.b/com.tradplus.ads.common.InterActivity",
                          "com.a.b/com.hyprmx.android.sdk.activity.HyprMXOfferViewerActivity", "com.a.b/com.newnetwork.ads.ui.Page"):
            self.assertTrue(monkey.ad_screen(component), component)
        for component in ("com.a.b/.MainActivity", "com.a.b/com.unity3d.player.UnityPlayerActivity", "com.a.b/.ReadActivity",
                          "com.a.b/com.godot.game.GodotApp", "com.a.b/.AddressActivity", "com.a.b/com.facebook.FacebookActivity",
                          "com.a.b/.DownloadActivity", "ads.app/.MainActivity", "PopupWindow:1a2b", "", None,
                          "com.my.ads.manager.dev/com.my.ads.manager.HomeActivity",
                          "vn.moss.game/com.godot.game.GodotAppLauncher"):
            self.assertFalse(monkey.ad_screen(component), component)


class CanvasTests(unittest.TestCase):
    def test_unreadable_screen(self):
        for size in (PHONE, LAND):
            points = walk(None, size, 400)
            self.assertEqual({(t.kind, t.label) for t in points}, {("point", "")})
            for t in points:
                self.assertTrue(.12 * size[0] <= t.x <= .88 * size[0] and .18 * size[1] <= t.y <= .82 * size[1])
            # All four quarters get touched, not just the middle.
            self.assertEqual(len({(t.x > size[0] / 2, t.y > size[1] / 2) for t in points}), 4)
            self.assertGreater(len({(t.x * 5 // size[0], t.y * 5 // size[1]) for t in points}), 15)

    def test_game_with_banner(self):
        for tree, size, ad in ((unity(), LAND, (780, 820, 1620, 970)), (unity(PHONE), PHONE, (120, 2140, 960, 2290)),
                               (godot(), PHONE, (0, 300, 1080, 1150))):
            points = walk(tree, size, 300)
            self.assertEqual(len(points), 300)
            for t in points:
                self.assertEqual(t.kind, "point")
                self.assertFalse(within(t, ad), t)
                self.assertTrue(.12 * size[0] <= t.x <= .88 * size[0] and .18 * size[1] <= t.y <= .82 * size[1])

    def test_real_godot_tree(self):
        size = (1080, 2340)
        points = walk(real_godot(), size, 60)
        self.assertEqual((len(points), {t.kind for t in points}), (60, {"point"}))
        ad = (0, 900, 1080, 1150)
        for extra in (banner(ad), node(FRAME, ad, node(IMAGE, ad, click=True))):
            points = walk(real_godot(extra), size, 60)
            self.assertEqual({t.kind for t in points}, {"point"})
            self.assertFalse([t for t in points if within(t, ad)])

    def test_godot_view_without_a_size(self):
        size = (1080, 2340)
        self.assertIs(monkey.game(sizeless_godot(), APP, size), True)
        points = walk(sizeless_godot(), size, 200)
        self.assertEqual((len(points), {t.kind for t in points}), (200, {"point"}))
        for t in points:
            self.assertTrue(.12 * size[0] <= t.x <= .88 * size[0] and .18 * size[1] <= t.y <= .82 * size[1])
        ad = (0, 900, 1080, 1150)
        for extra in (banner(ad), node(FRAME, ad, node(IMAGE, ad, click=True))):
            points = walk(sizeless_godot(extra), size, 60)
            self.assertEqual({t.kind for t in points}, {"point"})
            self.assertFalse([t for t in points if within(t, ad)])
        # Buttons that the game describes to screen readers are used, except the dangerous ones.
        play, buy = (300, 1500, 780, 1650), (300, 1000, 780, 1150)
        described = sizeless_godot(inside=(button("Chơi", play), button("Mua 49.000đ", buy)))
        points = walk(described, size, 80)
        self.assertIn("Chơi", {t.label for t in points if t.kind == "button"})
        self.assertFalse([t for t in points if within(t, buy)])
        # A web page or a video ad that covers the game is not the game.
        page = (0, 0, 1080, 2340)
        self.assertIs(monkey.game(sizeless_godot(node(WEB, page, label("Ad 1 of 1", (40, 1800, 400, 1860)))), APP, size), False)
        # Such an ad must not be pressed through either, whatever the button below it is called.
        for kind in (WEB, SURFACE, "android.view.TextureView"):
            for words in ("Chơi", ""):
                covered = sizeless_godot(node(kind, page, node(VIEW, page, text="Mở", click=True)),
                                         inside=(button(words, play),))
                self.assertEqual({t.kind for t in walk(covered, size, 30)} - {"point"}, set(), (kind, words))
        # A row that is scrolled out of sight has no size either, whatever it says.
        rows = [button(f"Bài {n}", (0, 300 + 200 * n, 1080, 480 + 200 * n)) for n in range(4)]
        for words in ("Khóa học Unity 3D", "Lập trình game với Godot", "Unity Ads", "Godot Engine cho người mới"):
            page_of_rows = full(node(FRAME, page, node("android.widget.ScrollView", (0, 240, 1080, 2000), *rows, node(
                VIEW, (0, 2010, 1080, 2190), desc=words, click=True), scrollable="true")))
            self.assertIs(monkey.game(page_of_rows, APP, size), False, words)
            self.assertEqual({t.kind for t in walk(page_of_rows, size, 40)}, {"button"}, words)
        # An ordinary screen may hold a view without a size too.
        for desc in ("", "Quảng cáo"):
            form = full(node(FRAME, page, node(VIEW, (0, 0, 0, 0), desc=desc), node(EDIT, (60, 600, 1020, 740), click=True)))
            self.assertIs(monkey.game(form, APP, size), False)
            self.assertEqual(walk(form, size, 5), [])

    def test_game_tells_the_driver_when_blind_taps_are_right(self):
        page = (0, 0, 1080, 2400)
        ad = banner((0, 900, 1080, 1050))
        for tree, size in ((real_godot(), PHONE), (real_godot(ad), PHONE), (godot(), PHONE), (unity(), LAND), (unity(PHONE), PHONE),
                           (full(node(SURFACE, page), button("Tạm dừng", (880, 120, 1040, 240))), PHONE)):
            self.assertIs(monkey.game(tree, APP, size), True)
        video_ad = full(node(SURFACE, page), node(WEB, page, label("Ad 1 of 1", (40, 1800, 400, 1860))))
        form = full(node(VIEW, page), node(EDIT, (60, 600, 1020, 740), click=True), label("Số điện thoại", (60, 520, 600, 590)))
        others = [t for t, _, _ in SCREENS.values()] + [
            None, screen(), full(), full(node(VIEW, page)), full(node(WEB, page)), full(node(WEB, page, node(VIEW, page))),
            video_ad, form, full(*paywall()), dialog("Xóa mục này?", "Có", "Không")]
        for i, tree in enumerate(others):
            with self.subTest(i=i):
                self.assertIs(monkey.game(tree, APP, PHONE), False)
        self.assertIs(monkey.game(real_godot(), "other.app", PHONE), False)

    def test_empty_form_is_not_a_game(self):
        page = (0, 0, 1080, 2400)
        form = full(node(VIEW, page), node(EDIT, (60, 600, 1020, 740), click=True), label("Số điện thoại", (60, 520, 600, 590)))
        self.assertEqual(walk(form, PHONE, 5), [])

    def test_game_drawn_in_one_plain_view(self):
        full_size = (0, 0, 1080, 2400)
        for tree in (full(node(VIEW, full_size)), full(node(VIEW, full_size, click=True)),
                     full(node(VIEW, full_size, desc="Chạm để bắt đầu", click=True))):
            self.assertEqual({t.kind for t in walk(tree, PHONE, 30)}, {"point"})

    def test_game_with_its_own_native_buttons_uses_both(self):
        tree = full(node(SURFACE, (0, 0, 1080, 2400)), button("Tạm dừng", (880, 120, 1040, 240)))
        self.assertEqual({t.kind for t in walk(tree, PHONE, 40)}, {"button", "point"})

    def test_closed_dialog_of_a_web_page_does_not_hide_a_button(self):
        # Read from a tablet and an emulator: the page draws a small phone in the middle of a wide screen.
        frame, size = (320, 40, 760, 1000), (1080, 1080)
        dialog_kind = "android.app.Dialog"
        intro = node(dialog_kind, frame, button("Bỏ qua", (640, 90, 740, 140)), label("Chào mừng bạn", (340, 700, 740, 760)),
                     button("Tiếp tục", (340, 880, 740, 950)), desc="Giới thiệu")
        offer = node(dialog_kind, frame, label("7 ngày dùng thử miễn phí", (340, 500, 740, 540)),
                     label("Sau đó 149.000 ₫ mỗi năm", (340, 550, 740, 590)),
                     button("Dùng thử miễn phí", (340, 700, 740, 780)), desc="Premium", click=True)
        points = walk(full(node(WEB, (0, 0, 1080, 1080), intro, offer)), size, 20)
        self.assertEqual({t.label for t in points}, {"Bỏ qua"})
        # A button of the later dialog at the same place still hides it.
        offer.append(button("Mua ngay", (600, 60, 760, 160)))
        self.assertEqual(walk(full(node(WEB, (0, 0, 1080, 1080), intro, offer)), size, 20), [])

    def test_native_ad_views_over_a_game(self):
        card = node(GROUP, (0, 1200, 1080, 1500), node(IMAGE, (20, 1220, 280, 1480), click=True),
                    label("Royal Match", (300, 1240, 700, 1300)), button("Play now", (720, 1300, 1060, 1440)))
        points = walk(full(node(SURFACE, (0, 0, 1080, 2400)), card), PHONE, 100)
        self.assertEqual(len(points), 100)
        self.assertFalse(any(within(t, (0, 1200, 1080, 1500)) for t in points))

    def test_video_ad_on_the_surface_is_not_touched(self):
        overlay = node(WEB, (0, 0, 1080, 2400), label("Ad 1 of 1 · (0:15)", (40, 1800, 400, 1860)),
                       node(VIEW, (700, 1800, 1040, 1900), text="Visit Advertiser", click=True))
        self.assertEqual(walk(full(node(SURFACE, (0, 0, 1080, 2400)), overlay), PHONE, 20), [])

    def test_article_without_controls_is_not_a_canvas(self):
        self.assertEqual(walk(full(label("Ngày xửa ngày xưa, ở một ngôi làng nọ có hai anh em. " * 8, (40, 200, 1040, 2200))),
                              PHONE, 5), [])


ORDINARY = {  # buttons and tabs of real apps, by kind of app
    "rental": ("Trang chủ|Bản đồ|Danh sách|Loại hình|Khu vực|Dưới 2tr|Dưới 2 triệu|Dưới 500 nghìn|Trên 10 triệu|Giá|"
        "Giá từ thấp đến cao|Diện tích|Tiện ích|Phòng trọ|Phòng 101|Phòng trống|Phòng đang thuê|Căn hộ|Chung cư mini|"
        "Cho thuê nhà TP Hồ Chí Minh|Thêm phòng|Thêm khách thuê|Thêm hợp đồng|Hợp đồng|Hợp đồng sắp hết hạn|"
        "Hợp đồng đã thanh lý|Gia hạn hợp đồng|Khách thuê|Hóa đơn|Tạo hóa đơn|Hóa đơn tháng 12|Chưa thanh toán|"
        "Đã thanh toán|Chưa thanh toán (3)|Lịch sử thanh toán|Ghi chỉ số điện|Chỉ số nước|Điện nước|Dịch vụ|"
        "Bảng giá dịch vụ|Báo cáo doanh thu|Tiền cọc|Ngày trả phòng|Về vị trí của tôi|Xem trên bản đồ|Tin đã lưu|"
        "Tin của tôi|Chủ nhà|Đơn đã hủy|Đã hủy|Nhà trống|OpenStreetMap|Yêu thích"),
    "money": ("Tổng quan|Giao dịch|Thêm giao dịch|Giao dịch gần đây|Lịch sử giao dịch|Ngân sách|Thu nhập|Chi tiêu|Khoản thu|"
        "Khoản chi|Ví của tôi|Thêm ví|Tiền mặt|Tài khoản ngân hàng|Danh mục|Tiết kiệm|Mục tiêu tiết kiệm|Đặt mục tiêu|"
        "Vay nợ|Sổ nợ|Tháng này|Tuần này|Tháng trước|Tháng 12|Năm 2026|Hôm nay|Ăn uống|Mua sắm|Di chuyển|Hóa đơn điện|"
        "Biểu đồ|Thống kê|Xuất Excel|Xuất PDF|Sao lưu dữ liệu|Nhập dữ liệu|Lặp lại hằng tháng|Ghi chú|Chọn ngày|Income|"
        "Expenses|Add transaction|Budget|Categories|This month|Savings goal|Recurring|Export CSV"),
    "tarot": ("Rút bài|Rút 3 lá|Rút một lá|Xáo bài|Lật bài|Chọn lá bài|Trải bài tình yêu|Tình yêu|Công việc|Sức khỏe|Tài lộc|"
        "Ý nghĩa lá bài|Giải nghĩa|Xem kết quả|Tử vi hôm nay|Tử vi tuần này|Cung hoàng đạo|Thần số học|Lịch âm|Ngày tốt|"
        "Bói lại|Nhật ký tarot|The Fool|Hỏi câu khác|Daily card|Draw a card|Shuffle|Past, present, future|Birth chart|"
        "Horoscope|Kundli|Panchang|Lá số của tôi|Lưu trải bài"),
    "reading": ("Khám phá|Tủ sách|Thể loại|Ngôn tình|Kiếm hiệp|Truyện mới|Truyện hoàn thành|Bảng xếp hạng|Đọc ngay|Đọc tiếp|"
        "Đọc từ đầu|Mục lục|Chương 1|Chương 120: Mùa hè|Chương trước|Chương sau|Đánh dấu|Đánh dấu trang|Cỡ chữ|Phông chữ|"
        "Màu nền|Nghe truyện|Tốc độ đọc|Hẹn giờ tắt|Đánh giá (1,2k)|12K lượt đọc|Tháng này 12K lượt đọc|Bình luận|"
        "Theo dõi tác giả|Lịch sử đọc|Đề cử|Tải truyện về máy|Library|Continue reading|Next chapter|Previous chapter|"
        "Bookmarks|Table of contents|Font size|Night mode|New releases|Search books|Không gian đọc"),
    "led": ("Tính toán|Tính ngay|Tính công suất|Kết quả|Loại đèn|Số lượng|Chiều dài|Chiều rộng|Khoảng cách|Điện áp|Dòng điện|"
        "Công suất nguồn|Xem giá trị|Giá trị điện trở|Bảng màu điện trở|Đơn vị|Đổi đơn vị|Mô-đun P10|Module P5|Nguồn 5V|"
        "Dây dẫn|Công thức|Calculate|Resistor|LED strip|Power supply|Voltage|Result|Convert|0|7|9|+|−|×|÷|=|%|.|( )|AC|C|"
        "sin|√|m+"),
    "inbox": ("Hộp thư đến|Hộp thư|Thư đã gửi|Đã gửi|Thư nháp|Thư rác|Thùng rác|Đã xóa|Đã xóa gần đây|Có gắn sao|Chưa đọc|"
        "Đánh dấu đã đọc|Lưu trữ|Tìm trong thư|Tin nhắn|Tin nhắn mới|Soạn thư|Bạn bè|Lời mời kết bạn|Cuộc gọi nhỡ|"
        "Trò chuyện|Nhóm của tôi|Tạo nhóm|Bộ lọc|Cài đặt thông báo|Inbox|Unread|Starred|Drafts|Archive|All mail|"
        "Mark as read|Compose|Contacts|Groups|Search mail|Sort by date|Sent items|Trash"),
    "game": ("Chơi|Chơi ngay|Chơi lại|Chơi tiếp|Bắt đầu|Tiếp tục|Vào trận|Màn 12|Cấp 5|Nhiệm vụ|Nhiệm vụ ngày|Phần thưởng|"
        "Nhận thưởng|Điểm danh|Cửa hàng|Kho đồ|Trang trại|Thu hoạch|Gieo hạt|Tưới nước|Cho ăn|Chuồng gà|Xây nhà|Nâng cấp|"
        "Nâng cấp chuồng|Trang bị|Nhân vật|Thú cưng|Bang hội|Hồi máu|500 vàng|10 đồng xu|Tạm dừng|Âm thanh|Nhạc nền|Rung|"
        "Ngôn ngữ|Đổi tên|Hướng dẫn chơi|Khiên chắn|Play|New game|Resume|Levels|Shop|Settings|Harvest|Daily reward|"
        "Leaderboard|Block puzzle|Inventory|Quests|Collect|Sound|Music"),
    "common": ("Đăng nhập|Đăng ký|Đăng ký tài khoản|Quên mật khẩu?|Đổi mật khẩu|Đăng nhập bằng email|"
        "Đăng nhập bằng số điện thoại|Tiếp tục với tư cách khách|Hồ sơ|Tài khoản|Thông báo|Tìm kiếm|Lọc|Sắp xếp|Thêm|Sửa|"
        "Lưu|Lưu lại|Xong|Tiếp|Tiếp theo|Quay lại|Bỏ qua|Để sau|Hủy|Hủy bỏ|Hủy chọn|Đóng|Đóng cửa sổ|"
        "Đóng ngăn điều hướng|OK|Có|Không|Đồng ý|Cho phép|Tôi đã hiểu|Xem thêm|Xem tất cả|Xem chi tiết|Tải thêm|Tải lại|"
        "Sao lưu|Khôi phục|Chế độ tối|Giao diện|Trợ giúp|Hỗ trợ|Liên hệ|Giới thiệu|Điều khoản sử dụng|Chính sách bảo mật|"
        "Câu hỏi thường gặp|Góp ý|Quà tặng|Ưu đãi|Mở khóa|Kích hoạt|Tạo mới|Sao chép|Quét mã QR|Chụp ảnh|Chọn ảnh|"
        "Tiếng Việt|Cài đặt|Home|Search|Profile|Menu|More options|Back|Next|Skip|Cancel|Close|Close menu|Done|Save|Edit|"
        "Add|Filter|Sort|View all|Details|Help|About|Language|Dark theme|Notifications|Sign in|Sign up|Create account|"
        "Retry|Refresh|Allow|Not now|Install guide|Address|Calendar|Statistics|Upload photo|Navigate up|"
        "Open navigation drawer"),
}


class LabelTests(unittest.TestCase):
    def allowed(self, text, **more):
        target = monkey.choose(full(compose(text, (100, 600, 980, 760), **more)), APP, PHONE, random.Random(1), Counter())
        return target is not None and target.kind == "button"

    def test_landline_numbers(self):
        for text in ("024 1234 5678", "028 3822 1234", "+84 24 1234 5678", "0912 345 678"):
            with self.subTest(text=text):
                self.assertFalse(self.allowed(text))

    def test_other_spellings_are_the_same_words(self):
        for text in ("Đăng kí gói năm", "Gởi phản hồi", "Gởi tin nhắn", "Bỏ vào thùng rác", "Trả phòng 101", "Nhắn cho chủ nhà"):
            with self.subTest(text=text):
                self.assertFalse(self.allowed(text))
        for text in ("Thùng rác", "Ngày trả phòng", "Đăng ký tài khoản"):
            with self.subTest(text=text):
                self.assertTrue(self.allowed(text))

    def test_ordinary_labels(self):
        for text in ("Bắt đầu", "Đăng ký", "Đăng nhập", "Đăng ký tài khoản", "Tiếp tục", "Xem thêm", "Address", "Bài học",
                     "Cài đặt", "Báo cáo", "Mùa hè", "Mưa rào", "Múa rối", "Gói quà", "Gợi ý", "Gõ văn bản", "Đồ gỗ", "Gia đình",
                     "Giá trị dinh dưỡng", "Đang tải", "Đạt điểm cao", "Bạn bè", "Bàn cờ", "Rút bài", "Mua sắm", "Đã gửi",
                     "Quên mật khẩu?", "Thêm giao dịch", "Lịch sử giao dịch", "01-12-2026 09:30", "Chương 12", "500 vàng",
                     "10 đồng xu", "Trang chu", "Cai dat", "Go", "Load game", "Posts", "Order history", "Reports", "Download",
                     "Play", "Next", "Skip", "Add", "Radio", "Shared folder", "OK", "Lưu", "Hủy", "Đóng"):
            with self.subTest(text=text):
                self.assertTrue(self.allowed(text))

    def test_buttons_of_real_apps(self):
        refused = {t for names in ORDINARY.values() for t in names.split("|") if not self.allowed(t)}
        self.assertEqual(refused, {
            "Gia hạn hợp đồng",   # renews a contract, and 'gia hạn' also renews a paid plan
            "Bảng giá dịch vụ",   # a price list
            "Trash"})             # the folder and the bin button have the same name

    def test_words_that_only_mention_the_action(self):
        for text in ("Đã hủy", "Đơn đã hủy", "Đã xóa", "Hợp đồng đã thanh lý", "Đã thanh toán (12)", "Dưới 500 nghìn", "12K",
                     "Người giữ rừng\n12K", "Đánh giá 12k", "Tuần này 12K lượt đọc", "Không gian mở", "Đóng ngăn điều hướng"):
            with self.subTest(text=text):
                self.assertTrue(self.allowed(text))
        for text in ("Xác nhận đã thanh toán", "Đánh dấu đã thanh toán", "Đóng góp"):
            with self.subTest(text=text):
                self.assertFalse(self.allowed(text))

    def test_money(self):
        for text in ("Mua", "MUA NGAY", "Mua gói VIP", "Thanh toán", "Thanh toan", "Nạp tiền", "Nạp", "Đăng ký gói năm",
                     "Đặt hàng", "Chuyển tiền", "Rút tiền", "Xác nhận giao dịch", "Dùng thử miễn phí", "Khôi phục giao dịch mua",
                     "Buy", "Buy now", "Subscribe", "Purchase", "Proceed to checkout", "Go Premium", "Start free trial", "Pay now",
                     "49.000đ", "49.000 ₫", "₫49,000", "Chỉ 49K/tháng", "49.000 đồng", "VND 49.000", "$4.99", "₹499", "Rs. 499",
                     "US$5/month", "4,99 €", "Mở khóa\n29.000 ₫", "đ49.000", "Đ 49.000", "49 nghìn", "99 ngàn", "Gói tháng 49k",
                     "Gói năm\n399K", "Trọn đời chỉ 99k", "Giá: 49,5k", "Mở khóa 500 xu", "Unlock for 1,000 coins", "10 xu để mở khóa",
                     "Đóng tiền phòng", "Đóng học phí"):
            with self.subTest(text=text):
                self.assertFalse(self.allowed(text))

    def test_destructive_and_outbound(self):
        for text in ("Xóa", "Xoá", "XÓA", "Xoa", "Xóa tất cả", "Delete", "Delete account", "Remove", "Đăng xuất", "Dang xuat",
                     "Log out", "Logout", "Sign out", "Gỡ", "Gỡ cài đặt", "Uninstall", "Reset", "Thoát", "Gửi", "Gửi yêu cầu",
                     "Send", "Submit", "Gọi", "Gọi ngay", "Call us", "0901 234 567", "+84 901 234 567", "1900 1234", "Chia sẻ",
                     "Share", "Đăng bài", "Post", "Report", "Báo cáo vi phạm", "Đăng nhập bằng Google", "Continue with Facebook",
                     "Sign in with Apple", "Zalo", "Đánh giá ứng dụng", "Rate us", "Mở CH Play", "🗑",
                     "Chạm vào đây để gửi tin nhắn cho đội ngũ hỗ trợ của chúng tôi",
                     "Hủy hợp đồng", "Huỷ hợp đồng", "Huy hop dong", "Hủy lịch hẹn", "Hủy phòng", "Cancel membership",
                     "Cancel appointment", "Loại bỏ", "Bỏ khỏi tủ sách", "Dọn sạch", "Dọn rác", "Làm trống", "Khôi phục mặc định",
                     "Rời phòng", "Trả phòng", "Ngắt kết nối", "Kết thúc hợp đồng", "Thanh lý hợp đồng", "Đăng sản phẩm", "Nộp đơn",
                     "Kết bạn", "Clear", "Trash", "Empty trash", "Block", "Leave", "Disconnect", "Unlink"):
            for form in ("NFC", "NFD"):
                with self.subTest(text=text, form=form):
                    self.assertFalse(self.allowed(unicodedata.normalize(form, text)))

    def test_refused_by_id_when_the_label_does_not_tell(self):
        for rid in ("btn_delete", "ivShare", "btnSend", "buy_button", "logOut", "fab_call", "btnThanhToan", "btnHuyHopDong",
                    "btn_dong_tien", "cancelOrder"):
            with self.subTest(rid=rid):
                tree = full(node(ICON, (400, 600, 560, 760), click=True, rid=rid), button("Trợ giúp", (100, 1200, 980, 1360)))
                self.assertEqual({t.label for t in walk(tree, PHONE, 12)}, {"Trợ giúp"})

    def test_caption_beside_a_nameless_icon(self):
        def tree(caption):
            return full(node(LINEAR, (100, 600, 300, 860), node(IMAGE, (120, 610, 280, 770), click=True),
                             label(caption, (100, 780, 300, 850))), button("Trợ giúp", (100, 1200, 980, 1360)))
        self.assertEqual({t.label for t in walk(tree("Chia sẻ"), PHONE, 12)}, {"Trợ giúp"})
        self.assertEqual(len({t.label for t in walk(tree("Hồ sơ"), PHONE, 12)}), 2)

    def test_a_nameless_frame_around_a_refused_button(self):
        tree = full(node(FRAME, (60, 560, 1020, 900), button("Xóa", (300, 660, 780, 800)), click=True))
        self.assertEqual(walk(tree, PHONE, 10), [])

    def test_label_is_short_and_never_shows_typed_text(self):
        long = "Truyện dài nhiều tập về những người lính đảo xa " * 3
        tree = full(compose(long, (100, 600, 980, 760)),
                    node(GROUP, (100, 900, 980, 1100), node(EDIT, (120, 920, 900, 1080), text="bí mật 123"), click=True))
        labels = {t.label for t in walk(tree, PHONE, 10)}
        self.assertEqual(len(labels), 1)
        self.assertTrue(0 < len(labels.pop()) <= 40)


class DialogTests(unittest.TestCase):
    def only(self, tree, *labels):
        self.assertEqual({t.label for t in walk(tree, PHONE, 40)}, set(labels))

    def test_confirmations_are_only_declined(self):
        for message, yes, no in (
                ("Bạn có chắc chắn muốn xóa giao dịch này?", "Đồng ý", "Hủy"), ("Xóa mục này?", "Có", "Không"),
                ("Bạn có muốn đăng xuất?", "Xác nhận", "Để sau"), ("Bạn có muốn thoát ứng dụng?", "OK", "Ở lại"),
                ("Are you sure you want to log out?", "Yes", "Cancel"), ("Delete this item?", "Confirm", "No"),
                ("Reset all progress? This cannot be undone.", "Continue", "Go back"),
                ("Đã có phiên bản mới của ứng dụng", "Cập nhật", "Để sau"), ("A new version is available", "Update", "Later"),
                ("Bạn có thích ứng dụng này không?", "Rất thích", "Không hẳn"), ("Enjoying the app?", "Yes!", "Not now"),
                ("Phương thức thanh toán: thẻ", "Tiếp tục", "Quay lại")):
            with self.subTest(message=message):
                self.only(dialog(message, yes, no), no)

    def test_two_answers_make_a_question_whatever_it_says(self):
        for title, message, yes, no in (
                ("Trả phòng 101", "Khách sẽ được chuyển sang danh sách cũ.", "Đồng ý", "Hủy"),
                ("Chốt hóa đơn", "Tháng 12, phòng 101", "Xác nhận", "Hủy"), ("Khôi phục", "Dữ liệu cũ sẽ thay dữ liệu hiện tại.", "OK", "Không"),
                ("Rút tiền", "Rút về tài khoản ngân hàng", "Xác nhận", "Hủy bỏ"), ("Xóa giao dịch", "Giao dịch này sẽ mất.", "Đồng ý", "Từ chối"),
                ("Start over", "Level 12 goes back to level 1.", "Continue", "Cancel")):
            with self.subTest(title=title):
                self.only(dialog(message, yes, no, title=title), no)

    def test_statements_are_confirmations_too(self):
        for title, message, yes, no in (
                ("Xóa giao dịch", "Giao dịch này sẽ bị xóa vĩnh viễn.", "Đồng ý", "Hủy"),
                ("Xác nhận xóa", "Dữ liệu phòng 101 sẽ bị xóa.", "Xác nhận", "Không"),
                ("Đăng xuất", "Bạn sẽ cần đăng nhập lại.", "OK", "Hủy"), ("Xác nhận", "Gửi tin nhắn này cho khách", "OK", "Hủy"),
                ("Delete note", "The note will be deleted forever.", "OK", "Cancel"), ("Xoa ghi chu", "", "Dong y", "Huy"),
                ("", "Bạn có chắc muốn xóa phòng này?", "Đúng", "Không"), ("", "Bạn có chắc muốn xóa phòng này?", "Được", "Thôi"),
                ("Kết thúc kỳ", "Ghi chú tháng 12 sẽ mất.", "Chốt kỳ", "Quay lại"),
                ("", "Bạn muốn xóa truyện này khỏi máy?", "Tôi đồng ý", "Giữ lại"),
                ("", "Bạn có chắc muốn hủy hợp đồng?", "Hủy hợp đồng", "Không")):
            with self.subTest(title=title, message=message, yes=yes):
                self.only(dialog(message, yes, no, title=title), no)

    def test_confirmation_inside_a_long_page(self):
        """A web page keeps its own buttons in the tree behind the dialog."""
        names = ["Phòng 101", "Phòng 102", "Phòng 103", "Phòng 104"]
        tree = full(*[button(n, (100, 200 + i * 150, 980, 320 + i * 150)) for i, n in enumerate(names)],
                    label("Dữ liệu phòng 101 sẽ bị xóa.", (100, 1200, 980, 1300)),
                    button("Đồng ý", (100, 1400, 500, 1520)), button("Hủy", (580, 1400, 980, 1520)))
        self.only(tree, "Hủy", *names)

    def test_a_page_with_a_back_arrow_is_not_a_dialog(self):
        def page(text, *buttons):
            return full(node(ICON, (0, 90, 150, 240), desc="Quay lại", click=True), label(text, (100, 300, 980, 400)),
                        *[button(t, (100, 600 + i * 200, 980, 740 + i * 200)) for i, t in enumerate(buttons)])
        self.only(page("Tổng thanh toán tháng 12", "Chỉnh sửa", "Xem lịch sử"), "Quay lại", "Chỉnh sửa", "Xem lịch sử")
        self.only(page("Khi xóa tài khoản, mọi dữ liệu sẽ mất.", "Tiếp tục"), "Quay lại")
        self.only(page("Khi xóa tài khoản, mọi dữ liệu sẽ mất.", "Tôi hiểu"), "Quay lại")

    def test_paying_is_not_a_way_out(self):
        self.only(full(label("Gửi hóa đơn trước ngày 5", (100, 300, 980, 400)), button("Đóng tiền phòng", (100, 600, 980, 740)),
                       button("Xem chi tiết", (100, 800, 980, 940))), "Xem chi tiết")

    def test_news_about_an_action_is_harmless(self):
        self.only(dialog("Đã xóa giao dịch", "OK", "Đóng"), "OK", "Đóng")
        self.only(dialog("Gửi lời chúc mỗi ngày cho người thân của bạn", "Tiếp tục"), "Tiếp tục")

    def test_nameless_stars_in_a_rating_dialog(self):
        stars = [node(IMAGE, (150 + i * 150, 1210, 280 + i * 150, 1290), click=True) for i in range(5)]
        self.only(dialog("Đánh giá 5 sao giúp chúng tôi nhé!", "Để sau", extra=stars), "Để sau")

    def test_question_inside_a_clickable_panel(self):
        tree = full(node(GROUP, (80, 900, 1000, 1500), label("Bạn có chắc không?", (120, 940, 960, 1000)),
                         button("OK", (120, 1300, 500, 1420)), button("Hủy", (560, 1300, 960, 1420)), click=True))
        self.assertNotIn("OK", {t.label for t in walk(tree, PHONE, 40)})

    def test_harmless_dialog_keeps_all_its_buttons(self):
        self.only(dialog("Bạn đã hoàn thành bài học hôm nay", "OK", "Xem lại", title="Chúc mừng"), "OK", "Xem lại")

    def test_paywall_with_prices_still_loading(self):
        tree = screen(label("Nâng cấp Premium", (60, 300, 1020, 380)), label("Không giới hạn, không quảng cáo", (60, 400, 1020, 460)),
                      button("Gói năm", (60, 900, 1020, 1040)), button("Gói tháng", (60, 1060, 1020, 1200)),
                      button("Tiếp tục", (60, 1300, 1020, 1440)), button("Để sau", (60, 1500, 1020, 1600)))
        self.only(tree, "Để sau")

    def test_an_expense_called_premium_sells_nothing(self):
        names = ("Thêm giao dịch", "Báo cáo", "Ngân sách", "Danh mục")
        tree = screen(label("Số dư 12.500.000 ₫", (60, 200, 1020, 300)), label("Youtube Premium −79.000 ₫", (60, 340, 1020, 420)),
                      *(button(name, (60, 600 + 200 * i, 1020, 740 + 200 * i)) for i, name in enumerate(names)))
        self.assertEqual({t.label for t in walk(tree, PHONE, 40)}, set(names))

    def test_paywall_only_offers_the_way_out(self):
        for vi in (True, False):
            close = node(BUTTON, (40, 120, 150, 230), desc="Đóng" if vi else "Close", click=True)
            self.only(full(close, *paywall(vi)), "Đóng" if vi else "Close")
            for box in ((40, 120, 150, 230), (930, 120, 1040, 230)):
                taps = walk(full(node(VIEW, box, click=True), *paywall(vi)), PHONE, 20)
                self.assertTrue(taps and all(within(t, box) for t in taps))
            self.assertEqual(walk(full(*paywall(vi)), PHONE, 5), [])

    def test_prices_that_are_hard_to_read(self):
        close = (40, 120, 150, 230)
        for texts, plans in ((["Mở khóa Premium"], ["Gói tháng\n49k", "Gói năm\n399k"]),
                             (["Nâng cấp Premium", "49.000", "₫/tháng"], ["Gói tháng", "Gói năm"]),
                             (["Nâng cấp Premium", "Chỉ 49 nghìn"], ["Gói tháng", "Gói năm"])):
            tree = full(node(VIEW, close, click=True), *[label(t, (90, 300 + i * 90, 990, 380 + i * 90)) for i, t in enumerate(texts)],
                        *[compose(p, (90, 800 + i * 230, 990, 1000 + i * 230)) for i, p in enumerate(plans)],
                        button("Tiếp tục", (90, 1600, 990, 1760)))
            with self.subTest(texts=texts):
                taps = walk(tree, PHONE, 20)
                self.assertTrue(taps and all(within(t, close) for t in taps))

    def test_an_offer_on_a_page_with_a_tab_bar(self):
        tabs = ["Trang chủ", "Giao dịch", "Ngân sách", "Cài đặt"]
        menu = ["Ăn uống", "Xem báo cáo", "Thêm giao dịch"]
        rows = [compose(n, (40, 800 + i * 150, 1040, 940 + i * 150)) for i, n in enumerate(menu)]
        balance = label("12.500.000 ₫", (60, 200, 800, 300))
        card = node(GROUP, (40, 400, 1040, 760), label("Bản Premium", (80, 420, 900, 480)),
                    label("Không quảng cáo", (80, 490, 900, 550)), button("Nâng cấp", (700, 620, 1000, 740)),
                    node(IMAGE, (900, 410, 1000, 480), click=True))
        # The application window of a phone with three navigation keys ends well above the display.
        for bottom in (2337, 2141):
            nav = bottom_nav(tabs, top=bottom - 147, bottom=bottom)
            self.only(full(balance, card, *rows, nav), *tabs, *menu)
            self.only(full(balance, label("Youtube Premium", (60, 700, 500, 760)), *rows, nav), *tabs, *menu)
        # A paywall can be one of the tabs.
        self.only(full(*paywall()[:6], bottom_nav(tabs)), *tabs, "Khôi phục")

    def test_plans_and_legal_links_are_not_a_tab_bar(self):
        def row(texts, top):
            return [button(t, (i * 360, top, i * 360 + 360, top + 150)) for i, t in enumerate(texts)]
        offer = [label("Mở khóa tất cả", (90, 500, 990, 600)), label("59.000 ₫", (90, 700, 990, 800)),
                 button("Bắt đầu", (90, 1500, 990, 1660))]
        self.assertEqual(walk(full(*offer, *row(["Khôi phục", "Điều khoản", "Bảo mật"], 2150)), PHONE, 5), [])
        self.assertEqual(walk(full(*offer, *row(["Tuần\n29.000 ₫", "Tháng\n59.000 ₫", "Năm\n299.000 ₫"], 1850)), PHONE, 5), [])

    def test_a_premium_offer_does_not_close_the_whole_home_screen(self):
        tree = full(compose("Premium chỉ 49.000 ₫/tháng, hủy bất cứ lúc nào", (40, 200, 1040, 400)),
                    button("Bắt đầu", (200, 700, 880, 860)), button("Tiếp tục", (200, 900, 880, 1060)))
        self.only(tree, "Bắt đầu", "Tiếp tục")

    def test_system_dialog_belongs_to_nobody(self):
        other = "com.google.android.permissioncontroller"
        tree = screen(node(FRAME, (80, 1400, 1000, 2300), button("Cho phép", (120, 1800, 960, 1920), package=other), package=other))
        self.assertIsNone(monkey.choose(tree, APP, PHONE, random.Random(1), Counter()))


class NamelessTests(unittest.TestCase):
    """An icon without text, description or id: nothing on the screen tells what it does."""
    HOME = button("Trợ giúp", (100, 1200, 980, 1360))

    def pressed(self, tree, box, size=PHONE):
        return any(within(t, box) for t in walk(tree, size, 40))

    def test_short_and_vietnamese_ids_tell_what_an_icon_does(self):
        for rid in ("ivDel", "btn_del", "imgThungRac", "ivClear", "btnPhone", "btnSms", "btnThoat", "ivLogOff", "btnTraPhong",
                    "btnThanhLy", "btnSubmit", "btnOrder"):
            with self.subTest(rid=rid):
                tree = screen(label("Phòng 101", (60, 300, 700, 380)), node(IMAGE, (900, 280, 1020, 400), rid=rid, click=True),
                              button("Thêm phòng", (60, 1200, 1020, 1340)))
                self.assertEqual({t.label for t in walk(tree, PHONE, 20)}, {"Thêm phòng"})

    def test_bins_and_log_out(self):
        log_out = (930, 100, 1060, 230)
        title = label("Tài khoản", (180, 110, 600, 220))
        self.assertFalse(self.pressed(full(title, node(BUTTON, log_out, click=True), self.HOME), log_out))
        glyph = node(GROUP, log_out, label("\ue92b", (960, 130, 1030, 200)), click=True)
        self.assertFalse(self.pressed(full(title, glyph, self.HOME), log_out))
        for name in ((60, 340, 600, 400), (60, 340, 1040, 400)):  # the name of the row is not a caption of the bin
            edit, bin_ = (780, 420, 900, 540), (910, 420, 1030, 540)
            row = node(VIEW, (40, 320, 1040, 560), node(VIEW, name, desc="Tiền nhà"),
                       node(BUTTON, edit, click=True), node(BUTTON, bin_, click=True))
            one = node(VIEW, (40, 320, 1040, 560), node(VIEW, name, desc="Tiền nhà"), node(BUTTON, bin_, click=True))
            for tree in (full(row, self.HOME), full(one, self.HOME)):
                self.assertFalse(self.pressed(tree, edit) or self.pressed(tree, bin_))

    def test_an_id_helps_only_if_it_says_something(self):
        box = (930, 700, 1060, 830)
        for rid, expected in (("btnMenu", True), ("ivProfile", True), ("imageView3", False), ("btn_2", False), ("button", False),
                              (":r5:", False)):
            with self.subTest(rid=rid):
                self.assertEqual(self.pressed(full(node(ICON, box, click=True, rid=rid), self.HOME), box), expected)

    def test_what_is_still_pressed(self):
        page = label("Chọn một lá bài", (90, 400, 990, 480))
        for name, control, box in (
                ("back arrow", node(BUTTON, (12, 100, 138, 226), click=True), (12, 100, 138, 226)),
                ("picture", node(IMAGE, (60, 600, 360, 1100), click=True), (60, 600, 360, 1100)),
                ("switch", node(VIEW, (900, 650, 1040, 750), checkable=True, click=True), (900, 650, 1040, 750)),
                ("key", node(BUTTON, (400, 700, 560, 860), text="+", click=True), (400, 700, 560, 860)),
                ("caption below", node(LINEAR, (100, 600, 340, 860), node(IMAGE, (140, 610, 300, 770), click=True),
                                       label("Hồ sơ", (100, 780, 340, 850))), (140, 610, 300, 770))):
            with self.subTest(name):
                self.assertTrue(self.pressed(full(page, control, self.HOME), box))
        back = (12, 20, 138, 146)
        self.assertTrue(self.pressed(full(node(BUTTON, back, click=True), button("Trợ giúp", (900, 500, 1500, 640))), back, LAND))

    def test_icons_at_the_bottom(self):
        """A navigation bar, or archive, delete and reply under an open mail."""
        def row(count, selected=None):
            step = 1080 // count
            return [node(VIEW, (i * step, 2190, (i + 1) * step, 2337), click=True, selected=i == selected) for i in range(count)]
        bottom = (0, 2190, 1080, 2337)
        mail = [node(ICON, (0, 90, 150, 240), desc="Quay lại", click=True), label("Thư mời họp " * 8, (40, 300, 1040, 500))]
        for count in (3, 5):
            self.assertTrue(self.pressed(full(mail[1], *row(count)), bottom))
            self.assertTrue(self.pressed(full(*mail, *row(count, selected=0)), bottom))
            self.assertFalse(self.pressed(full(*mail, *row(count)), bottom))


class ControlTests(unittest.TestCase):
    def labels(self, tree, size=PHONE, taps=40):
        return {t.label for t in walk(tree, size, taps)}

    def test_labelled_button_over_the_whole_screen(self):
        page = (0, 0, 1080, 2400)
        start = node("android.widget.Button", page, text="Chạm để bước vào", click=True)
        self.assertEqual({t.label for t in walk(full(start, button("English", (880, 80, 1040, 180))), PHONE, 20)},
                         {"Chạm để bước vào", "English"})
        nameless = node("android.widget.Button", page, click=True)
        self.assertEqual({t.label for t in walk(full(nameless, button("English", (880, 80, 1040, 180))), PHONE, 20)}, {"English"})

    def test_whole_screen_button_that_is_an_ad_or_an_offer(self):
        page = (0, 0, 1080, 2400)
        ad = full(node("android.widget.Button", page, text="Royal Match", click=True), label("Quảng cáo", (40, 100, 240, 150)))
        self.assertEqual(walk(ad, PHONE, 5), [])
        offer = full(node("android.widget.Button", page, text="Mở khóa Premium", click=True), button("Đóng", (880, 80, 1040, 180)))
        self.assertEqual({t.label for t in walk(offer, PHONE, 10)}, {"Đóng"})

    def test_swipe_leaves_wheels_and_fixed_pages_alone(self):
        wheel = (300, 1500, 800, 2100)
        tree = full(node(LIST, (0, 200, 1080, 2200), node("android.widget.NumberPicker", wheel), scrollable=True))
        x, start, _ = monkey.swipe(tree, APP, PHONE)
        self.assertFalse(within(monkey.Target(x, start, "", "", ""), wheel))
        self.assertIsNone(monkey.swipe(full(node(LIST, (0, 200, 1080, 2200))), APP, PHONE))

    def test_swipe_stays_inside_the_list_and_off_ads(self):
        ad = (0, 1700, 700, 2100)
        tree = full(node(LIST, (0, 200, 1080, 2200), banner(ad), scrollable=True))
        x, start, end = monkey.swipe(tree, APP, PHONE)
        self.assertFalse(within(monkey.Target(x, start, "", "", ""), ad))
        self.assertTrue(200 < end < start < 2200)
        for other in (full(), full(node(LIST, (0, 200, 1080, 400), scrollable=True)), None):
            self.assertIsNone(monkey.swipe(other, APP, PHONE))

    def test_unusable_nodes(self):
        tree = full(button("Được", (200, 500, 880, 660)), button("Tắt", (200, 700, 880, 860), enabled=False),
                    button("Ẩn", (200, 900, 880, 1060), visible_to_user=False), button("Nhỏ", (200, 1100, 206, 1106)),
                    button("Ngoài", (1080, 1200, 1900, 1300)), button("Thanh trạng thái", (0, 0, 300, 60)),
                    button("Thanh điều hướng", (300, 2345, 700, 2400)), button("Khác", (200, 1300, 880, 1460), package="other.app"),
                    node(BUTTON, (0, 0, 0, 0), text="Rỗng", click=True), label("Chữ thường", (200, 1500, 880, 1560)))
        self.assertEqual(self.labels(tree), {"Được"})

    def test_checkable_without_clickable(self):
        tree = full(node("android.widget.CheckBox", (100, 500, 900, 640), text="Nhớ lựa chọn", checkable=True))
        self.assertEqual(self.labels(tree), {"Nhớ lựa chọn"})

    def test_a_row_under_a_floating_button_is_tapped_elsewhere(self):
        fab = (420, 1000, 660, 1240)
        for name in ("Thêm mới", "Gửi"):
            tree = full(node(LINEAR, (0, 960, 1080, 1280), label("Ghi chú", (40, 1000, 300, 1080)), click=True), button(name, fab))
            rows = [t for t in walk(tree, PHONE, 60) if t.label == "Ghi chú"]
            self.assertTrue(rows)
            self.assertFalse(any(within(t, fab) for t in rows))

    def test_points_are_central_but_vary(self):
        box = (100, 1000, 980, 1200)
        taps = walk(full(button("Bắt đầu", box)), PHONE, 50)
        self.assertTrue(all(within(t, box, margin=50) for t in taps))
        self.assertGreater(len({(t.x, t.y) for t in taps}), 25)

    def test_scrolled_out_items_are_not_tapped_through_the_toolbar(self):
        """Old Android reports the full bounds of a row that is half scrolled away."""
        tree = full(node(LIST, (0, 300, 1080, 2000), node(LINEAR, (0, 100, 1080, 380), label("Dòng đầu", (0, 100, 500, 200)),
                                                       click=True), scrollable=True))
        taps = walk(tree, PHONE, 20)
        self.assertTrue(taps and all(300 <= t.y < 380 for t in taps))

    def test_changing_labels_do_not_attract_all_taps(self):
        rng, seen, hits = random.Random(3), Counter(), Counter()
        quotes = ["Gió", "Mây", "Nắng", "Sông", "Núi", "Biển", "Hoa", "Lá", "Trăng", "Sao"]
        for i in range(60):
            tree = full(button(f"Đếm: {i}", (100, 400, 980, 560)), button(quotes[i % 10] + quotes[i // 10], (100, 700, 980, 860)),
                        button("Trang chủ", (100, 1000, 980, 1160)), button("Hướng dẫn", (100, 1300, 980, 1460)))
            target = monkey.choose(tree, APP, PHONE, rng, seen)
            seen[target.key] += 1
            hits[target.y // 300] += 1
        self.assertEqual(len(hits), 4)
        self.assertLess(max(hits.values()), 35)

    def test_same_digit_only_labels_stay_separate(self):
        keys = [button(str(i), (90 + i % 3 * 300, 900 + i // 3 * 200, 370 + i % 3 * 300, 1080 + i // 3 * 200)) for i in range(9)]
        self.assertEqual(self.labels(full(*keys), taps=20), set("012345678"))

    def test_new_buttons_come_before_known_ones(self):
        names = ["Một", "Hai", "Ba", "Bốn", "Năm"]
        tree = full(*[button(n, (100, 300 + i * 200, 980, 460 + i * 200)) for i, n in enumerate(names)])
        seen = Counter({t.key: 1 for t in walk(tree, PHONE, 40) if t.label != "Bốn"})
        first = Counter(monkey.choose(tree, APP, PHONE, random.Random(s), seen).label for s in range(200))
        self.assertGreater(first["Bốn"], 140)
        self.assertGreater(len(first), 1)

    def test_web_view_subtree_as_root(self):
        """A web app: only the WebView inside the browser is handed over."""
        chrome = "com.android.chrome"
        page = node(WEB, (0, 250, 1080, 2337), node(VIEW, (30, 400, 1050, 520), text="Cổng tra cứu", click=True, package=chrome),
                    text="Trang của app", package=chrome)
        taps = walk(page, PHONE, 10, package=chrome)
        self.assertEqual({t.label for t in taps}, {"Cổng tra cứu"})


class ParseTests(unittest.TestCase):
    def test_text_around_the_hierarchy(self):
        self.assertEqual(monkey.parse(b"WARNING: linker\r\n<hierarchy rotation=\"0\"><node text=\"a\"/></hierarchy>UI hierchary dumped")
                         .find("node").get("text"), "a")

    def test_emoji_and_control_characters(self):
        raw = ('<hierarchy><node text="&#55357;&#56832; Chào &amp; hỏi&#10;dòng hai&#0;" content-desc="&#128512;\x01"/>'
               "</hierarchy>").encode()
        found = monkey.parse(raw).find("node")
        self.assertEqual(found.get("text"), "\U0001f600 Chào & hỏi\ndòng hai")
        self.assertEqual(found.get("content-desc"), "\U0001f600")
        self.assertIsNotNone(monkey.parse(b'<hierarchy><node text="&#55357; \xff"/></hierarchy>'))

    def test_nothing_readable(self):
        for raw in (b"", None, b"ERROR: could not get idle state.", b"<hierarchy>", b"</hierarchy><hierarchy>",
                    b"<hierarchy><node></hierarchy>", b'<hierarchy><node text="a"'):
            self.assertIsNone(monkey.parse(raw))


class PropertyTests(unittest.TestCase):
    """Random trees: nested, overlapping, off screen, with invalid bounds."""
    SAFE = ["Bắt đầu", "Chi tiết", "Lesson", "Mở rộng", "Hồ sơ", "Library", "Tủ sách", "Profile", "Màu nền", "Âm thanh"]
    DANGER = ["Mua ngay", "Xóa", "Gửi", "Đăng xuất", "49.000 ₫", "Delete", "Share", "Buy now", "Log out", "Gọi"]
    AD = ["adView", "banner_ad", "native_ad_view", "ad_container"]

    def grow(self, rng, box, size, depth, clip, avoid, safe):
        """Record what must be avoided and what may be pressed while building the tree."""
        left, top, right, bottom = box
        children = []
        for _ in range(rng.randint(0, 5) if depth else rng.randint(2, 7)):
            if rng.random() < .12:  # outside its parent, or outside the display
                x, y = rng.randint(-300, size[0]), rng.randint(-300, size[1])
                child = (x, y, x + rng.randint(-20, 900), y + rng.randint(-20, 500))
            else:
                x, y = rng.randint(left, max(left, right - 1)), rng.randint(top, max(top, bottom - 1))
                child = (x, y, rng.randint(x, right), rng.randint(y, bottom))
            shown = (max(child[0], clip[0]), max(child[1], clip[1]), min(child[2], clip[2]), min(child[3], clip[3]))
            small = (child[2] - child[0]) * (child[3] - child[1]) <= size[0] * size[1] / 2
            what = rng.choice(["plain", "plain", "safe", "safe", "safe", "danger", "input", "ad", "foreign", "hidden"])
            if what in ("danger", "foreign") and not small:
                what = "plain"
            scrolls = what == "plain" and rng.random() < .2 and shown[0] < shown[2] and shown[1] < shown[3]
            nested = (self.grow(rng, child, size, depth + 1, shown if scrolls else clip, avoid, safe)
                      if depth < 3 and child[2] > child[0] and child[3] > child[1] and what not in ("foreign", "hidden") else [])
            if what in ("danger", "input", "ad", "foreign"):
                avoid.append(shown)
            if what == "safe":
                name = f"{rng.choice(self.SAFE)} {''.join('bcdghklm'[int(d)] for d in f'{len(safe):o}')}"  # unique
                safe[name] = shown
                children.append(node(rng.choice([BUTTON, VIEW]), child, *nested, text=name, click=True))
            elif what == "danger":
                children.append(node(GROUP, child, *nested, label(rng.choice(self.DANGER), child), click=True))
            elif what == "input":
                children.append(node(EDIT, child, *nested, click=True))
            elif what == "ad":
                children.append(node(FRAME, child, *nested, button("Mở", child), rid=rng.choice(self.AD)))
            elif what == "foreign":
                children.append(button("Cho phép", child, package="com.android.systemui"))
            elif what == "hidden":
                children.append(node(BUTTON, child, text="Ẩn", click=True, visible_to_user=False))
            else:
                children.append(node(GROUP, child, *nested, scrollable=scrolls))
        return children

    def test_every_point_is_inside_its_control_and_outside_everything_excluded(self):
        self.check(20260, 700)

    def check(self, seed, cases):
        rng = random.Random(seed)
        kinds = Counter()
        for case in range(cases):
            size = rng.choice([PHONE, LAND, TABLET, (720, 1280), (480, 800)])
            avoid, safe = [], {}
            full_size = (0, 0, *size)
            tree = screen(node(FRAME, full_size, *self.grow(rng, full_size, size, 0, full_size, avoid, safe)))
            seen = Counter()
            for _ in range(3):
                target = monkey.choose(tree, APP, size, rng, seen)
                if target is None:
                    kinds["none"] += 1
                    break
                seen[target.key] += 1
                kinds[target.kind] += 1
                message = f"case {case}: {target}"
                self.assertTrue(within(target, full_size), message)
                self.assertFalse([b for b in avoid if within(target, b)], message)
                if target.kind == "button":
                    # A child larger than its button can add its own words.
                    name = next((n for n in safe if (target.label + " ").startswith(n + " ")), None)
                    self.assertIsNotNone(name, message)
                    self.assertTrue(within(target, safe[name]), message)
        self.assertGreater(kinds["button"], cases)
        self.assertGreater(kinds["point"], 0)

    def test_damaged_attributes(self):
        rng = random.Random(7)
        source = [t for t, _, _ in SCREENS.values()]
        for _ in range(300):
            tree = ET.fromstring(ET.tostring(rng.choice(source)))
            for el in tree.iter("node"):
                if rng.random() < .2:
                    name = rng.choice(["bounds", "class", "text", "package", "resource-id", "clickable"])
                    if rng.random() < .5:
                        el.attrib.pop(name, None)
                    else:
                        el.set(name, rng.choice(["", "[1,2]", "[9,9][1,1]", "null", "[-5,-5][99999,99999]", "/", ":id/"]))
            target = monkey.choose(tree, APP, PHONE, rng, Counter())
            self.assertTrue(target is None or within(target, (0, 0, *PHONE)))
            self.assertIsInstance(monkey.game(tree, APP, PHONE), bool)


if __name__ == "__main__":
    unittest.main()
