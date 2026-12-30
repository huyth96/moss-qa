"""A bounded Google Play installation on the already selected phone.

Only the current Play details task can supply an action. Neither screen contents
nor raw Android intents are written to disk or included in the result log.
"""
from __future__ import annotations
from dataclasses import dataclass
import re
import time
import unicodedata
from urllib.parse import urlsplit, parse_qs
import xml.etree.ElementTree as ET

STORE = "com.android.vending"
INSTALL = {"install", "cài đặt"}
UPDATE = {"update", "cập nhật"}
OTHER_DEVICE = {"installed", "đã cài đặt"}
OTHER_DEVICES = ("available on more devices", "available on other devices", "có trên nhiều thiết bị", "có trên các thiết bị", "có trên thiết bị khác", "có sẵn trên")
REMOVE = {"uninstall", "gỡ cài đặt"}
NEWS = ("what's new", "what’s new", "tính năng mới", "có gì mới", "thông tin mới")
MORE_DEVICES = {"install on more devices", "cài đặt trên các thiết bị khác",
                "cài đặt trên nhiều thiết bị hơn", "cài đặt trên thiết bị khác"}
DEVICE_CHOICE = "CH Play yêu cầu chọn thiết bị. Hãy cài trực tiếp trên máy cần kiểm thử."
LOCAL_CAPTION = re.compile(r"(?:install on (?:tablet|phone|this device)\. more devices available\.?"
                           r"|cài đặt trên (?:máy tính bảng|điện thoại|thiết bị này)\. "
                           r"(?:có thêm thiết bị|có các thiết bị khác|có thêm thiết bị khác|còn thiết bị khác)\.?)")
PENDING = ("pending", "installing", "downloading", "đang chờ", "đang cài đặt", "đang tải xuống")
DETAILS = ("about this app", "about this game", "data safety", "add to wishlist",
           "giới thiệu về ứng dụng", "giới thiệu về trò chơi", "an toàn dữ liệu",
           "thêm vào danh sách yêu thích", "thêm vào danh sách mong muốn",
           "thông tin về ứng dụng", "thông tin về trò chơi")
BLOCKS = (
    (("verify it", "verify your", "sign in", "authentication required", "authentication is required", "enter your password",
      "confirm your identity", "complete account setup", "đăng nhập", "xác minh", "nhập mật khẩu"),
     "CH Play yêu cầu đăng nhập hoặc xác minh tài khoản."),
    (("add a payment", "payment method", "complete your purchase", "verify payment", "buy now",
      "phương thức thanh toán", "xác nhận mua", "mua ngay"),
     "CH Play yêu cầu thanh toán. Moss QA chỉ cài ứng dụng miễn phí."),
    (("not available", "isn't available", "isn’t available", "not compatible", "isn't compatible",
      "isn’t compatible", "not found", "item not found", "not eligible", "không có sẵn",
      "không tương thích", "không có ở quốc gia", "không tìm thấy", "không dành cho"),
     "CH Play không cung cấp ứng dụng cho máy này. Kiểm tra quyền thử nghiệm và khả năng tương thích."),
    (("something went wrong", "no internet connection", "try again", "can't install", "can’t install",
      "couldn't install", "couldn’t install", "not enough space", "free up space", "không thể cài đặt",
      "không đủ dung lượng", "đã xảy ra lỗi", "thử lại"),
     "CH Play không thể cài ứng dụng. Kiểm tra mạng, dung lượng và trang ứng dụng."),
    (("choose a device", "choose devices", "choose where to install", "select a device",
      "chọn thiết bị để cài đặt", "chọn thiết bị khác", "chọn nơi cài đặt"),
     DEVICE_CHOICE),
)
# "đ" needs a word end: "345 đánh giá" is a review count, not a price.
PRICE = re.compile(r"[$€£¥₹₫]\s*\d|\d[\d.,]*\s*(?:[$€£¥₹₫]|đ\b|usd\b|vnd\b|eur\b|gbp\b)", re.I)
# The numbers under an app's title: size, rating, downloads and age rating.
FACTS = (
    re.compile(r".*?\d[\d.,]*\s*(?:kb|mb|gb|kib|mib|gib)\b"),
    re.compile(r"(?:average rating|xếp hạng trung bình|điểm xếp hạng trung bình)\b|\d[.,]\d\s*(?:★|star|sao)"),
    re.compile(r"(?:downloads|downloaded|lượt tải|đã tải xuống|đã được tải xuống)\b|\d.*\b(?:downloads|lượt tải)"),
    re.compile(r"(?:content rating|rated for|xếp hạng nội dung|mức phân loại nội dung|phù hợp với|pegi)\b"
               r"|(?:dành cho|xếp hạng) \d+|\d+\+$"),
)
WAIT_SECONDS = 300
UPDATE_SECONDS = 900  # a game can be hundreds of megabytes
STORE_START_SECONDS = 15
# Android 9 and 10 print TaskRecord{… A=package …}, later versions Task{… A=uid:package …}.
STORE_TASK = re.compile(r"(?m)^\s*\*\s*Recent #\d+:\s*Task(?:Record)?\{[^\r\n]*?#(\d+)\b[^\r\n]*"
                        r"\bA=(?:\d+:)?" + re.escape(STORE) + r"(?=[\s}])([^\r\n]*)")


