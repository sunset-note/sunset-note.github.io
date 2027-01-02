# -*- coding: utf-8 -*-
"""증권사 공식 이벤트 게시판 수집 (그룹 C).

대상: 현대차증권, 다올투자증권, 한화투자증권, 아이엠증권(iM증권), 우리투자증권, 교보증권
제외: 토스증권, 카카오페이증권 — 공개 웹 이벤트 게시판이 없음(앱 내 이벤트만 운영).

각 증권사 공식 홈페이지의 이벤트 목록(또는 그 페이지가 직접 호출하는 XHR)만 읽는다.
로그인·우회·봇차단 회피 없음. 표준 라이브러리만 사용 (Python 3.9).
"""
import datetime
import html as _html
import json
import re
import sys
import time
import urllib.parse
import urllib.request

UA = "Mozilla/5.0"
TIMEOUT = 25
MAX_DETAIL = 15  # 증권사별 상세 페이지 요청 상한

KST = datetime.timezone(datetime.timedelta(hours=9))


def _today():
    return datetime.datetime.now(KST).strftime("%Y-%m-%d")


# ---------------------------------------------------------------- HTTP
def _get(url, data=None, headers=None, enc=None):
    h = {"User-Agent": UA, "Accept": "*/*"}
    if headers:
        h.update(headers)
    body = None
    if data is not None:
        body = urllib.parse.urlencode(data).encode() if isinstance(data, dict) else data
        h.setdefault("Content-Type", "application/x-www-form-urlencoded; charset=UTF-8")
    last = None
    for i in range(2):  # 1회 재시도
        try:
            req = urllib.request.Request(url, data=body, headers=h)
            with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
                raw = r.read()
                cs = enc or r.headers.get_content_charset() or ""
            break
        except Exception as e:  # noqa
            last = e
            if i == 0:
                time.sleep(2)
    else:
        raise last
    cs = (cs or "").lower()
    if cs in ("euc-kr", "euckr", "ks_c_5601-1987", "cp949"):
        return raw.decode("cp949", "replace")
    if cs:
        try:
            return raw.decode(cs)
        except Exception:
            pass
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError:
        return raw.decode("cp949", "replace")


def _text(s):
    s = re.sub(r"<!--.*?-->", " ", s, flags=re.S)
    s = re.sub(r"<(script|style)[^>]*>.*?</\1>", " ", s, flags=re.S | re.I)
    s = re.sub(r"<br\s*/?>|</p>|</li>|</tr>|</h\d>|</div>", " ", s, flags=re.I)
    s = re.sub(r"<[^>]+>", " ", s)
    s = _html.unescape(s).replace("\xa0", " ")
    return re.sub(r"\s+", " ", s).strip()


def _date(s):
    """'2026/12/31', '2026.12.31', '2026-12-31', '2026. 12. 31' -> '2026-12-31'."""
    m = re.search(r"(20\d\d)\s*[./\-년]\s*(\d{1,2})\s*[./\-월]\s*(\d{1,2})", s or "")
    if not m:
        return ""
    y, mo, d = int(m.group(1)), int(m.group(2)), int(m.group(3))
    try:
        return datetime.date(y, mo, d).isoformat()
    except ValueError:
        return ""


_RANGE = re.compile(
    r"(20\d\d\s*[./\-]\s*\d{1,2}\s*[./\-]\s*\d{1,2})\.?\s*(?:\([^)]{1,3}\))?\s*[~\-–]\s*"
    r"((?:20\d\d\s*[./\-]\s*)?\d{1,2}\s*[./\-]\s*\d{1,2})"
)


def _range(s):
    m = _RANGE.search(s or "")
    if not m:
        return "", ""
    a = _date(m.group(1))
    b = m.group(2)
    if not re.match(r"20\d\d", b) and a:
        b = a[:4] + "." + b
    b = _date(b)
    if a and b and b < a:  # 연도 생략 + 해 넘김
        b = str(int(b[:4]) + 1) + b[4:]
    return a, b


