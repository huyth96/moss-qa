"""Synthetic update dialogs and nonblocking UI lookalikes."""
import unittest
import unicodedata
import xml.etree.ElementTree as ET

from update_gate import blocked, blocked_tree


APP = "vn.moss.game"
PLAY = "com.android.vending"
TITLE = "Có phiên bản mới / New version"
NOTICE = ("Đã có phiên bản mới, vui lòng tải và cài đặt để tiếp tục chơi.\n"
          "A new version is available. Please download and install it to continue playing.\n\n"
          "Version: 2.0.1 (01/01)")


def screen(message, *actions, package=APP, title=""):
    root = ET.Element("hierarchy")
    panel = ET.SubElement(root, "node", package=package)
    for text in (title, message):
        ET.SubElement(panel, "node", {"class": "android.widget.TextView", "text": text, "package": package})
    for text in actions:
        ET.SubElement(panel, "node", {"class": "android.widget.Button", "text": text, "package": package})
    return b"prefix" + ET.tostring(root, encoding="utf-8") + b"UI hierarchy dumped"


class UpdateGateTests(unittest.TestCase):
    def test_a_limit_or_a_task_is_not_an_app_update(self):
        for message, *actions in (("Gói miễn phí tối đa 5 phòng. Cần nâng cấp để tiếp tục", "Nâng cấp", "Đóng"),
                                  ("Bạn cần cập nhật chỉ số điện để tiếp tục lập hóa đơn", "Cập nhật", "Đóng"),
                                  ("Cần nâng cấp chuồng gà để tiếp tục", "Nâng cấp", "Quay lại"),
                                  ("You need to update your meter reading to continue", "Update", "Close")):
            with self.subTest(message=message):
                self.assertFalse(blocked(screen(message, *actions), APP))
        for message, action in (("Bạn cần cập nhật để tiếp tục", "Cập nhật"), ("You must update to continue", "Update")):
            with self.subTest(message=message):
                self.assertTrue(blocked(screen(message, action), APP))

    def test_mu(self):
        xml = screen(NOTICE, "Tải về / Download", "Thoát / Exit", title=TITLE)
        self.assertTrue(blocked(xml, APP))
        self.assertFalse(blocked(xml, "another.app"))
        self.assertTrue(blocked(screen(NOTICE, "Tải về / Download"), APP))
        root = ET.fromstring(xml[xml.index(b"<hierarchy>"):xml.index(b"UI hierarchy")])
        self.assertTrue(blocked_tree(root, APP))
        self.assertFalse(blocked_tree(root, PLAY))

    def test_explicit_modal_with_no_accessible_button(self):
        for text in (NOTICE, "You must update this app to continue.",
                     "Vui lòng cập nhật ứng dụng để tiếp tục sử dụng."):
            self.assertTrue(blocked(screen(text), APP))
            self.assertFalse(blocked(screen(text, "Later"), APP))
        self.assertFalse(blocked(screen("To continue using this app, please update your email."), APP))

    def test_mandatory(self):
        for message, button in [
            ("Update required", "Update"),
            ("Outdated version", "Update"),
            ("Your app is out of date", "Update now"),
            ("Phiên bản đã lỗi thời", "Cập nhật"),
            ("Please update the app to continue", "Update now"),
            ("You must upgrade to the latest release", "OK"),
            ("This version is no longer supported", "Upgrade"),
            ("CẦN CẬP NHẬT ỨNG DỤNG", "Cập nhật"),
            ("Vui lòng cập nhật để tiếp tục", "Cập nhật ngay"),
            ("Bắt buộc cập nhật", "Đồng ý"),
            ("Bạn phải cập nhật ứng dụng", "Tải ngay"),
            ("Bạn cần cập nhật ngay", "Cập nhật"),
            ("You need to update first!", "Update"),
            ("Yêu cầu cập nhật", "Cập nhật"),
            ("Bạn cần cập nhật để tiếp tục", "Cập nhật"),
            ("Moss Pro: bạn cần nâng cấp phiên bản mới", "Nâng cấp"),
            ("Cần cập nhật ảnh. Sau đó bạn phải cập nhật ngay", "Cập nhật"),
        ]:
            with self.subTest(message=message):
                raw = screen(unicodedata.normalize("NFD", message), button)
                self.assertTrue(blocked(raw, APP))

    def test_play_must_be_explicit_and_prompt_must_be_mandatory(self):
        prompt = screen("To continue using this app, update it now", "Update", package=PLAY)
        self.assertTrue(blocked(prompt, PLAY))
        self.assertFalse(blocked(prompt, APP))
        self.assertFalse(blocked(screen("What's new", "Update", "Uninstall", package=PLAY), PLAY))

    def test_compose(self):
        xml = b"""<hierarchy><node package="vn.moss.game" content-desc="App update required"/>
          <node package="vn.moss.game" clickable="true">
            <node package="vn.moss.game" text="Update now"/>
          </node></hierarchy>"""
        self.assertTrue(blocked(xml, APP))
        self.assertFalse(blocked(xml.replace(b'clickable="true"', b'clickable="false"'), APP))
        self.assertFalse(blocked(xml.replace(b'clickable="true"', b'clickable="true" enabled="false"'), APP))
        self.assertFalse(blocked(xml.replace(b'text=', b'visible-to-user="false" text='), APP))

    def test_nonblocking(self):
        for raw in [
            screen("A new version is available", "Update"),
            screen("Có phiên bản mới", "Tải về"),
            screen("Bắt buộc cập nhật", "Cập nhật", "Bỏ qua"),
            screen("Update required", "Update", "Not now"),
            screen("Outdated version", "Update", "Skip"),
            screen("Outdated version", "OK"),
            screen("Update required", "Open news"),
            screen("New game version", "Play", "Exit"),
            screen("Please download to continue", "Download"),
            screen("Update required"),
            screen("Cập nhật thông tin tài khoản", "Cập nhật"),
            screen("Bạn phải cập nhật hồ sơ để tiếp tục", "Cập nhật"),
            screen("You must update your password", "OK"),
            screen("To continue, update your payment method", "Update"),
            screen("Download this document", "Download", "Exit"),
            # Something else needs the update or the upgrade: a plan, a meter, a photo.
            screen("Bạn cần nâng cấp lên Premium để dùng tính năng này", "Nâng cấp", "Đóng"),
            screen("Bạn cần nâng cấp gói để thêm phòng", "Nâng cấp", "X"),
            screen("Bạn cần nâng cấp gói để tiếp tục", "Nâng cấp", "Đóng"),
            screen("You need to upgrade your plan to add rooms", "Upgrade", "Close"),
            screen("You must upgrade to Premium to continue", "Upgrade", "Close"),
            screen("Tháng này cần cập nhật chỉ số điện", "Cập nhật"),
            screen("Yêu cầu cập nhật ảnh căn cước", "Cập nhật"),
            screen("You need to update the meter reading", "Update"),
        ]:
            with self.subTest(raw=raw):
                self.assertFalse(blocked(raw, APP))

    def test_hidden_input_and_foreign_message(self):
        raw = screen("Update required", "Update")
        for attrs in (b'password="true"', b'visible-to-user="false"', b'package="foreign"'):
            self.assertFalse(blocked(raw.replace(b'package="vn.moss.game"', attrs, 1), APP))
        self.assertFalse(blocked(raw.replace(b"TextView", b"EditText"), APP))
        self.assertFalse(blocked(raw.replace(b'package="vn.moss.game" />', b'package="other" />', 2), APP))

    def test_no_hierarchy(self):
        for xml in (b'', b'<hierarchy>', b'<hierarchy><node></hierarchy>', b'<hierarchy></hierarchy>'):
            self.assertFalse(blocked(xml, APP))
