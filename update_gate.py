"""Identify a mandatory update prompt in the already verified foreground UI."""
from __future__ import annotations

import re
import unicodedata
import xml.etree.ElementTree as ET


def _fold(text: str) -> str:
    text = unicodedata.normalize("NFD", text.casefold().replace("đ", "d"))
    return " ".join(re.findall(r"\w+", "".join(c for c in text if not unicodedata.combining(c))))


_UPDATE = {
    "update", "update now", "update app", "update game", "update and restart",
    "install update", "download update", "get update", "upgrade", "upgrade now",
    "cap nhat", "cap nhat ngay", "cap nhat ung dung", "cap nhat tro choi",
    "tai ban cap nhat", "nang cap", "nang cap ngay",
}
_DOWNLOAD = {"download", "download now", "install", "tai ve", "tai ngay", "cai dat"}
_CONFIRM = {"ok", "confirm", "dong y", "xac nhan", "go to google play", "mo ch play"}
_EXIT = {"exit", "exit game", "exit app", "quit", "thoat", "thoat game", "thoat ung dung"}
_SKIP = {
    "not now", "later", "update later", "remind me later", "maybe later", "no thanks",
    "skip", "skip for now", "skip this version", "cancel", "dismiss", "continue without updating",
    "no", "khong", "khong cam on", "bo qua lan nay", "khong phai luc nay",
    "de sau", "luc khac", "lan sau", "nhac toi sau", "nhac lai sau", "cap nhat sau",
    "bo qua", "bo qua phien ban nay", "khong phai bay gio", "huy", "tiep tuc su dung",
    "dong", "close", "tu choi", "quay lai", "back",  # a mandatory update does not let itself be closed
}
_REQUIRED = re.compile(
    r"\b(?:(?:update|upgrade) (?:is )?(?:required|mandatory)|(?:mandatory|required) (?:update|upgrade)"
    r"|requires? (?:an )?update|bat buoc (?:cap nhat|nang cap)|(?:cap nhat|nang cap) bat buoc"
    r"|(?:version|phien ban) .{0,50}?(?:no longer supported|khong con duoc ho tro))\b"
)
# The same words ask for a meter reading or a photo. They mean the app itself
# only when it is named, or when nothing else follows.
_NEEDED = re.compile(
    r"\b(?:must|need to|have to|can|phai|yeu cau) (?:update|upgrade|cap nhat|nang cap)\b"
    r"(?P<alone>(?: (?:ngay|now|immediately|first|truoc))*(?: (?:de tiep tuc|to continue).*)?$)?"
)
_ITSELF = re.compile(
    r"\b(?:app|application|game|version|release|latest|ung dung|tro choi|phien ban)\b"
)
_VERSION = re.compile(
    r"\b(?:new version|latest version|phien ban moi|ban cap nhat moi|version is out of date"
    r"|update available|update is available|cap nhat|nang cap|update|upgrade)\b"
)
_CONTINUE = re.compile(r"\b(?:to (?:continue|keep playing|keep using)|de tiep tuc)\b")
_OUTDATED = re.compile(
    r"\b(?:(?:outdated|unsupported|out of date) (?:version|app)"
    r"|(?:app|game|version) (?:is )?(?:outdated|out of date|too old|unsupported)"
    r"|(?:phien ban|ung dung) (?:nay |hien tai )?(?:da )?(?:loi thoi|qua cu|het han))\b"
)
_OTHER_SUBJECT = re.compile(
    r"\b(?:profile|password|address|account|billing|payment|phone number|email|personal information"
    r"|ho so|mat khau|dia chi|tai khoan|thanh toan|so dien thoai|thong tin ca nhan"
    r"|(?:upgrade|nang cap)(?: (?:to|your|the|len|ban))* (?:premium|pro|vip|plan|subscription|goi))\b"
)


def _required(message: str) -> bool:
    return bool(_REQUIRED.search(message)) or any(
        need["alone"] is not None or _ITSELF.search(message) for need in _NEEDED.finditer(message))


def blocked(raw: bytes, package: str) -> bool:
    """Require both a prompt and a matching action. Never tap or return UI text."""
    start, end = raw.find(b"<hierarchy"), raw.rfind(b"</hierarchy>")
    if not package or start < 0 or end <= start:
        return False
    try:
        root = ET.fromstring(raw[start:end + len(b"</hierarchy>")])
    except ET.ParseError:
        return False
    return blocked_tree(root, package)


def blocked_tree(root: ET.Element, package: str) -> bool:
    """Check a parsed hierarchy for a prompt belonging to one package."""
    if not package:
        return False
    messages, controls = set(), set()
    # Compose often puts the clickable attribute on a parent of the button text.
    stack = [(root, False)]
    while stack:
        node, clickable = stack.pop()
        kind = node.get("class", "")
        if (node.get("visible-to-user") == "false" or node.get("password") == "true"
                or node.get("enabled") == "false"
                or kind.endswith("EditText") or node.get("package", package) != package):
            continue
        clickable = clickable or node.get("clickable") == "true" or kind.endswith("Button")
        stack.extend((child, clickable) for child in node)
        if node.get("package") != package:
            continue
        for value in (node.get("text", ""), node.get("content-desc", "")):
            if not value or len(value) > 700:
                continue
            if clickable:
                controls.update(_fold(part) for part in value.split("/"))
            message = _fold(value)
            if not _OTHER_SUBJECT.search(message):
                messages.add(message)

    if controls & _SKIP:
        return False
    # Some games draw the action in a canvas and expose only the modal text.
    # Require a single, explicit instruction to update the app to continue.
    if any(_CONTINUE.search(m) and _VERSION.search(m) and
           re.search(r"\b(?:app|game|version|ung dung|tro choi|phien ban)\b", m)
           and (_required(m) or re.search(r"\b(?:please|vui long)\b", m))
           for m in messages):
        return True
    if not controls & (_UPDATE | _DOWNLOAD | _CONFIRM):
        return False
    if any(map(_required, messages)):
        return True
    if controls & _UPDATE and any(_OUTDATED.search(m) for m in messages):
        return True
    if not controls & (_UPDATE | _DOWNLOAD):
        return False
    # An offer alone is insufficient. Require language about continuing or an
    # explicit update-or-quit choice. Don't mix separate headings and articles.
    return any(_VERSION.search(m) and (_CONTINUE.search(m) or controls & _EXIT)
               and m not in _UPDATE for m in messages)