# ---------------------------------------------------------------- 분류/요약
_CAT_RULES = [
    ("연금·ISA", r"연금|IRP|ISA|퇴직|TDF|디폴트옵션|\bDC\b"),
    ("계좌개설", r"계좌\s*개설|비대면\s*신규|신규\s*고객|첫\s*거래|첫\s*계좌"),
    ("파생", r"선물|옵션|파생|FX마진|CFD"),
    ("해외주식", r"해외|미국\s*주식|미국주식|외화|달러|환전"),
    ("이전·입고", r"입고|이전|이관|대체입고"),
    ("금융상품", r"채권|RP|발행어음|펀드|ELS|DLS|ELB|DLB|랩|WRAP|신탁|CMA|금현물|금 현물|국민성장"),
    ("국내주식", r"주식|ETF|ETN|수수료|매매|거래"),
]


def _cat(title, body=""):
    if re.search(r"세미나|설명회|강연|모의투자|투자대회", title):
        return "기타"
    if re.search(r"신용|대출|융자|담보|주식대여|대여서비스", title) and not re.search(r"입고|이전", title):
        return "기타"
    for c, p in _CAT_RULES:
        if re.search(p, title, re.I):
            return c
    for c, p in _CAT_RULES:
        if re.search(p, body[:600], re.I):
            return c
    return "기타"


def _tgt_seg(t):
    new = bool(re.search(r"신규|최초\s*(?:계좌\s*)?개설|당사\s*최초", t))
    dor = bool(re.search(r"휴면", t))
    old = bool(re.search(r"기존|누구나|전\s*고객|모든\s*고객|보유\s*고객", t))
    if old:
        return "" if (new or dor) else "기존"
    if new:
        return "신규"
    if dor:
        return "휴면"
    return ""


def _tgt(title, body):
    """'대상' 항목 문구 우선, 없으면 제목으로 판단. 신규+기존 혼합/불명은 ''."""
    for m in re.finditer(r"대상(?!자|에서|\s*제외|\s*여부|\s*종목|\s*상품|\s*계좌)\s*[:：|]?\s*(.{0,60})", body or ""):
        seg = m.group(1)
        if re.search(r"신규|휴면|기존|누구나|전\s*고객|모든\s*고객|보유\s*고객", seg):
            return _tgt_seg(seg)
    if re.search(r"비대면\s*신규|신규\s*고객|계좌\s*개설|첫\s*거래", title):
        return "신규"
    if re.search(r"휴면", title):
        return "휴면"
    return ""


def _how(t):
    if re.search(r"선착순", t):
        return "선착순"
    if re.search(r"추첨", t):
        return "추첨"
    if re.search(r"전원|100\s*%\s*(?:지급|증정)|모두\s*(?:에게\s*)?(?:지급|증정)", t):
        return "전원"
    return ""


def _apply(t):
    if not t:
        return None
    if re.search(r"별도\s*(?:의\s*)?신청\s*(?:없이|불필요)|신청\s*없이|자동\s*(?:적용|참여|지급)", t):
        if not re.search(r"이벤트\s*신청\s*(?:필수|후)|참여\s*신청|신청\s*필수", t):
            return False
    if re.search(r"이벤트\s*(?:참여\s*)?신청|참여\s*신청|신청\s*필수|신청\s*버튼|신청하기|응모", t):
        return True
    return None


_NUM_UNITS = [("억", 10 ** 8), ("천만", 10 ** 7), ("백만", 10 ** 6), ("만", 10 ** 4), ("천", 10 ** 3)]


def _won(s):
    """'1500만', '15백만', '1만 5천', '15,000', '3천만' -> int 원."""
    s = s.replace(",", "").replace(" ", "")
    total, rest = 0, s
    for u, mul in _NUM_UNITS:
        m = re.match(r"(\d+(?:\.\d+)?)" + u, rest)
        if m:
            total += float(m.group(1)) * mul
            rest = rest[m.end():]
    m = re.match(r"(\d+(?:\.\d+)?)", rest)
    if m:
        total += float(m.group(1))
    return int(total)


_AMT = re.compile(r"(\d[\d,]*(?:\.\d+)?\s*(?:억|천만|백만|만|천)?(?:\s*\d[\d,]*\s*(?:천|백)?)?)\s*원")