class InstallUnavailable(RuntimeError):
    """Reason to skip this phone without touching any other control."""


@dataclass(frozen=True)
class Action:
    bounds: tuple
    identity: tuple


def installed(session, package):
    out = session.shell(f"pm path {package} || true")
    if re.search(r"(?m)^package:/", out):
        return True
    if out:
        raise RuntimeError("Không xác minh được gói đã cài.")
    return False


def details_task(raw, package):
    """Accept only the first recent task and its own base intent.

    Every caller also checks that Play is in front. Android 9 to 11 (`StackId=`)
    print no visibility or a stale one, Android 14 and later none at all.
    """
    records = re.split(r'(?m)^\s*\*\s*Recent #', raw, maxsplit=2)
    if len(records) < 2:
        return None
    first = records[1]
    task = re.match(r'0:\s*Task(?:Record)?\{[^\r\n]*?#(\d+)\b([^\r\n]*)', first)
    intent = re.search(r"(?m)^\s*intent=\{([^\r\n}]*)\}", first)
    if not task or not intent or (' visible=false' in task[2] and ' StackId=' not in task[2]):
        return None
    tokens = intent[1].split()
    if ('act=android.intent.action.VIEW' not in tokens or
            not any(t.startswith('cmp='+STORE+'/') for t in tokens)):
        return None
    urls = [p[4:] for p in tokens if p.startswith("dat=")]
    if len(urls) != 1:
        return None
    try:
        u = urlsplit(urls[0])
        if not ((u.scheme == 'market' and u.netloc == 'details' and not u.path) or
                (u.scheme in ('http','https') and (u.netloc,u.path) in (
                    ('market.android.com','/details'), ('play.google.com','/store/apps/details')))):
            return None
        if parse_qs(u.query, keep_blank_values=True).get('id') != [package]:
            return None
    except ValueError:
        return None
    return task[1]


def current_task(session, package):
    # Only retrieve the most recent task header and its first base intent.
    raw = session.shell(r"dumpsys activity recents | grep -E 'Recent #|intent=\{' | head -2")
    return details_task(raw, package)


def _store_tasks(session):
    """What `am stack remove` needs for each Play window: the stack before Android 12, then the task."""
    raw = session.shell("dumpsys activity recents | grep -F 'Recent #' || true")
    tokens = []
    for task, rest in STORE_TASK.findall(raw):
        stack = re.search(r"\bStackId=(-?\d+)", rest)
        tokens.append(stack[1] if stack else task)
    return tokens


