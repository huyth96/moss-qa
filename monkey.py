"""Choose the next random tap from one accessibility snapshot. Pure, no adb, no I/O.

A wrong tap is worse than a missed one. Taps on ads count as invalid AdMob
traffic, and buy/delete/send/log-out buttons change real accounts. Anything that
cannot be read on a screen that sells or asks something is left alone.
"""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from functools import lru_cache
import re
import unicodedata
import xml.etree.ElementTree as ET


@dataclass(frozen=True)
class Target:
    x: int
    y: int
    label: str
    key: str
    kind: str  # 'button' | 'point'


# --- words ---------------------------------------------------------------

_TONES = "\u0300\u0301\u0303\u0309\u0323"
_WORD = re.compile(r"(?:[^\W_][\u0300-\u036f]*)+")
# Two ways to write one word, already in the form that _norm() returns.
_SPELLINGS = (("đa\u0306ng ki\u0301", "đa\u0306ng ky\u0301"), ("go\u031bi\u0309", "gu\u031bi\u0309"))


EMAIL = re.compile(r"[\w.+-]+@[\w.-]*…?")


def typed(el) -> bool:
    """Somebody types into this node: its text belongs to them."""
    return el.get("password") == "true" or el.get("class", "").endswith(
        ("EditText", "AutoCompleteTextView", "SearchAutoComplete"))


@lru_cache(4096)
def _norm(text: str) -> str:
    """Lower-case words. Tone marks go last, so 'xoá' and 'xóa' are one word."""
    text = unicodedata.normalize("NFKD", text.casefold().replace("'", "").replace("’", ""))
    words = " ".join("".join(c for c in word if c not in _TONES) + "".join(c for c in word if c in _TONES)
                     for word in _WORD.findall(text))
    for other, usual in _SPELLINGS:
        words = re.sub(rf"(?<!\S){other}(?!\S)", usual, words)
    return words


@lru_cache(4096)
def _plain(words: str) -> str:
    return "".join(c for c in words if not unicodedata.combining(c)).replace("đ", "d")


def _any(phrases):
    choices = "|".join(re.escape(p) for p in sorted(phrases, key=len, reverse=True))
    return re.compile(rf"(?<!\S)(?:{choices})(?!\S)")


class _Phrases:
    """Whole-word phrases separated by '|'.

    A text written with Vietnamese marks must carry the right marks: 'mưa', 'gói'
    and 'gỗ' are not 'mua', 'gọi' and 'gỡ'. A text without any mark is compared
    without marks, except for single words that then mean something else ('go').
    `loose` lists the single words which stay clear enough.
    """
    def __init__(self, phrases, loose=""):
        exact = {_norm(p) for p in phrases.split("|")}
        self.exact = _any(exact)
        self.plain = _any({_plain(p) for p in exact if " " in p or p == _plain(p)} |
                          set(filter(None, loose.split("|"))))

    def _pattern(self, words):
        return self.plain if words == _plain(words) else self.exact

    def found(self, words):
        return bool(self._pattern(words).search(words))

    def leads(self, words):
        return bool(self._pattern(words).match(words))

    def equals(self, words):
        return bool(self._pattern(words).fullmatch(words))

    def without(self, words):
        return " ".join(self._pattern(words).sub(" ", words).split())


# Everyday labels that contain one of the words below.
_HARMLESS = _Phrases("mua sắm|mua bán|đã mua|đã gửi|người gửi|tiền gửi|gửi xe|cuộc gọi|tên gọi|call to action|giá trị"
                     "|đã xóa|đã hủy|đã thanh lý|lời mời kết bạn|install guide")
# Harmless as a whole line. 'Xác nhận đã thanh toán' is not.
_STATUS = _Phrases("đã thanh toán|chưa thanh toán|lịch sử thanh toán")

# Refused wherever they appear in a line of text.
_NEVER = _Phrases(
    # money
    "thanh toán|đặt hàng|đặt mua|đặt cọc|đặt phòng|đặt vé|đặt xe|đặt ngay|đặt lịch hẹn|thuê ngay|mua ngay|mua gói"
    "|mua hàng|mua vip|mua premium|mua bản quyền|giao dịch mua|khôi phục mua|nạp tiền|nạp thẻ|nạp xu|nạp vip|nạp ngay"
    "|nạp thêm|chuyển tiền|chuyển khoản|rút tiền|trả tiền|trả góp|trả phí|đăng ký gói|đăng ký vip|đăng ký premium"
    "|đăng ký hội viên|gia hạn|giá tiền|bảng giá|xem giá|xem các gói|chọn gói|gói cước|dùng thử|thêm vào giỏ"
    "|xác nhận giao dịch|xác nhận đơn|quyên góp|ủng hộ|nâng cấp tài khoản|nâng cấp gói|nâng cấp pro|nâng cấp vip"
    "|nâng cấp premium|nâng cấp lên pro|nâng cấp lên vip|nâng cấp lên premium|bản pro|gói vip|gói premium"
    "|buy|purchase|purchases|checkout|subscribe|subscription|subscriptions|free trial|start trial|try for free"
    "|add to cart|place order|order now|confirm order|confirm transaction|pay now|payment|payments|top up|recharge"
    "|withdraw|donate|donation|book now|see plans|view plans|choose plan|pricing|go premium|get premium|go pro|get pro"
    "|upgrade to pro|upgrade to premium|upgrade to vip|upgrade to plus|unlock premium|get coins|get gems"
    # destructive
    "|vào thùng rác|move to bin|clear chat|clear notes|kết thúc thuê|ngừng thuê|vô hiệu hóa|khóa tài khoản"
    "|kết thúc phiên đăng nhập|chuyển sang thùng rác"
    "|đăng xuất|gỡ cài đặt|xóa tài khoản|xóa dữ liệu|hủy tài khoản|đóng tài khoản|vô hiệu hóa tài khoản|hủy gói|hủy đơn"
    "|hủy đăng ký|hủy đặt|khôi phục dữ liệu|khôi phục bản sao|khôi phục cài đặt|rời nhóm|chặn người|chặn tài khoản"
    "|log out|logout|log off|sign out|signout|uninstall|delete account|remove account|close account|deactivate"
    "|factory reset|clear all|clear data|clear history|clear cache|cancel subscription|cancel order|cancel booking"
    "|restore backup|restore data|block user|block contact|block number|leave group|leave room|leave chat|clear cart"
    "|empty bin"
    # leaves the phone
    "|gửi tin|gửi email|gửi yêu cầu|gửi phản hồi|gọi điện|gọi ngay|gọi cho|gọi video|đường dây nóng|hotline|nhắn tin"
    "|nhắn cho|mời thành viên|đặt chỗ|đặt bàn"
    "|đăng bài|đăng tin|đăng ảnh|đăng truyện|đăng video|đăng ngay|đăng bình luận|mời bạn bè|báo cáo vi phạm|báo cáo sai phạm|báo cáo lỗi|báo cáo sự cố"
    "|báo cáo người dùng|báo cáo nội dung|báo cáo bài|báo cáo tin|báo cáo truyện|báo cáo chương|báo xấu|tố cáo"
    "|send message|invite friends|invite a friend|refer a friend|report abuse|report user|report a|report an|report this"
    "|report bug|report problem|report issue|report spam|report content|report post|email us|call us|text us"
    # store and rating links
    "|đánh giá ngay|đánh giá ứng dụng|đánh giá app|đánh giá trò chơi|đánh giá 5 sao|đánh giá trên|viết đánh giá"
    "|rate us|rate app|rate now|rate this app|rate the app|rate our app|rate 5 stars|write a review|leave a review"
    "|google play|play store|ch play|cửa hàng play|app store|tải ứng dụng|tải app|tải ngay|tải game|cài đặt ngay"
    "|ứng dụng khác|trò chơi khác|cập nhật ứng dụng|cập nhật ngay|cập nhật phiên bản|install"
    "|install now|get the app|download app|download the app|more apps|more games|other apps|update now|update app"
    # starting or paying for ads
    "|quảng cáo|ad|ads|adchoices|advertisement|sponsored|được tài trợ|watch video|watch a video|xem video để"
    "|xem video nhận|visit site|visit website|truy cập trang web|shop now")