def _won_norm(t):
    """'1천5백만원'·'1억 5천만원'·'1만 5천원'처럼 단위가 겹친 금액을 숫자 하나로 바꾼다(1500만원·15000만원·15000원).
    '1억 40만원'(1억 넣으면 40만원)처럼 두 금액을 나란히 쓴 표는 합치지 않는다. 수집 파일은 하나씩 따로 받아 쓰므로 ev_a·ev_b·ev_c·ev_coin·ev_sum에 같은 함수를 둔다"""
    f = lambda v: float((v or "0").replace(",", ""))
    t = re.sub(r"(\d[\d,]*(?:\.\d+)?)\s*억\s*(?:(\d)\s*천\s*(?:(\d)\s*백)?\s*(?:(\d)\s*십)?|(\d{1,2},?\d{3}|\d{3}))\s*만(?=\s*원)",
               lambda m: "%d만" % round(f(m[1]) * 10000 + f(m[2]) * 1000 + f(m[3]) * 100 + f(m[4]) * 10 + f(m[5])), t or "")
    t = re.sub(r"(?<![\d.,])(?:(\d)\s*천\s*(\d)\s*백\s*(?:(\d)\s*십\s*)?|(\d)\s*백\s*(\d)\s*십\s*)만(?=\s*원)",
               lambda m: "%d만" % (f(m[1]) * 1000 + (f(m[2]) + f(m[4])) * 100 + (f(m[3]) + f(m[5])) * 10), t)
    return re.sub(r"(?<![\d.,])(\d[\d,]*)\s*만\s*(\d)\s*천(?:\s*(\d)\s*백)?(?=\s*원)", lambda m: "%d" % (f(m[1]) * 10000 + f(m[2]) * 1000 + f(m[3]) * 100), t)


def _amt(t):
    best = 0
    t = _won_norm(t)
    for m in _AMT.finditer(t):
        before = t[max(0, m.start() - 14):m.start()]
        after = t[m.end():m.end() + 6]
        if not (re.search(r"최대|현금|지급|상품권|쿠폰|리워드|캐시백|페이백|지원금|포인트|경품|증정|상금|혜택", before)
                or re.search(r"^\s*(?:지급|증정|상당|캐시백|페이백|리워드|상품권|쿠폰)", after)):
            continue
        if re.search(r"^\s*(?:이상|미만|초과|이하|~|부터|까지\s*입|입금|입고|이전|순입|잔고|매수|거래|한도)", after):
            continue
        if re.search(r"(?:순입금|입금|입고|이전|잔고|매수|거래|평잔|금액|구간|기준|한도|납입|공제|연)\s*\S{0,3}\s*$", before):
            continue
        v = _won(m.group(1))
        if 1000 <= v <= 10 ** 9 and v > best:
            best = v
    return best


_BEN_KW = re.compile(
    r"최대|지급|증정|우대|면제|할인|캐시백|페이백|리워드|무료|쿠폰|상품권|포인트|경품|"
    r"연\s*\d+(?:\.\d+)?\s*%|\d\.\d{2,}\s*%|평생|혜택|금리|상금"
)
_BEN_SKIP = re.compile(r"유의사항|제세공과금|투자자는|손실|예금자보호|준법감시|심사필|변경되거나|중단될|제외됩니다|문의")


def _ben(t, title=""):
    if not t:
        return ""
    t = re.sub(r"(?:이벤트\s*|신청\s*)?기간\s*[:|]?\s*", " ", t)
    t = _RANGE.sub(" ", t)
    if title and t.strip().startswith(title):
        t = t.strip()[len(title):]
    parts = re.split(r"(?<=[.!?])\s+|(?<=니다)\s+|\s+(?=[*※•▶■□◆●]\s*)|\s+(?=EVENT\s*\d)|\s+(?=대상\s)|\s+(?=\d\.\s)", t)
    out, seen = [], set()
    for p in parts:
        p = p.strip(" *※•▶■□◆●-")
        p = re.sub(r"\s{2,}", " ", p)
        if len(p) < 6 or not _BEN_KW.search(p) or _BEN_SKIP.search(p) or "보러가기" in p:
            continue
        if not re.search(r"\d", p) and "무료" not in p and "면제" not in p:
            continue
        if len(p) > 110:
            m = _BEN_KW.search(p)
            s0 = max(0, m.start() - 40)
            p = p[s0:s0 + 110].strip()
        k = p[:30]
        if k in seen:
            continue
        seen.add(k)
        out.append(p)
        if sum(len(x) + 3 for x in out) >= 160 or len(out) >= 4:
            break
    s = " / ".join(out)
    if len(s) > 160:
        s = s[:159].rstrip() + "…"
    return s