def close_old_listings(session):
    """Drop Play windows left by an earlier app, before opening a new listing.

    Play reuses its open task, and Android then keeps the *first* package in the
    base intent. One listing that failed would make current_task() reject every
    later app on this phone, even with the right page on screen.
    """
    old = _store_tasks(session)
    for token in old:
        if int(token) < 0:
            continue  # listed in recents without an open window
        session.pause()
        session.shell(f"am stack remove {token} || true")
    if old:
        session.pause(.5)
        if _store_tasks(session):
            # Stops downloads too, so only when Android ignored the request above.
            session.shell(f"am force-stop {STORE}")
            session.pause(1)


def leave_listing(session, package):
    """Finish our Play detail page before the next app on the same phone.

    Play may reuse a single activity and keep the *previous* package in
    recents. On the tablet layout the first Back can leave the page open.
    Never navigate once the exact task or the foreground app has changed.
    """
    if not session.foreground(STORE):
        return
    token = current_task(session, package)
    if not token:
        return
    for _ in range(2):
        session.pause()
        if current_task(session, package) != token or not session.foreground(STORE):
            return
        session.input("keyevent KEYCODE_BACK")
        session.pause(1)


def _labels(node):
    if node.get('password') == 'true' or node.get('visible-to-user') == 'false':
        return set()
    # Play writes 'Cài đặt' with separate combining marks.
    return {' '.join(unicodedata.normalize('NFC', v).split()).casefold() for v in
            (node.get('text',''),node.get('content-desc','')) if v.strip()}


def _rect(e):
    m = re.fullmatch(r'\[(\d+),(\d+)\]\[(\d+),(\d+)\]',e.get('bounds',''))
    if m:
        x,y,r,b=map(int,m.groups())
        if r-x >= 3 and b-y >= 3:
            return (x,y,r,b)


def _local_install_bounds(target, labels, parents):
    """For a split Play button tap only the text to the left of its menu."""
    rect = _rect(target)
    own = set().union(*(labels.get(e, set()) for e in target.iter()))
    nested = [n for n in target.iter() if n is not target and n.get("clickable") == "true"]
    menus = {n for n, names in labels.items() if names & MORE_DEVICES}
    if not menus:
        return rect if not nested and own and own <= INSTALL else None

    # Play draws an outer Install button containing a second, clickable arrow.
    # A standalone device selector, overlapping actions or a shared tap area
    # offer no safe local target. The hint specifies the current device class.
    if not rect or len(nested) != 1 or not own <= INSTALL | MORE_DEVICES:
        raise InstallUnavailable(DEVICE_CHOICE)
    arrow = nested[0]
    arrow_box = _rect(arrow)
    if (not arrow_box or parents.get(arrow) is not target or
            not menus.issubset(set(arrow.iter())) or arrow.get("enabled") != "true" or
            any(labels[n] & INSTALL for n in arrow.iter()) or
            not any(n.get("class", "").endswith("Button") for n in arrow.iter()) or
            not any(n.get("class", "").endswith("Button") for n in target)):
        raise InstallUnavailable(DEVICE_CHOICE)
    row = parents.get(target)
    if row is None or not any(n.get("clickable") != "true" and
                               any(LOCAL_CAPTION.fullmatch(t) for t in labels.get(n, ())) for n in row):
        raise InstallUnavailable(DEVICE_CHOICE)
    # The details section lower down may have unrelated filter chips.
    # A device selection list in the install header is never safe to click.
    for n, names in labels.items():
        if any(t.startswith(DETAILS[:3] + ("giới thiệu về", "an toàn dữ liệu")) for t in names):
            break
        if n.get("checkable") == "true" or n.get("class", "").endswith(("CheckBox", "RadioButton")):
            raise InstallUnavailable(DEVICE_CHOICE)
    boxes = {_rect(n) for n in target.iter() if labels[n] & INSTALL}
    if len(boxes) != 1 or None in boxes:
        raise InstallUnavailable(DEVICE_CHOICE)
    text_box = boxes.pop()
    x, y, r, b = rect
    left, top, right, bottom = text_box
    ax, ay, ar, ab = arrow_box
    if not (x <= left < right < ax < ar <= r and
            y <= top < bottom <= b and y <= ay < ab <= b and min(ab, bottom) > max(ay, top)):
        raise InstallUnavailable(DEVICE_CHOICE)
    return text_box