# Refused in a short label or as its first word. A long title may contain them.
_VERBS = _Phrases(
    "mua|nạp|gửi|gọi|xóa|gỡ|đăng lên|chia sẻ|thoát|đặt lại|khẩn cấp|donate|pay|send|call|delete|remove|erase|wipe"
    "|reset|share|submit|publish|transfer|deposit|exit|quit|discard|premium|vip|sos|emergency|retweet"
    "|loại bỏ|bỏ khỏi|dọn sạch|dọn rác|làm trống|khôi phục mặc định|kết thúc hợp đồng|chấm dứt|thanh lý|rời phòng"
    "|rời khỏi|ngắt kết nối|kết bạn|đăng sản phẩm|nộp đơn|nộp hồ sơ|trash|disconnect|unlink|unfriend",
    loose="mua|nap|gui|xoa")
_SHORT = 6

# Refused only when they are the whole label: 'Posts' and 'Order history' are fine.
_WHOLE = _Phrases("đăng|post|post now|post comment|report|order|check out|tweet|forward|follow us|apple"
                  "|rate|rate it|đánh giá|clear|block|chặn|leave|trả phòng")

# 'Hủy' and 'Đóng' close something. 'Hủy hợp đồng' and 'Đóng tiền phòng' do it.
_CANCELS = _Phrases("hủy|cancel", loose="huy")
_ONLY_CANCELS = _Phrases("hủy|hủy bỏ|hủy thao tác|hủy thay đổi|hủy chỉnh sửa|hủy chọn|hủy tìm kiếm|hủy và quay lại|cancel"
                         "|cancel and go back|cancel editing|cancel selection|cancel search", loose="huy")
_PAYS = _Phrases("trả phòng|đóng tiền|đóng phí|đóng học phí|đóng cọc|đóng góp|đóng thuế|đóng bảo hiểm|đóng hợp đồng")

# Social sign-in and links to other apps.
_BRANDS = _Phrases(
    "google|facebook|fb|zalo|messenger|telegram|whatsapp|instagram|youtube|tiktok|twitter|discord|viber|fanpage"
    "|linkedin|snapchat|pinterest|apple id|with apple|bằng apple|với apple|qua apple")

_SYMBOLS = re.compile("[\U0001f5d1\U0001f6d2\U0001f4b3\U0001f4de\u260e\U0001f4e4\U0001f4e8\u2709]")
_MONEY = r"[$¢£¥฿\u20a0-\u20cf\ufdfc]"
_PRICE = re.compile(
    rf"{_MONEY}\s*\d|\d[\d.,\s]{{0,20}}{_MONEY}|\d\s*(?:đ|vnđ|vnd|usd|eur|gbp|inr)(?!\w)"
    r"|\b(?:rs|rp|usd|vnd|inr)\.?\s*\d|\d{1,3}(?:[.,]\d{3})+\s*(?:d|đồng)(?!\w)"
    r"|\d\s*(?:nghìn|ngàn|triệu) (?:đồng|vnđ)|\d\s*k\s*/\s*(?:ngày|tuần|tháng|năm|day|week|month|year)"
    r"|(?<!\w)đ\s*\d{1,3}(?:[.,]\d{3})+"
    r"|(?<!dưới )(?<!trên )(?<![\d.,])\d[\d.,]*\s*(?:nghìn|ngàn)\s*$"  # 'Dưới 500 nghìn' is a filter
    # '12K' alone counts readers. It is a price behind one of these words.
    r"|(?<!\w)(?<!đánh )(?:gói|tháng|năm|tuần|chỉ|giá|trọn đời|vĩnh viễn)\D{0,12}\d+(?:[.,]\d)?\s*k"
    r"(?!\w|\s+(?:lượt|người|view))")
_COINS = re.compile(r"(?=.*\b(?:mo khoa|unlock)\b).*\b\d+ (?:xu|coins?|gems?|kim cuong)\b")
_PHONE = re.compile(r"(?<![\d.,])(?:(?:\+?84|0)\s?\d{2,3}[\s.\-]?\d{3,4}[\s.\-]?\d{3,4}|\+\d[\d\s.\-]{7,}\d"
                    r"|1[89]00[\s.\-]?\d{4}(?:\d\d)?)(?!\d)")