def _rec(co, title, start, end, url, body="", extra_cat=""):
    title = re.sub(r"\s+", " ", title).strip()
    t = (body or "").strip()
    if len(t) < 20:  # 이미지 전용 본문(날짜 잔여물 등)은 텍스트 없음으로 처리
        t = ""
    return {
        "co": co,
        "title": title,
        "start": start or "",
        "end": end or "",
        "url": url,
        "cat": _cat(title + " " + extra_cat, t),
        "tgt": _tgt(title, t),
        "ben": _ben(t, title),
        "amt": _amt(t),
        "how": _how(t),
        "apply": _apply(t),
    }


def _live(end, today, ongoing=False):
    if end:
        return end >= today
    return ongoing


def _err(co, e):
    print("[ev_c] %s 실패: %s" % (co, str(e)[:160].replace("\n", " ")), file=sys.stderr)


# ---------------------------------------------------------------- 현대차증권
def hmsec():
    # 2026 사이트 개편(Next.js): 목록은 POST /api/v2/event/exposure-list (JSON). 본문은 대부분 이미지라 제목·기간만.
    co = "현대차증권"
    base = "https://www.hmsec.com"
    lst = base + "/main/usage-guide/announcements-events/events/events-ing/event-ing-list"
    today = _today()
    body = json.dumps({"rqstNcs": 0, "cnscIqryCndtVal": "", "PMTN_NM": "", "IQRY_CLF_V1": "1"}).encode()
    raw = _get(base + "/api/v2/event/exposure-list", data=body,
               headers={"Content-Type": "application/json", "Referer": lst})
    # 홈페이지 전체 점검 때는 어느 주소든 안내 페이지(HTML)를 준다(2026-12-20 긴급 점검) → 실패가 아니라 점검으로 남긴다
    if raw.lstrip().startswith("<") and re.search(r"서비스\s*일시\s*중단|긴급\s*점검", raw):
        raise RuntimeError("점검 중(홈페이지 일시 중단 안내)")
    j = json.loads(raw)
    rows = ((j.get("data") or {}).get("result") or {}).get("RSPN1_OGRD")
    if rows is None:
        raise ValueError("exposure-list 응답 형식 변경")
    ymd = lambda s: "%s-%s-%s" % (s[:4], s[4:6], s[6:8]) if s and len(s) >= 8 else ""
    out = []
    for e in rows:
        a, b = ymd(e.get("ACTN_STRT_DT", "")), ymd(e.get("ACTN_TRMN_DT", ""))
        if not _live(b, today, True):
            continue
        link = base + "/main/usage-guide/announcements-events/events/events-ing/event-ing-detail?no=" + str(e.get("PMTN_NO"))
        title = e.get("PMTN_NM") or e.get("PMTN_CN") or ""
        cn = e.get("PMTN_CN") or ""
        out.append(_rec(co, title, a, b, link, cn if cn and cn != title else ""))
    return out


# ---------------------------------------------------------------- 다올투자증권
def daol():
    """공식 이벤트 사이트 daol-event.com (다올투자증권 운영)의 현재 이벤트 랜딩 페이지들.

    daolsecurities.com/customer/center/event.jspx 의 목록 XHR(?cmd=list)은
    비브라우저 요청에 응답 없이 연결을 끊어 사용하지 않는다.
    """
    co = "다올투자증권"
    base = "https://www.daol-event.com"
    today = _today()
    root = _get(base + "/")
    # 메인 내비게이션의 이벤트 페이지 링크 (/Q127_loan 등)
    links = []
    for href, label in re.findall(r'href="(/Q\d+[A-Za-z_]*)"[^>]*>\s*([^<]*?)\s*<', root):
        if href not in [h for h, _ in links]:
            links.append((href, label.strip()))
    pages = []
    for href, label in links[:MAX_DETAIL]:
        try:
            s = _get(base + href)
        except Exception:
            continue
        pages.append((href, label, s))
    out = []
    seen = set()
    for href, label, s in pages:
        h = s.find("</header>")
        t = _text(s[h + 9:] if h >= 0 else s)  # 상단 내비게이션 제외
        body = re.sub(r"^(?:DAOL\s*)?다올투자증권\s*", "", t)
        foot = body.find("서울특별시 영등포구")
        main = body[:foot] if foot > 0 else body
        a, b = _range(re.sub(r"20\d\d\.00\.00", "", main))
        if not b or b < today:
            continue
        title = ""
        for m in re.finditer(r"([가-힣A-Za-z/·]+(?:\s[가-힣A-Za-z/·]+){0,3}\s?이벤트(?:\s?시즌\s?\d+)?)", main):
            if main[m.end():m.end() + 6].strip().startswith("보러가기"):
                continue
            w = m.group(1).split()
            cut = max([i + 1 for i, x in enumerate(w) if x.endswith("시") and "이벤트" not in w[:i + 1]] or [0])
            title = " ".join(w[cut:])
            break
        if not title or len(title) < 5:
            title = (label or href.strip("/")) + " 이벤트"
        title = re.sub(r"^(?:다올투자증권\s*)", "", title)
        key = (title, a, b)
        if key in seen:
            continue
        seen.add(key)
        out.append(_rec(co, title, a, b, base + href, main, label))
    return out