def parse_page(raw):
    """Reduce a Play XML snapshot to one verified main listing button, or no click."""
    start,end=raw.find(b'<hierarchy'),raw.rfind(b'</hierarchy>')
    if start<0 or end<start:
        return None
    try:
        root=ET.fromstring(raw[start:end+12])
    except ET.ParseError:
        return None
    elements=list(root.iter('node'))
    if not elements or any(e.get('package')!=STORE for e in elements):
        return None
    parents={e:parent for parent in root.iter() for e in parent}
    labels={e:_labels(e) for e in elements if e.get('package')==STORE}
    texts=set().union(*labels.values())
    for phrases,message in BLOCKS:
        if any(t.startswith(phrases) for t in texts):
            raise InstallUnavailable(message)
    if any(t.startswith(tuple(MORE_DEVICES)) and t not in MORE_DEVICES for t in texts):
        raise InstallUnavailable(DEVICE_CHOICE)
    if any(e.get('password')=='true' or e.get('class','').endswith(('EditText','Dialog'))
           for e in elements):
        raise InstallUnavailable('CH Play đang yêu cầu nhập liệu hoặc xác nhận. Hãy kiểm tra thủ công.')
    if any(t.startswith(PENDING) for t in texts) and texts & {'cancel','hủy','huỷ'}:
        return 'pending'
    if any(t in {'open','mở','play','chơi','uninstall','gỡ cài đặt','update','cập nhật'} for t in texts):
        return None
    targets=set()
    for node,values in labels.items():
        if not values.intersection(INSTALL):
            continue
        match=node
        for _ in range(4):
            if (match is None or match.get('package')!=STORE or
                    match.get('enabled')!='true' or match.get('visible-to-user')=='false'):
                raise InstallUnavailable("Nút cài đặt chưa sẵn sàng. Kiểm tra CH Play.")
            if match.get('clickable')=='true':
                targets.add(match)
                break
            match=parents.get(match)
    if len(targets)>1:
        raise InstallUnavailable("CH Play có nhiều nút cài đặt. Không chọn được ứng dụng một cách chắc chắn.")
    if not targets:
        if texts & MORE_DEVICES:
            raise InstallUnavailable(DEVICE_CHOICE)
        if any(PRICE.search(t) for t in texts if len(t)<42):
            raise InstallUnavailable("Có giá bán trên CH Play. Hãy kiểm tra và cài thủ công.")
        return None
    target=targets.pop()
    rect=_rect(target)
    if not rect:
        return None
    if not any(e.get('class','').endswith('Button') for e in target.iter()):
        return None
    tap_box = _local_install_bounds(target, labels, parents)
    if not tap_box:
        return None
    # Require a Play details column, a title and developer above the control
    # and an independent listing landmark. Reject install controls inside ads.
    landmark=any(t.startswith(DETAILS) for t in texts)
    before=[e for e in elements[:elements.index(target)] if e in labels]
    if any(t.startswith(('about this app','about this game','data safety','giới thiệu về ứng dụng',
                         'giới thiệu về trò chơi','sponsored','suggested for you','more apps to try',
                         'được tài trợ','đề xuất cho bạn','quảng cáo được tài trợ'))
           for e in before for t in labels[e]):
        return None
    x,y,r,b=rect
    identity=[]
    for el in before:
        box=_rect(el)
        if (not box or box[3]>y+1 or box[2]<=x or box[0]>=r or
                not el.get('class','').endswith('TextView')):
            continue
        identity.extend(sorted(labels[el]))
    if len(set(identity))<2 or any(PRICE.search(t) for t in identity):
        return None
    # The tablet layout may place ads beside the details pane. Require the
    # title, publisher and file-size/rating row above this action in its pane.
    # A phone nests its single column up to two levels deeper.
    pane=parents.get(target)
    for _ in range(3):
        pane=parents.get(pane)
        if pane is None or pane.get('package')!=STORE:
            return None
        primary=set()
        for el in pane.iter():
            if el is target:
                break
            box=_rect(el)
            if box and box[3]<=y+1 and box[2]>x and box[0]<r:
                primary.update(labels.get(el,set()))
        facts=sum(any(fact.match(t) for t in primary) for fact in FACTS)
        # On a short phone the sections below the screenshots are off screen.
        if set(identity[-2:]).issubset(primary) and facts>=(1 if landmark else 2):
            break
    else:
        return None
    if any(PRICE.search(t) for t in primary):
        return None
    return Action(tap_box,tuple(identity))