# resource-id and HTML id, split into words.
_ID_DANGER = re.compile(
    r"\b(?:delete|remove|trash|log ?out|sign ?out|send|share|call(?! to)|buy|purchase|checkout|pay|payment|subscribe"
    r"|subscription|uninstall|iap|donate|exit|quit|premium|vip|rate (?:us|app)|btn rate|xoa|btn mua|btn gui|btn goi"
    r"|chia ?se|thanh ?toan|dang ?xuat|nap ?tien|facebook|google|zalo|messenger|dong ?(?:tien|phi|coc)"
    r"|(?:huy|cancel) ?(?:hop ?dong|don|lich|phong|order|booking|appointment|contract|membership|trip)"
    r"|del|bin|garbage|rac|clear|erase|phone|sms|submit|post|order|block|leave|log ?off|thoat|tra ?phong|thanh ?ly)\b")
_ID_DISMISS = re.compile(r"\b(?:close|dismiss|back|skip|cancel|(?<!hop )dong|huy|bo ?qua)\b")
_ID_BLANK = re.compile(r"(?:(?:image|img|iv|icon|ic|btn|button|view|r|radix|mui|\d+)(?: |$))*")  # 'imageView3' says nothing


def _price(text):
    return bool(_PRICE.search(unicodedata.normalize("NFKC", text).casefold()))


def _acts(words):
    return _PAYS.leads(words) or _CANCELS.leads(words) and not _ONLY_CANCELS.equals(words)


def _telling(text):
    """The words of a text that can say what it does or asks."""
    words = _HARMLESS.without(_norm(text))
    return "" if _STATUS.equals(words.rstrip("0123456789 ")) else words


@lru_cache(4096)
def _dangerous(text):
    if _price(text) or _PHONE.search(text):
        return True
    words = _telling(text)
    if not words:
        return bool(_SYMBOLS.search(text))
    return (_NEVER.found(words) or _WHOLE.equals(words) or _VERBS.leads(words) or _acts(words) or
            bool(_COINS.match(_plain(words))) or
            len(words.split()) <= _SHORT and (_VERBS.found(words) or _BRANDS.found(words)))


def _readable(text):
    """False for icon fonts: they draw private characters that say nothing."""
    return any(unicodedata.category(c) not in ("Co", "Zs") for c in text)


# --- screens that sell or ask something ------------------------------------

_RENEWS = _Phrases(
    "auto renew|auto renews|auto renewal|auto renewable|automatically renew|automatically renews|cancel anytime"
    "|cancel any time|billed monthly|billed annually|billed yearly|tự động gia hạn|gia hạn tự động"
    "|hủy bất cứ lúc nào|hủy bất kỳ lúc nào|hủy bất kì lúc nào")
_RESTORES = _Phrases("restore purchase|restore purchases|khôi phục giao dịch mua|khôi phục mua hàng|khôi phục gói")
_SELLS = _Phrases(
    "premium|free trial|dùng thử miễn phí|go pro|pro version|bản pro|gói pro|gói vip|vip member|hội viên vip"
    "|unlock all|unlock everything|no ads|ad free|remove ads|unlimited access|mở khóa tất cả|mở khóa toàn bộ|không quảng cáo|không có quảng cáo|gỡ quảng cáo"
    "|gỡ bỏ quảng cáo|xóa quảng cáo|loại bỏ quảng cáo|truy cập không giới hạn")
_PLANS = _Phrases("gói năm|gói tháng|gói tuần|hằng năm|hàng năm|hằng tháng|hàng tháng|hằng tuần|hàng tuần|trọn đời"
                  "|yearly|annual|annually|monthly|weekly|lifetime")
_TAKES = _Phrases("tiếp tục|bắt đầu|nâng cấp|mở khóa|kích hoạt|đăng ký|continue|start|upgrade|unlock|activate|try|get|ok")
_ASKS = _Phrases(
    "are you sure|cannot be undone|cant be undone|bạn có chắc|bạn chắc chắn|không thể hoàn tác|sẽ bị xóa|xác nhận xóa"
    "|xác nhận đăng xuất|will be deleted|will be removed|confirm delete|confirm deletion"
    "|không thể khôi phục|không thể phục hồi"
    # optional updates and rating prompts lead to the store
    "|new version|update available|new update|phiên bản mới|bản cập nhật mới|có bản cập nhật|enjoying|rate us"
    "|rate this app|rate our app|rate the app|how would you rate|leave a review|5 stars|five stars|đánh giá 5 sao"
    "|đánh giá ứng dụng|đánh giá app|đánh giá trò chơi|đánh giá cho chúng tôi|bạn có thích|bạn thích ứng dụng"
    "|bạn có hài lòng|yêu thích ứng dụng"
    "|payment method|order total|order summary|shipping address|billing address|phương thức thanh toán"
    "|tổng thanh toán|số tiền thanh toán|tóm tắt đơn hàng|địa chỉ giao hàng")
# In a short dialog a plain statement asks too: 'Giao dịch này sẽ bị xóa.' [Hủy] [Đồng ý]
_WARNS = _Phrases(
    "xóa|gỡ|đăng xuất|thoát|đặt lại|gửi|hủy|mua|nạp|thanh toán|chuyển tiền|vĩnh viễn|bị mất|sẽ mất|kết thúc hợp đồng"
    "|thanh lý|delete|deleted|remove|removed|erase|erased|log out|logged out|sign out|signed out|exit|reset|discard"
    "|discarded|send|sent|pay|purchase|permanently|be lost", loose="xoa|gui|huy|mua|nap")
_AGREES = _Phrases(
    "ok|okay|yes|yeah|sure|im sure|confirm|continue|proceed|next|update|upgrade|download|accept|agree|allow|done|rate|love"
    "|great|good|có|vâng|đồng ý|xác nhận|tiếp|tiếp tục|chắc chắn|cập nhật|nâng cấp|tải|cài đặt|đánh giá|chấp nhận"
    "|xong|hoàn tất|thích|rất thích|yêu thích|tuyệt|tuyệt vời|hài lòng|1 sao|2 sao|3 sao|4 sao|5 sao|1 star|2 stars"
    "|3 stars|4 stars|5 stars|đúng|được|tôi đồng ý|tôi hiểu|tôi đã hiểu|tôi chắc|i agree|i understand|mở khóa|unlock"
    "|kích hoạt|activate", loose="co")