# ---------------------------------------------------------------- 한화투자증권
def hanwha():
    co = "한화투자증권"
    base = "https://www.hanwhawm.com"
    today = _today()
    out = []
    rows = []
    for page in (1, 2):
        s = _get(base + "/main/bbs/index.cmd?vc_bid=event&mode=&gtab=1&pageVal=%d" % page)
        r = re.findall(
            r"view\('event','(\d+)',\s*'[^']*',\s*'[^']*',\s*'\d+'\);\"><strong>([^<]+)</strong>.*?"
            r"<span class=\"time\">\s*기간\s*</span>\s*([^<]+?)\s*</div>",
            s, re.S)
        for x in r:
            if x[0] not in [y[0] for y in rows]:
                rows.append(x)
        if len(r) < 15:
            break
    n = 0
    for nid, title, period in rows:
        a, b = _range(period)
        if not _live(b, today, True):
            continue
        link = base + "/main/bbs/indexView.cmd?vc_bid=event&mode=&nn_id=%s&gtab=1" % nid
        body = ""
        if n < MAX_DETAIL - 1:
            try:
                n += 1
                d = _get(link)
                m = re.search(r'id="event_frame"[^>]*src="([^"]+)"', d) or re.search(
                    r'<iframe[^>]*src="(/event/[^"]+)"', d)
                if m:
                    n += 1
                    f = _get(urllib.parse.urljoin(link, _html.unescape(m.group(1))))
                    fb = re.search(r"<body[^>]*>(.*)</body>", f, re.S)
                    body = _text(fb.group(1) if fb else f)
                else:
                    m = re.search(r'id="bbsNoticeCont"[^>]*>(.*?)<div class="bbs_view_util', d, re.S)
                    body = _text(m.group(1)) if m else ""
            except Exception:
                body = ""
        out.append(_rec(co, _html.unescape(title), a, b, link, body))
    return out


# ---------------------------------------------------------------- iM증권
def imfn():
    co = "iM증권"
    base = "https://www.imfnsec.com"
    today = _today()
    s = _get(base + "/_tprss/center/event/ct0602.jsp?tr_cd=db/board/TWBBACL/board_list&bid=C_E001",
             enc="cp949")
    rows = re.findall(
        r"view\('(\d+)','C_E001','(\d+)',''\)\">\s*<b>([^<]+)</b>.*?\[기간\]</span>\s*([^<]+)</p>.*?"
        r"<li><span class=\"\w+\">([^<]+)</span></li>",
        s, re.S)
    out = []
    n = 0
    for aid, depth, title, period, status in rows:
        a, b = _range(period)
        if "마감" in status or "종료" in status:
            continue
        if not _live(b, today, "진행" in status):
            continue
        link = (base + "/_tprss/center/event/ct060201.jsp?bid=C_E001&tr_cd=db/board/TWBBACL/board_view"
                "&aid=%s&att=&depth=%s&pen=&iKey=&iKey_view=&cur_page=1&sdate=&edate=&keyOption=&pattern=0"
                % (aid, depth))
        body = ""
        if n < MAX_DETAIL:
            n += 1
            try:
                d = _text(_get(link, enc="cp949"))
                i = d.find("이벤트 기간")
                j = d.find("다음글", i)
                body = d[i:j] if i >= 0 and j > i else ""
                body = _RANGE.sub(" ", body.replace("이벤트 기간", " ", 1), count=1).strip()
            except Exception:
                body = ""
        out.append(_rec(co, _html.unescape(title), a, b, link, body))
    return out