def _snapshot(session):
    return parse_page(session.dump())


def _wait_for_package(session, package, note):
    deadline=time.monotonic()+WAIT_SECONDS
    check_at=time.monotonic()+10
    while time.monotonic()<deadline:
        session.pause()
        if installed(session,package):
            note('Đã xác nhận gói ứng dụng trên máy.')
            return
        if time.monotonic()>=check_at:
            if not session.foreground(STORE):
                if installed(session,package):
                    return
                raise InstallUnavailable('CH Play không còn ở phía trước. Kiểm tra xác minh hoặc quyền truy cập.')
            _snapshot(session)  # check for a blocking dialog, never tap a second time
            remaining=max(0,int(deadline-time.monotonic()))
            note(f'Đang đợi CH Play cài đặt · còn tối đa {remaining} giây')
            check_at=time.monotonic()+14
        session.pause(min(2,max(0,deadline-time.monotonic())))
    if not installed(session,package):
        raise InstallUnavailable("Quá 5 phút chờ CH Play. Chưa thấy gói ứng dụng trên máy.")


def install(session,package,note):
    """Called only after the exact package was confirmed absent."""
    session.pause()
    note("Đang mở trang ứng dụng trên CH Play…")
    close_old_listings(session)
    session.close_shade()
    listing=f"am start -W -a android.intent.action.VIEW -d 'market://details?id={package}' -p {STORE} 2>&1 || true"
    session.unsure=False
    result=session.shell(listing,timeout=45)
    if session.unsure:  # the connection dropped: opening the page twice does no harm
        result=session.shell(listing,timeout=45)
    # A cold Play can outlast the wait of `am start`. The checks below decide.
    if not re.search(r'(?m)^Status:\s*(?:ok|timeout)\s*$',result) or 'Error:' in result:
        raise InstallUnavailable('Không mở được trang ứng dụng. Kiểm tra CH Play trên máy.')
    deadline=time.monotonic()+55
    # Play starts cold after close_old_listings(). On a slow phone its window can
    # take a few seconds to get focus. Waiting is safe: a tap still needs Play
    # in front and the same verified listing twice in a row.
    settled=time.monotonic()+STORE_START_SECONDS
    previous=None
    reason='Không nhận diện được nút Cài đặt miễn phí trên trang ứng dụng.'
    session.pause(2)
    while time.monotonic()<deadline:
        if installed(session,package):
            note('Ứng dụng đã có trên máy.')
            return
        if not session.foreground(STORE):
            if time.monotonic()<settled:
                previous=None
                session.pause(1)
                continue
            raise InstallUnavailable('CH Play yêu cầu xử lý thủ công hoặc không còn ở phía trước.')
        action=_snapshot(session)
        token=current_task(session,package)
        if not token:
            previous=None
            reason='Không xác minh được đúng trang ứng dụng trên CH Play. Hãy kiểm tra tên gói và quyền truy cập.'
        elif action=='pending':
            note('CH Play đang tải ứng dụng. Đợi cài đặt hoàn tất…')
            break
        elif isinstance(action,Action):
            if previous==(token,action):
                if not session.foreground(STORE) or current_task(session,package)!=token:
                    raise InstallUnavailable('CH Play đã chuyển trang. Đã dừng trước khi bấm cài đặt.')
                x,y,r,b=action.bounds
                session.pause()
                session.unsure=False
                session.input(f'tap {(x+r)//2} {(y+b)//2}')
                if session.unsure:
                    # Lost on its way or not: the page shows which, after the same checks.
                    previous=None
                    deadline=time.monotonic()+55
                    continue
                note('Đã bấm Cài đặt trên CH Play. Đợi tối đa 5 phút…')
                break
            previous=(token,action)
            note('Đang xác nhận nút Cài đặt của đúng ứng dụng…')
        else:
            previous=None
        session.pause(1)
    else:
        raise InstallUnavailable(reason)
    _wait_for_package(session,package,note)