_DECLINES = _Phrases(
    "close|dismiss|cancel|back|go back|navigate up|skip|not now|later|maybe later|no|nope|remind me later|never|stay"
    "|use free version|continue with free version|continue with limited version|đóng|hủy|bỏ qua|để sau|lúc khác|lần sau"
    "|thôi|khoan|từ chối|quay về|giữ lại|keep|không|không cảm ơn|quay lại|trở lại|trở về|di chuyển lên|nhắc tôi sau|có lẽ để sau|ở lại|dùng bản miễn phí"
    "|tiếp tục với bản miễn phí|tiếp tục với phiên bản miễn phí", loose="khong|huy")
# The refusing half of a question, as a whole label. 'Không đồng ý' belongs to a consent form.
_REFUSES = _Phrases("hủy|hủy bỏ|không|từ chối|ở lại|giữ lại|khoan|khoan đã|quay về|thôi|cancel|no|stay|keep", loose="khong|huy")
_LEGAL = _Phrases("terms|privacy|restore|điều khoản|chính sách|bảo mật|quyền riêng tư|khôi phục")
_CROSSES = {"x", "×", "✕", "✖", "✗", "✘", "╳", "⨉", "❌"}


def _declines(texts):
    return any(t.strip().casefold() in _CROSSES or _DECLINES.leads(_norm(t)) and not _acts(_norm(t)) for t in texts)


# --- ads --------------------------------------------------------------------

_SDK = (r"(?:com\.google\.(?:android\.gms\.|android\.)?ads|com\.facebook\.ads|com\.applovin|com\.unity3d\.(?:ads|services)"
        r"|com\.unity3d\.ironsourceads|com\.ironsource|com\.vungle|com\.mbridge|com\.mintegral|com\.bytedance\.sdk"
        r"|com\.pangle|com\.chartboost|com\.adcolony|com\.inmobi|com\.tapjoy|com\.fyber|com\.startapp|com\.smaato"
        r"|com\.mopub|com\.moloco|com\.yandex\.mobile\.ads|com\.my\.target|com\.amazon\.(?:device\.ads|aps)|com\.adjoe"
        r"|io\.bidmachine|net\.pubnative|sg\.bigo\.ads|com\.appodeal|com\.explorestack|com\.kidoz|com\.verve|com\.anythink"
        r"|com\.hyprmx|com\.tradplus|com\.ogury)\.")
_SDK_CLASS = re.compile(_SDK)

_AD_PART = (r"(?:view|container|layout|holder|frame|banner|block|box|wrapper|slot|space|unit|native|mob|choices|sense"
            r"|sbygoogle|bygoogle|iframe)")
_AD_ID = re.compile(
    rf"(?<!\S)(?:(?:banner|native|frame|layout|container|view|fl|fr|ll|rl|cl|inter|max)?ads?{_AD_PART}*|aswift|abgcp?|abgac"
    r"|mys|mrec|taboola|outbrain|mgid|applovin|iron ?source|unity ?ads?|vungle|mintegral|mbridge|pangle|admob"
    r"|audience network|quang ?cao|sponsored|interstitial"
    r"|(?:fl|fr|ll|rl|layout|frame|shimmer|container) native|native (?:small|medium|big|large|full|media|container))(?!\S)")
# One asset of a native ad. The rest of the ad surrounds it.
_AD_ASSET_ID = re.compile(
    r"(?<!\S)ads? (?:.* )?(?:headline|body|call to action|cta|icon|media|image|stars|rating|advertiser|price|store|badge"
    r"|label|title|attribution|choices)(?!\S)|(?<!\S)(?:abgcp?|abgac|adchoices)(?!\S)")
_AD_OFFER_ID = re.compile(r"\b(?:remove|no|hide|watch|free|skip|btn|button)\b")  # the app's own button about ads

_BADGES = {_norm(t) for t in (
    "Ad", "Ads", "QC", "Advertisement", "Sponsored", "Sponsored content", "Promoted", "AdChoices", "Ad Choices", "Test Ad",
    "Quảng cáo", "Quang cao", "Được tài trợ", "Tài trợ", "Nội dung được tài trợ", "Quảng cáo thử nghiệm", "Advertising",
    "Advert", "Adv", "Sponsored Ad", "Được quảng cáo", "Nhà tài trợ", "Ad info", "Ad options", "Report ad",
    "Quảng cáo i",  # what remains of 'Quảng cáo ⓘ'
    "Nội dung tài trợ", "Bài viết được tài trợ", "Nội dung quảng cáo", "Tin tài trợ",
    "विज्ञापन", "प्रायोजित", "广告", "広告", "광고", "โฆษณา", "Iklan", "Anuncio", "Annonce",
    # Calls to action used by ads only. 'Cài đặt' alone is also the Settings button.
    "Install", "Install now", "Cài đặt ngay", "Visit site", "Truy cập trang web", "Shop now", "Google Play")}
_BADGE_LINE = _Phrases("ad choices|lựa chọn quảng cáo|được quảng cáo bởi|test ad|why this ad|ads by google|close ad|close this ad|stop seeing this ad|visit advertiser"
                       "|quảng cáo thử nghiệm|quảng cáo của google|tại sao có quảng cáo này|đóng quảng cáo")
# 'Quảng cáo · Royal Match' and 'Ad by Google', but not the setting 'Quảng cáo được cá nhân hóa'.
_BADGE_LEAD = re.compile(
    r"\s*(?:ads?|sponsored|promoted|advertisement|quảng cáo|được tài trợ)\s*(?:[·•∙|:]|\s[-–—]\s|\s(?:by|from|bởi|từ)\s)")