# ---------------------------------------------------------------- 우리투자증권
def woori():
    co = "우리투자증권"
    base = "https://fundsupermarket.wooriib.com"
    today = _today()
    out = []
    for page in (1, 2, 3):
        raw = _get(base + "/fmg/FMG4030001/liveList.do",
                   data={"sort": 1, "pageNum": page, "search": 0, "searchText": ""},
                   headers={"X-Requested-With": "XMLHttpRequest",
                            "Referer": base + "/fmg/FMG4030001/main.do"})
        # 2026-12-29부터 홈페이지가 영업일 07~19시에만 열리고, 그 밖엔 안내 그림(system-url.png)만 준다 → 실패가 아니라 영업시간 외로 남긴다
        if re.search(r"/img/com/system-(?:url|maintenance)\.png", raw):
            raise RuntimeError("영업시간 외(홈페이지가 영업일 07~19시에만 열림)")
        j = json.loads(raw)
        rl = (j.get("json") or {}).get("resultList") or {}
        for it in rl.get("data") or []:
            a = _date(it.get("event_start_date", ""))
            b = _date(it.get("event_end_date", ""))
            if not _live(b, today, True):
                continue
            body = "" if it.get("hide_content_yn") == "Y" else _text(it.get("event_contents") or "")
            link = base + "/fmg/FMG4030002/main.do?articleNo=%s" % it.get("articleno")
            out.append(_rec(co, _html.unescape(it.get("event_name") or ""), a, b, link, body))
        if page >= int(rl.get("totalPage") or 1):
            break
    return out


# ---------------------------------------------------------------- 교보증권
def kyobo():
    co = "교보증권"
    base = "https://www.iprovest.com"
    today = _today()
    # knd1: 26=이벤트안내, 25=선물옵션 이벤트, 71=해외주식 이벤트 (각 '진행중이벤트' 탭)
    boards = [("26", "1787", ""), ("25", "1724", "파생"), ("71", "1880", "해외주식")]
    out, n = [], 0
    for knd, scr, hint in boards:
        s = _get(base + "/weblogic/CMBoardServlet?mode=ongoing&knd1=%s&scr_id=%s" % (knd, scr), enc="cp949")
        rows = re.findall(
            r'<a href="(/weblogic/CMBoardServlet\?[^"]*mode=fdetail[^"]*)">\s*<img[^>]*alt="([^"]*)"[^>]*>.*?'
            r"종료일</p>\s*<p[^>]*>([^<]*)</p>",
            s, re.S)
        for href, alt, endtxt in rows:
            link = base + _html.unescape(href)
            if any(r["url"] == link for r in out):
                continue
            title = re.sub(r"\s*안내\s*$", "", _html.unescape(alt)).strip()
            b = _date(endtxt)
            if not _live(b, today, True):
                continue
            a, body = "", ""
            if n < MAX_DETAIL:
                n += 1
                try:
                    d = _text(_get(link, enc="cp949"))
                    a2, b2 = _range(d[d.find("이벤트기간"):] if "이벤트기간" in d else d)
                    a = a2
                    b = b2 or b
                    i = d.find("첨부파일")
                    j = d.find("인쇄", i)
                    body = d[i + 4:j] if i >= 0 and j > i else ""
                    body = re.sub(r"이벤트안내\s*$", "", body).strip()
                    if len(body) < 30:  # 이미지 alt 수준만 있으면 혜택 텍스트 아님
                        body = ""
                except Exception:
                    pass
            title = re.sub(r"\s{2,}", " ", title)
            out.append(_rec(co, title, a, b, link, body, hint))
    return out


# ---------------------------------------------------------------- main
BROKERS = [
    ("현대차증권", hmsec),
    ("다올투자증권", daol),
    ("한화투자증권", hanwha),
    ("iM증권", imfn),
    ("우리투자증권", woori),
    ("교보증권", kyobo),
    # 토스증권·카카오페이증권: 공개 웹 이벤트 게시판 없음(앱 전용) → 수집 안 함
]


def collect():
    out = []
    for co, fn in BROKERS:
        try:
            out.extend(fn())
        except Exception as e:
            _err(co, e)
    return out


if __name__ == "__main__":
    print(json.dumps(collect(), ensure_ascii=False, indent=1))