def parse_update(raw):
    """The Update button of the listing on screen, 'pending', 'none' when Play offers no update, or None."""
    start,end=raw.find(b'<hierarchy'),raw.rfind(b'</hierarchy>')
    if start<0 or end<start:
        return None
    try:
        root=ET.fromstring(raw[start:end+12])
    except ET.ParseError:
        return None
    elements=list(root.iter('node'))
    if not elements or any(e.get('package')!=STORE for e in elements):
        return None
    parents={e:parent for parent in root.iter() for e in parent}
    labels={e:_labels(e) for e in elements}
    texts=set().union(*labels.values())
    if any(e.get('password')=='true' or e.get('class','').endswith(('EditText','Dialog')) for e in elements):
        raise InstallUnavailable('CH Play đang yêu cầu nhập liệu hoặc xác nhận. Hãy kiểm tra thủ công.')

    def buttons(words):
        """Each clickable node that holds one of these words and nothing else."""
        found=[]
        for node in elements:
            if not labels[node] & words:
                continue
            for _ in range(5):
                if node is None or node.tag!='node':
                    break
                if node.get('clickable')=='true':
                    own=set().union(*(labels[e] for e in node.iter()))
                    nested=any(e is not node and e.get('clickable')=='true' for e in node.iter())
                    if own<=words and not nested and node.get('enabled')=='true' and _rect(node) and node not in found:
                        found.append(node)
                    break
                node=parents.get(node)
        return found

    # Only the header of an installed app has Uninstall, with Update beside it. An advertised app has neither.
    # Further down, the list of the owner's other devices can repeat both for each of them.
    remove=sorted(buttons(REMOVE),key=lambda n:_rect(n)[1])
    if not remove and not any(t.startswith(DETAILS+NEWS) for t in texts):
        # Not a listing. On one, the notes of a new version may well begin with 'Sign in' or 'Try again'.
        for phrases,message in BLOCKS:
            if any(t.startswith(phrases) for t in texts):
                raise InstallUnavailable(message.replace('không thể cài', 'không thể cập nhật'))
    if texts & {'cancel','hủy','huỷ'} and not texts & UPDATE:
        return 'pending'
    if not remove:
        return None
    x,y,r,b=_rect(remove[0])
    if (len(remove)>1 and _rect(remove[1])[1]<b or
            any(_rect(n) and _rect(n)[1]<y and any(t in OTHER_DEVICE or t.startswith(OTHER_DEVICES) for t in labels[n])
                for n in elements)):
        return None  # that Uninstall belongs to another device
    # Both lie in one flat row. A suggested app at the same height is in another column.
    row=parents.get(remove[0])
    while row is not None and row.tag=='node' and not any(n in row.iter() for n in buttons(UPDATE)):
        row=parents.get(row)
    box=_rect(row) if row is not None and row.tag=='node' else None
    beside=[n for n in buttons(UPDATE) if box and box[3]-box[1]<=3*(b-y) and n in row.iter() and
            _rect(n)[1]<b and _rect(n)[3]>y and (_rect(n)[2]<=x or _rect(n)[0]>=r)]
    if len(beside)==1:
        return Action(_rect(beside[0]),(_rect(remove[0]),))
    return 'none' if not texts & UPDATE else None