_BADGE_COUNT = re.compile(r"(?:ad|ads|quang cao)(?: \d+)+(?: (?:of|tren) \d+(?: \d+)*)?")
# On top of a game these belong to an ad. Elsewhere they are normal buttons.
_OFFERS = _Phrases("download|play now|play|open|get|learn more|see more|mở|tải|chơi ngay|chơi|tìm hiểu thêm|xem thêm")
_CONSENT = _Phrases("consent|personal data|dữ liệu cá nhân|captcha|im not a robot")


@lru_cache(4096)
def _badge(text):
    words = _norm(text)
    return (words in _BADGES or bool(_BADGE_COUNT.fullmatch(_plain(words))) or _BADGE_LINE.found(words) or
            len(text) <= 80 and bool(_BADGE_LEAD.match(unicodedata.normalize("NFC", text).casefold())))


def ad_screen(component: str) -> bool:
    """True when the focused window 'pkg/class' is a full-screen ad activity."""
    match = re.search(r"([\w.$]+)/([\w.$]+)", component or "")
    if not match:
        return False
    package, name = match.groups()
    name = package + name if name.startswith(".") else name
    folders, _, simple = name.rpartition(".")
    # 'com.network.ads.X' is an ad inside com.my.app, but not inside com.my.ads itself.
    foreign = set(folders.split(".")) - set(package.split("."))
    return (bool(_SDK_CLASS.match(name)) or not {"ad", "ads"}.isdisjoint(foreign) or
            not {"ad", "ads", "interstitial", "rewarded"}.isdisjoint(_ident(simple).split()))


# --- snapshot ---------------------------------------------------------------

def parse(raw: bytes) -> ET.Element | None:
    """Read a uiautomator dump, ignoring any text around <hierarchy>."""
    raw = raw or b""
    start = raw.find(b"<hierarchy")
    end = raw.find(b"</hierarchy>", start)
    if start < 0 or end < 0:
        return None
    text = raw[start:end + len(b"</hierarchy>")].decode("utf-8", "replace")
    # Older Android writes an emoji as two surrogate references, and some apps
    # put control characters in their labels. Both make the XML invalid.
    text = re.sub(r"&#(?:x([0-9a-fA-F]+)|(\d+));", _character, text)
    text = text.encode("utf-16", "surrogatepass").decode("utf-16", "replace")
    text = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ufffe\uffff]", "", text)
    try:
        return ET.fromstring(text)
    except ET.ParseError:
        return None


def _character(match):
    code = int(match[1], 16) if match[1] else int(match[2])
    # Leave &#10; and the markup characters (&#38; is '&') escaped.
    if code >= 128 and code < 0x110000:
        return chr(code)
    return match[0] if code >= 32 or code in (9, 10, 13) else ""


@dataclass(eq=False)
class _Node:
    parent: _Node | None
    order: int
    package: str
    kind: str
    ident: str
    rect: tuple | None
    texts: list
    clickable: bool
    checkable: bool
    enabled: bool
    selected: bool
    scrolls: bool
    scrollable: bool       # says so itself, not only by its class
    typed: bool            # a text input
    children: list
    ad: bool = False
    control: _Node | None = None  # the nearest button this node belongs to, itself included


_GAME = re.compile(r"\b(?:godot|unity|cocos|libgdx)\b")


@lru_cache(4096)
def _ident(name):
    return " ".join(re.findall(r"[A-Z]+(?=[A-Z][a-z])|[A-Z]?[a-z]+|[A-Z]+|\d+", name)).casefold()


def _meet(a, b):
    left, top, right, bottom = max(a[0], b[0]), max(a[1], b[1]), min(a[2], b[2]), min(a[3], b[3])
    return (left, top, right, bottom) if left < right and top < bottom else None


def _area(rect):
    return (rect[2] - rect[0]) * (rect[3] - rect[1]) if rect else 0


def _inside(node, ancestor):
    while node is not None and node is not ancestor:
        node = node.parent
    return node is not None


def _read(tree, display):
    """Visible nodes in document order, clipped to the display and their scroller."""
    nodes = []
    roots = [tree] if tree.tag == "node" else list(tree)
    stack = [(el, None, display) for el in reversed(roots)]
    while stack:
        el, parent, clip = stack.pop()
        if el.tag != "node" or el.get("visible-to-user") == "false":
            continue
        bounds = re.fullmatch(r"\[(-?\d+),(-?\d+)\]\[(-?\d+),(-?\d+)\]", el.get("bounds", ""))
        rect = _meet(tuple(map(int, bounds.groups())), clip) if bounds else None
        kind = el.get("class", "")
        field = typed(el)
        texts = [] if field else [line.strip() for value in (el.get("text", ""), el.get("content-desc", ""))
                                  for line in value.splitlines() if line.strip()]
        scrolls = el.get("scrollable") == "true" or kind.endswith(
            ("RecyclerView", "ListView", "GridView", "ScrollView", "ViewPager"))
        name = el.get("resource-id", "")
        node = _Node(parent, len(nodes), el.get("package", ""), kind, _ident(name.rpartition(":id/")[2]), rect,
                     list(dict.fromkeys(texts)), el.get("clickable") == "true", el.get("checkable") == "true",
                     el.get("enabled") != "false", el.get("selected") == "true", scrolls,
                     el.get("scrollable") == "true", field, [])
        nodes.append(node)
        if parent is not None:
            parent.children.append(node)
        if rect and (scrolls or kind.endswith("WebView")):
            clip = rect
        stack.extend((child, node, clip) for child in reversed(el))
    return nodes


def _subtree(node):
    stack = [node]
    while stack:
        node = stack.pop()
        yield node
        stack.extend(reversed(node.children))


def _tab_row(node):
    """Three or more equal buttons side by side: the app's own navigation."""
    rows = Counter((n.rect[1], n.rect[3], (n.rect[2] - n.rect[0]) // 8)
                   for n in _subtree(node) if n.clickable and n.rect and not n.ad)
    return any(count >= 3 for count in rows.values())


def _ad_block(node, total):
    """Grow from one asset of an unmarked native ad to the whole card."""
    block, parent = node, node.parent
    while parent is not None and not parent.ad:
        if parent.scrolls or _area(parent.rect) > .55 * total or _tab_row(parent):
            break
        block, parent = parent, parent.parent
    return block


def _asset(node):
    return bool(_AD_ASSET_ID.search(node.ident)) and not _AD_OFFER_ID.search(node.ident)


def _find_ads(nodes, display):
    """Mark ad nodes. Return their rectangles, and whether an ad may lie elsewhere too."""
    width, height = display[2:]
    total = width * height
    rects, loose = [], False

    def mark(block):
        for node in _subtree(block):
            node.ad = True
            if node.rect:
                rects.append(node.rect)

    for node in nodes:
        if node.ad:
            continue
        name = node.kind.rpartition(".")[2]
        hinted = _SDK_CLASS.match(node.kind) or _AD_ID.search(_ident(name)) or _AD_ID.search(node.ident)
        if hinted and not _asset(node):
            mark(node)
        elif (name.endswith("WebView") and node.rect and _area(node.rect) < .7 * total and
              not (node.parent and node.parent.kind.endswith("WebView"))):
            # App pages fill the screen. A small web view is a banner, an MREC
            # or an ad frame, also in Flutter and games that give it no name.
            inner = list(_subtree(node))
            words = [t for n in inner for t in n.texts]
            if (not any(_CONSENT.found(_norm(t)) for t in words) and
                    (_area(node.rect) < .45 * total or any(map(_asset, inner)) or any(map(_badge, words)))):
                mark(node)
    for node in nodes:
        if node.ad or not (_asset(node) or any(_badge(t) for t in node.texts)):
            continue
        block = _ad_block(node, total)
        mark(block)
        # A native card carries its own texts. A lone badge can belong to a video
        # ad that plays on the app's surface.
        loose = loose or len({t for n in _subtree(block) for t in n.texts}) < 3
        if block is node and node.rect:
            # Nothing groups the ad with its badge. Keep away from what is around
            # it, unless the ad itself was found right there.
            band = (0, max(0, node.rect[1] - height // 20), width, min(height, node.rect[3] + height * 3 // 10))
            if not any(n.ad and n is not node and n.rect and _area(n.rect) > _area(node.rect) and
                       _meet(n.rect, band) for n in nodes):
                rects.append(band)
    return rects, loose


# --- choice -----------------------------------------------------------------

def _rooms(area, holes, least):
    """All maximal rectangles of `area` left after cutting out `holes`."""
    rooms = [area]
    for hole in holes:
        if not any(_meet(room, hole) for room in rooms):
            continue
        parts = []
        for room in rooms:
            if not _meet(room, hole):
                parts.append(room)
                continue
            left, top, right, bottom = room
            parts += [part for part in ((left, top, hole[0], bottom), (hole[2], top, right, bottom),
                                        (left, top, right, hole[1]), (left, hole[3], right, bottom))
                      if part[2] - part[0] >= least and part[3] - part[1] >= least]
        parts = sorted(set(parts), key=_area, reverse=True)
        rooms = []
        for part in parts:
            if len(rooms) < 60 and not any(_meet(part, room) == part for room in rooms):
                rooms.append(part)
    return rooms


def _spot(rect, holes, least, rng):
    """The centre of a control, or of its largest free part, with a small jitter."""
    rooms = _rooms(rect, holes, least)
    if not rooms:
        return None
    cx, cy = (rect[0] + rect[2]) // 2, (rect[1] + rect[3]) // 2
    def central(room):
        dx, dy = (room[2] - room[0]) / 5, (room[3] - room[1]) / 5
        return room[0] + dx <= cx <= room[2] - dx and room[1] + dy <= cy <= room[3] - dy
    room = next((r for r in rooms if central(r)), None)
    if room is None:
        room = rooms[0]
        cx, cy = (room[0] + room[2]) // 2, (room[1] + room[3]) // 2
    dx, dy = (room[2] - room[0]) * .15, (room[3] - room[1]) * .15
    return (min(room[2] - 1, round(cx + rng.uniform(-dx, dx))),
            min(room[3] - 1, round(cy + rng.uniform(-dy, dy))))


def _point(display, bounds, holes, rng):
    """Anywhere in the central zone of a screen drawn by the app itself."""
    width, height = display[2], display[3]
    zone = _meet((round(width * .12), round(height * .18), round(width * .88), round(height * .82)), bounds)
    rooms = _rooms(zone, holes, max(8, min(width, height) // 25)) if zone else []
    if not rooms:
        return None
    left, top, right, bottom = rng.choices(rooms, [_area(r) for r in rooms])[0]
    return Target(rng.randint(left, right - 1), rng.randint(top, bottom - 1), "", "point", "point")


def _context(control):
    """Texts next to an icon that has none: '[icon] Chia sẻ' in one unclickable box."""
    parent, captions, idents = control.parent, [], []
    for _ in range(3):
        if parent is None or parent.control is not None or parent.scrolls:
            break
        inner = list(_subtree(parent))
        if any(n.control is n and n is not control and not _inside(n, control) for n in inner):
            break
        captions = [n for n in inner if any(map(_norm, n.texts)) and not n.ad]
        idents.append(parent.ident)
        if captions:
            break
        parent = parent.parent
    return captions, idents


def _tab_bar(labels, width, height):
    """The app's own bottom navigation, or []."""
    rows = {}
    for control in labels:
        top, bottom = control.rect[1::2]
        if top > height * .75 and bottom - top < max(width, height) * .12:
            rows.setdefault((top, bottom), []).append(control)
    for row in rows.values():
        texts = [t for c in row for t in labels[c]]
        if len(row) >= 3 and sum(c.rect[2] - c.rect[0] for c in row) > width * .7 and not any(
                _price(t) or _LEGAL.found(_norm(t)) for t in texts):  # plans and legal links of a paywall
            return row
    return []


def _surface(own, total, controls):
    """The view a game draws on, or None.

    Android reports a SurfaceView as a plain android.view.View, and Godot always
    keeps an empty text input next to it. Neither says that this is a form.
    """
    for node in own:
        if "Game view" in node.texts:
            return node
        if _area(node.rect) <= total / 2:
            continue
        if node.kind.endswith(("SurfaceView", "TextureView")):
            return node
        if node.kind == "android.view.View" and not node.children and node.control is None:
            above = node
            while above and not _GAME.search(above.ident):
                above = above.parent
            if above or controls and all(c.typed for c in controls) and not any(n.texts for n in own):
                return node
        # Newer Godot names its view for screen readers and reports it without a size, inside a frame of
        # the full size. That frame can also hold an ad, so it is not the surface itself.
        for view in node.children if node.control is None else ():
            # Its exact name: a row 'Unity 3D' that is scrolled out of sight has no size here either.
            if view.rect is None and view.kind == "android.view.View" and view.texts == ["Godot Engine"] and not any(
                    n.order > view.order and _area(n.rect) > total / 2 and not _inside(n, view) and
                    n.kind.endswith(("WebView", "SurfaceView", "TextureView")) for n in own):  # an ad covers the game
                return view
    return None


def _layout(nodes, package, display):
    """The app's own nodes and its buttons, both without ads. Then what _find_ads() returns."""
    total = _area(display)
    ads, uncertain = _find_ads(nodes, display)
    controls = []
    for node in nodes:
        node.control = node.parent.control if node.parent else None
        # Full-screen clickable containers only catch stray touches.
        # A labelled Button of that size is meant to be pressed: 'Chạm để bước vào'.
        if node.package == package and not node.ad and node.rect and (
                _area(node.rect) <= total / 2 or not ads and node.kind.endswith(".Button") and node.texts and
                not any(map(_dangerous, node.texts))) and (
                node.clickable or node.checkable and node.control is None):
            node.control = node
            controls.append(node)
    return [n for n in nodes if n.package == package and not n.ad and n.rect], controls, ads, uncertain


def game(tree, package, size) -> bool:
    """True when the app draws this screen itself, as a game does. A web page is never one."""
    if tree is None:
        return False
    display = (0, 0, *size)
    nodes, total = _read(tree, display), _area(display)
    if any(n.kind.endswith("WebView") and _area(n.rect) > total / 2 for n in nodes):
        return False
    own, controls, *_ = _layout(nodes, package, display)
    return _surface(own, total, controls) is not None


def hold_still(tree, earlier):
    """Leave only those buttons clickable that were in the same place a moment ago."""
    def key(node):
        return node.get("class"), node.get("resource-id"), tuple(t for n in node.iter("node") for t in (
            n.get("text", ""), n.get("content-desc", "")) if t)

    def box(node):
        return tuple(map(int, re.findall(r"-?\d+", node.get("bounds", "")))) or (0, 0, 0, 0)

    before = {}
    for node in earlier.iter("node") if earlier is not None else ():
        if node.get("clickable") == "true":
            before.setdefault(key(node), []).append(box(node))
    for node in tree.iter("node"):
        if node.get("clickable") == "true":
            now = box(node)
            slack = max(6, min(now[2] - now[0], now[3] - now[1]) // 8)
            if not any(all(abs(a - b) <= slack for a, b in zip(now, then)) for then in before.get(key(node), ())):
                node.set("clickable", "false")


def swipe(tree, package, size):
    """(x, from y, to y) that scrolls the main list of this screen down, or None."""
    if tree is None:
        return None
    display = (0, 0, *size)
    nodes = _read(tree, display)
    # A wheel, a slider or a map would take the swipe for itself and change a value.
    ads = _find_ads(nodes, display)[0] + [n.rect for n in nodes if n.rect and n.kind.endswith(
        ("Picker", "SeekBar", "Slider", "RatingBar", "MapView", "WheelView"))]
    lists = [n for n in nodes if n.package == package and n.scrollable and n.rect and not n.ad and
             "Horizontal" not in n.kind and not n.kind.endswith("ViewPager") and
             n.rect[2] - n.rect[0] >= size[0] * .4 and n.rect[3] - n.rect[1] >= size[1] * .25]
    for node in sorted(lists, key=lambda n: -_area(n.rect)):
        left, top, right, bottom = node.rect
        start, end = round(top + (bottom - top) * .8), round(top + (bottom - top) * .25)
        for part in (.5, .15, .85):
            x = round(left + (right - left) * part)
            if not any(r[0] <= x < r[2] and r[1] <= start < r[3] for r in ads):
                return x, start, end
    return None


def choose(tree, package, size, rng, seen) -> Target | None:
    """Pick one safe random tap, or None when this screen has nothing safe to press.

    `tree` None means the UI could not be read (an animated game). `seen` counts
    earlier taps by Target.key and pushes the choice towards new controls.
    """
    width, height = size
    display = (0, 0, width, height)
    nodes = [] if tree is None else _read(tree, display)
    if not nodes:
        return _point(display, display, [], rng)
    if not any(n.package == package for n in nodes):
        return None  # a permission or system dialog, never ours to press

    total, short, long = width * height, min(size), max(size)
    least = max(6, short // 50)
    own, controls, ads, uncertain = _layout(nodes, package, display)
    labels = {c: [] for c in controls}
    for node in own:
        if node.control is not None:
            labels[node.control] += [t for t in node.texts if t not in labels[node.control]]
    nested = {c.parent.control for c in controls if c.parent and c.parent.control}
    # A web page lists every dialog it could show, open or not. What such a dialog can do lies in its own
    # buttons, which are looked at one by one; its background does nothing and hides nothing.
    dialogs = {c for c in nested if c.kind.endswith("Dialog")}
    # A panel that holds buttons can also hold the question they answer.
    free = [t for n in own if n.control is None or n.control in nested for t in n.texts if len(t) <= 300]
    inputs = [n for n in own if n.typed]
    named = {c for c in controls if any(_norm(t) for t in labels[c])}
    closing = {c for c in controls if _declines(labels[c]) or c not in named and _ID_DISMISS.search(c.ident)}
    tabs = _tab_bar(labels, width, height)

    def corner(control):  # where a page keeps its back arrow or its menu
        return control.rect[2] <= short * .2 and control.rect[1] <= long * .08

    # A mail also has a row of icons at its bottom: archive, delete, reply. But it has a way back.
    navigates = any(t.selected for t in tabs) or not any(corner(c) and (c in closing or c not in named) for c in controls)
    texts = [t for n in own for t in n.texts]
    # A price can be split over two views: '49.000' and '₫/tháng'.
    # The prices of a plan can still be loading.
    priced = any(map(_price, texts)) or _price(" ".join(texts)) or any(_PLANS.leads(_norm(t)) for c in controls for t in labels[c])
    selling = (any(_RENEWS.found(_norm(t)) for t in free) or priced and
               (any(_RESTORES.found(_norm(t)) for t in texts) or any(_SELLS.found(_norm(t)) for t in free)))
    # 'Youtube Premium −79.000 ₫' in a list of expenses sells nothing: no button could be the offer.
    selling = selling and any(c not in closing and (c not in named or any(
        _dangerous(t) or _TAKES.leads(_norm(t)) or _PLANS.leads(_norm(t)) for t in labels[c])) for c in controls)
    asking = any(_ASKS.found(_norm(t)) or "?" in t and _dangerous(t) for t in free)
    ways_out = closing if len(controls) <= 4 else set()
    if ways_out:
        # Two answers make a question, whatever the text says: 'Chốt hóa đơn' [Hủy] [Đồng ý].
        said = [[_norm(t) for t in labels[c]] for c in controls]
        asking = asking or any(_WARNS.found(_telling(t)) for t in free) or (
            any(map(_REFUSES.equals, sum(said, []))) and any(map(_AGREES.leads, sum(said, []))))
    dialog = asking and not all(map(corner, ways_out))

    banned = []
    safe = []
    for control in controls:
        words = labels[control]
        captions, idents = ([], []) if control in named else _context(control)
        said = words + [t for n in captions for t in n.texts]
        closes = control in closing
        refused = (any(map(_dangerous, said)) or len(said) > 1 and not closes and _dangerous(" ".join(said)) or
                   any(_ID_DANGER.search(i) for i in [control.ident, *idents]))
        if control.typed or refused:
            banned.append(control)
            continue
        if not control.enabled or any(_inside(i, control) for i in inputs):
            continue
        left, top, right, bottom = control.rect
        small = max(right - left, bottom - top) <= short * .2
        agrees = any(_AGREES.leads(_norm(t)) for t in words)
        if selling and not closes:
            if tabs:  # an offer on a normal page, or a paywall that is one of the tabs
                if control not in tabs and (control not in named or agrees):
                    continue
            elif control in named or not small or bottom > height * .2:
                continue  # only a way out of a paywall, or the small nameless X at its top
        if asking and not closes and (dialog or control not in named or agrees):
            continue
        if control not in named and not closes and (
                control.parent and control.parent.control is not None or  # acts on that row: delete, call, share
                any(min(bottom, i.rect[3]) - max(top, i.rect[1]) > (bottom - top) / 2 for i in inputs)):  # send
            continue
        # An icon that nothing names can be a bin, a log-out or a call button.
        known = (closes or control.checkable or not _ID_BLANK.fullmatch(control.ident) or any(map(_readable, words)) or
                 corner(control) or selling and not tabs or  # the X from above
                 any(left < sum(n.rect[::2]) / 2 < right for n in captions if n.rect))  # a caption above or below it
        if not known and (small if control not in tabs else not navigates):
            continue
        safe.append(control)
    # A nameless frame around a refused button is the same button.
    safe = [c for c in safe if c in named or not any(b is not c and _inside(b, c) for b in banned)]

    pad = short // 50
    holes = [(r[0] - pad, r[1] - pad, r[2] + pad, r[3] + pad) for r in ads]
    holes += [n.rect for n in banned + inputs if n not in dialogs]
    holes += [n.rect for n in nodes if n.rect and (
        n.ident in ("status bar background", "navigation bar background") or
        n.package != package and _area(n.rect) <= total / 2)]

    bounds = display if tree.tag != "node" else nodes[0].rect
    if bounds is None:
        return None
    surface = _surface(own, total, controls)
    if surface:  # a native view over a game that has no name or an offer can be part of an ad
        safe = [c for c in safe if _inside(c, surface) or
                (c in named or c.ident) and not any(_OFFERS.leads(_norm(t)) for t in labels[c])]
    if not (selling or asking or uncertain) and (
            surface or not controls and not inputs and sum(map(len, texts)) <= 60):
        # Small native views over a game are nearly always ads, named or not.
        overlays = [n.rect for n in nodes if n.rect and _area(n.rect) <= total / 2]
        point = _point(display, bounds, holes + overlays, rng)
        if point and (not safe or rng.random() < .5):
            return point

    edge = round(long * .03)
    side = edge if width > height else 0  # the navigation bar moves to a side in landscape
    zone = _meet((side, edge, width - side, height - edge), bounds)
    spots = Counter()
    for key, count in seen.items():
        spots[key.partition("|")[0]] += count
    options = []
    for control in safe:
        rect = zone and _meet(control.rect, zone)
        if not rect or min(rect[2] - rect[0], rect[3] - rect[1]) < least:
            continue
        over = [c.rect for c in controls if c is not control and (
            _inside(c, control) or c.order > control.order and not _inside(control, c) and c not in dialogs)]
        spot = _spot(rect, holes + over, least, rng)
        if not spot:
            continue
        step = max(1, short // 16)
        place = f"{sum(control.rect[::2]) // 2 // step}:{sum(control.rect[1::2]) // 2 // step}"
        words = labels[control]
        label = " ".join(filter(_readable, words)) or control.ident or "nút không có chữ"
        # A counter or a clock in the label must not make the button look new.
        key = f"{place}|{control.ident}|{re.sub(r'[0-9]+', '#', _norm(' '.join(words)))}"
        # Same place under another label is often the same button ('Phát' / 'Dừng').
        tried = seen.get(key, 0) + .35 * (spots[place] - seen.get(key, 0)) + control.selected
        label = EMAIL.sub("(email)", label)  # before it is cut: half an address is still one
        label = label if len(label) <= 40 else label[:39].rstrip() + "…"
        options.append((Target(*spot, label, key, "button"), tried, 1 if control in named else .4))
    if not options:
        return None
    fewest = min(tried for _, tried, _ in options)
    return rng.choices([o[0] for o in options], [w * .05 ** (tried - fewest) for _, tried, w in options])[0]