def build(session, package):
    """What changes when the app is replaced by another build, '' while it is being replaced."""
    raw=session.shell(f"dumpsys package {package} | grep -m2 -E 'versionCode=|lastUpdateTime=' || true")
    return ' '.join(re.findall(r'versionCode=\d+|lastUpdateTime=[\d: -]+\d',raw))


def update(session, package, note):
    """Called only after the installed app itself refused to go on without an update."""
    session.pause()
    before=build(session,package)
    if not before:
        raise InstallUnavailable('Không đọc được phiên bản đang cài.')
    note('Đang tìm bản mới trên CH Play…')
    close_old_listings(session)
    listing=f"am start -W -a android.intent.action.VIEW -d 'market://details?id={package}' -p {STORE} 2>&1 || true"
    session.close_shade()
    session.unsure=False
    result=session.shell(listing,timeout=45)
    if session.unsure:  # the connection dropped: opening the page twice does no harm
        result=session.shell(listing,timeout=45)
    if not re.search(r'(?m)^Status:\s*(?:ok|timeout)\s*$',result) or 'Error:' in result:
        raise InstallUnavailable('Không mở được trang ứng dụng. Kiểm tra CH Play trên máy.')
    deadline=time.monotonic()+55
    settled=time.monotonic()+STORE_START_SECONDS
    previous=None
    pressed=current=idle=0
    reason='Không nhận diện được nút Cập nhật trên CH Play.'
    session.pause(2)
    while time.monotonic()<deadline:
        session.pause()
        now=build(session,package)
        if now and now!=before:
            note('Đã cập nhật ứng dụng từ CH Play.')
            return
        if not session.foreground(STORE):
            if not pressed and time.monotonic()<settled:
                previous=None
                session.pause(1)
                continue
            raise InstallUnavailable('CH Play yêu cầu xử lý thủ công hoặc không còn ở phía trước.')
        action=parse_update(session.dump())
        token=current_task(session,package)
        if pressed:
            idle=idle+1 if isinstance(action,Action) else 0
            if idle==10:
                raise InstallUnavailable('Đã bấm Cập nhật nhưng CH Play không tải bản mới.')
            session.pause(4)
            continue
        if not token:
            previous=None
            reason='Không xác minh được đúng trang ứng dụng trên CH Play.'
        elif action=='pending':
            pressed=1  # Play was already updating it
        elif action=='none':
            previous=None
            current+=1
            if current==4:  # the page can show an old state for a moment
                raise InstallUnavailable('CH Play chưa có bản mới cho tài khoản trên máy này.')
        elif isinstance(action,Action):
            current=0
            if previous==(token,action):
                if not session.foreground(STORE) or current_task(session,package)!=token:
                    raise InstallUnavailable('CH Play đã chuyển trang. Đã dừng trước khi bấm cập nhật.')
                x,y,r,b=action.bounds
                session.pause()
                session.unsure=False
                session.input(f'tap {(x+r)//2} {(y+b)//2}')
                pressed=1  # also when the cable dropped at that moment: a second tap could land on Cancel
            previous=(token,action)
        else:
            previous=None
        if pressed:
            note(f'Đang cập nhật từ CH Play. Đợi tối đa {UPDATE_SECONDS//60} phút…')
            deadline=time.monotonic()+UPDATE_SECONDS
            reason=f'Quá {UPDATE_SECONDS//60} phút chờ CH Play cập nhật ứng dụng.'
        session.pause(1)
    if build(session,package) not in ('',before):
        note('Đã cập nhật ứng dụng từ CH Play.')
        return
    raise InstallUnavailable(reason)
