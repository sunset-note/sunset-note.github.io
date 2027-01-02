# -*- coding: utf-8 -*-
"""증권사 공식 이벤트 게시판 수집기 (B그룹).

대상: 하나증권, 대신증권, DB증권, 메리츠증권, 유안타증권, 유진투자증권, LS증권
- 표준 라이브러리만 사용 (Python 3.9)
- 각 증권사의 공식 이벤트 목록 페이지 / 그 페이지가 직접 호출하는 XHR만 사용
- 봇 차단·JS 챌린지·로그인이 필요한 곳은 우회하지 않고 건너뜀
"""
import datetime
import gzip
import html
import json
import re
import sys
import time
import urllib.parse
import urllib.request

UA = "Mozilla/5.0"
TIMEOUT = 25
MAX_DETAIL = 15  # 증권사당 상세 요청 상한

# --------------------------------------------------------------------------- HTTP


def _fetch(url, data=None, headers=None, retries=1):
    """bytes 반환. 실패 시 1회 재시도 후 예외."""
    h = {"User-Agent": UA, "Accept": "*/*"}
    if headers:
        h.update(headers)
    body = None
    if data is not None:
        body = data if isinstance(data, bytes) else urllib.parse.urlencode(data).encode()
        h.setdefault("Content-Type", "application/x-www-form-urlencoded; charset=UTF-8")
    last = None
    for i in range(retries + 1):
        try:
            req = urllib.request.Request(url, data=body, headers=h)
            with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
                raw = r.read()
            if raw[:2] == b"\x1f\x8b":  # 일부 서버(DB)는 요청과 무관하게 gzip 응답
                raw = gzip.decompress(raw)
            return raw
        except Exception as e:  # noqa
            last = e
            if i < retries:
                time.sleep(2)
    raise last


def _decode(raw):
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError:
        return raw.decode("cp949", "replace")


def _get(url, **kw):
    return _decode(_fetch(url, **kw))


# --------------------------------------------------------------------------- 텍스트 유틸


def _text(fragment):
    s = re.sub(r"(?is)<(script|style)\b.*?</\1>", " ", fragment or "")
    s = re.sub(r"(?s)<!--.*?-->", " ", s)
    s = re.sub(r"(?i)<br\s*/?>|</p>|</li>|</dd>|</dt>|</tr>|</h\d>", "\n", s)
    s = re.sub(r"<[^>]+>", " ", s)
    s = html.unescape(s).replace("\xa0", " ")
    s = re.sub(r"[ \t\r\f\v]+", " ", s)
    s = re.sub(r"\s*\n\s*", "\n", s)
    return s.strip()


def _one(s):
    return re.sub(r"\s+", " ", s or "").strip()


def _between(t, start, end, start_from=0):
    i = t.find(start, start_from)
    if i < 0:
        return ""
    j = t.find(end, i + len(start))
    return t[i + len(start): j if j > 0 else None]


def _today():
    return (datetime.datetime.utcnow() + datetime.timedelta(hours=9)).date()


def _date(s):
    """'2026.11.02' / '2026-11-02' / '20261102' / '26.11.02' -> '2026-11-02'"""
    if not s:
        return ""
    m = re.search(r"(\d{2,4})[./-]\s*(\d{1,2})[./-]\s*(\d{1,2})", s)
    if not m:
        m = re.search(r"(\d{4})(\d{2})(\d{2})", s)
    if not m:
        return ""
    y, mo, d = int(m.group(1)), int(m.group(2)), int(m.group(3))
    if y < 100:
        y += 2000
    try:
        return datetime.date(y, mo, d).isoformat()
    except ValueError:
        return ""


def _range(s):
    parts = re.split(r"~", s or "", 1)
    if len(parts) == 2:
        return _date(parts[0]), _date(parts[1])
    return _date(s), ""


def _alive(end, ongoing=False):
    if end:
        return end >= _today().isoformat()
    return bool(ongoing)


# --------------------------------------------------------------------------- 분류 / 요약

_BOILER = re.compile(
    r"예금자보호|원금.{0,6}손실|손실.{0,10}귀속|제세공과|재산상\s*이익|준법감시|심사필|불공정|허수성|가장.?통정|"
    r"설명을 받을 권리|설명서.{0,20}읽어|개인\(?신용\)?정보|마케팅.{0,6}동의|변경\s*또는\s*중단|조기\s*종료|"
    r"당사\s*사정|유관기관|임직원|법인.{0,6}제외|기타소득|문의|고객센터|1588|1599|1544|전자공시|보수|환매|"
    r"투자자는|과세|유의사항|카카오톡|공유하기|로그인|약관|Apple|NXT|대체거래소|넥스트레이드|수수료는\s*0\.0|"
    r"수신거부|수신동의|앱\s*알림|푸시"
)
_BENEFIT = re.compile(
    r"지급|증정|혜택|쿠폰|상품권|캐시백|캐시|리워드|현금|지원금|상금|현상금|입금|포인트|Npay|N페이|페이|"
    r"우대|할인|무료|면제|0원|%|추첨|선착순|경품|기프티|커피|치킨|받|드려|드립"
)


def _ben(*chunks):
    """공식 문구에서 혜택 관련 구절만 골라 160자 이내로 압축."""
    out, seen = [], set()
    for chunk in chunks:
        if not chunk:
            continue
        for piece in re.split(r"\n|(?<=[.!?])\s+|(?<=다\.)|[◆◇■□●○▶►※]", chunk):
            p = _one(piece).strip(" -·*•:")
            if len(p) < 4 or len(p) > 120:
                continue
            if _BOILER.search(p) or not _BENEFIT.search(p):
                continue
            if len(p) <= 22 and _UI.search(p):  # 버튼/링크 문구
                continue
            key = re.sub(r"\W", "", p)
            if key in seen or any(key in k for k in seen):
                continue
            seen.add(key)
            out.append(p)
    s = " / ".join(out)
    if len(s) > 160:
        s = s[:159].rstrip(" /") + "…"
    return s


_UI = re.compile(r"(하기|받기|가기|보기|완료|내역|확인|조회|러가기)\s*\)?\s*$|^나의")

_AMT = re.compile(r"(\d[\d,]*(?:\.\d+)?)\s*(억|천만|백만|십만|만|천)?\s*원")
_UNIT = {None: 1, "천": 1000, "만": 10000, "십만": 100000, "백만": 1000000, "천만": 10000000, "억": 100000000}
_AMT_BAD_AFTER = re.compile(r"^\s*(이상|이하|미만|초과|까지|한도|당|단위|거래|매수|매도|순입|입고|이관|예치|가입|투자|대출|결제시|결제 시|씩\s*적립)")
_AMT_GOOD = re.compile(r"쿠폰|상품권|캐시|지원금|상금|현상금|리워드|현금|증정|지급|입금|혜택|페이|Npay|N페이|포인트|기프티|받|드려|드립|최대|추첨|선착순")


def _won_norm(t):
    """'1천5백만원'·'1억 5천만원'·'1만 5천원'처럼 단위가 겹친 금액을 숫자 하나로 바꾼다(1500만원·15000만원·15000원).
    '1억 40만원'(1억 넣으면 40만원)처럼 두 금액을 나란히 쓴 표는 합치지 않는다. 수집 파일은 하나씩 따로 받아 쓰므로 ev_a·ev_b·ev_c·ev_coin·ev_sum에 같은 함수를 둔다"""
    f = lambda v: float((v or "0").replace(",", ""))
    t = re.sub(r"(\d[\d,]*(?:\.\d+)?)\s*억\s*(?:(\d)\s*천\s*(?:(\d)\s*백)?\s*(?:(\d)\s*십)?|(\d{1,2},?\d{3}|\d{3}))\s*만(?=\s*원)",
               lambda m: "%d만" % round(f(m[1]) * 10000 + f(m[2]) * 1000 + f(m[3]) * 100 + f(m[4]) * 10 + f(m[5])), t or "")
    t = re.sub(r"(?<![\d.,])(?:(\d)\s*천\s*(\d)\s*백\s*(?:(\d)\s*십\s*)?|(\d)\s*백\s*(\d)\s*십\s*)만(?=\s*원)",
               lambda m: "%d만" % (f(m[1]) * 1000 + (f(m[2]) + f(m[4])) * 100 + (f(m[3]) + f(m[5])) * 10), t)
    return re.sub(r"(?<![\d.,])(\d[\d,]*)\s*만\s*(\d)\s*천(?:\s*(\d)\s*백)?(?=\s*원)", lambda m: "%d" % (f(m[1]) * 10000 + f(m[2]) * 1000 + f(m[3]) * 100), t)


def _amt(*chunks):
    best = 0
    for chunk in chunks:
        if not chunk:
            continue
        chunk = _won_norm(chunk)
        for m in _AMT.finditer(chunk):
            try:
                v = float(m.group(1).replace(",", "")) * _UNIT[m.group(2)]
            except ValueError:
                continue
            after = chunk[m.end(): m.end() + 10]
            before = chunk[max(0, m.start() - 20): m.start()]
            if _AMT_BAD_AFTER.search(after):
                continue
            if re.search(r"연\s*\d+(\.\d+)?\s*%", before) or re.search(r"(이상|한도|가입|매수|입금액|거래금액)\s*$", before):
                continue
            ctx = chunk[max(0, m.start() - 25): m.end() + 15]
            if not _AMT_GOOD.search(ctx):
                continue
            if 1000 <= v <= 50000000 and v > best:
                best = v
    return int(best)


def _cat(title, text=""):
    t = title or ""
    a = t + " " + (text or "")
    if re.search(r"세미나|설명회|아카데미|강연|웨비나|교육|라이브|LIVE", t):
        return "기타"
    if re.search(r"계좌\s*개설|신규\s*계좌|비대면", t):
        return "계좌개설"
    if re.search(r"카드", t) and not re.search(r"주식|증권|ETF", t):
        return "기타"
    for src in (t, a):
        if re.search(r"선물|옵션|파생|CFD|FX마진|해외선물", src):
            return "파생"
        if re.search(r"연금|IRP|ISA|퇴직|절세", src):
            return "연금·ISA"
        if re.search(r"이전|입고|이관|옮기|대체입고|자산\s*이동", src):
            return "이전·입고"
        if re.search(r"해외\s*주식|미국\s*주식|해외|미국|환전|달러|외화", src):
            return "해외주식"
        if re.search(r"발행어음|RP|채권|ELS|DLS|ELB|펀드|CMA|랩|Wrap|신탁|대출|신용융자|융자|ETN|IMA|예수금", src):
            return "금융상품"
        if re.search(r"국내\s*주식|주식|ETF|수수료|매매|거래", src):
            return "국내주식"
        if re.search(r"신규|신입|웰컴|첫\s*거래|휴면", src):
            return "계좌개설"
    if re.search(r"펀드|채권|RP|ELS|발행어음|랩|신탁", text or ""):
        return "금융상품"
    return "기타"


def _tgt(text):
    t = text or ""
    if re.search(r"신규|신입|첫\s*거래", t):
        return "신규"
    if re.search(r"휴면|장기\s*미거래|다시\s*돌아오|웰컴\s*백|웰컴홈", t):
        return "휴면"
    if re.search(r"기존\s*고객|기존고객|보유\s*고객", t):
        return "기존"
    return ""


def _how(text):
    t = text or ""
    if "선착순" in t:
        return "선착순"
    if re.search(r"추첨|당첨자|경품\s*응모", t):
        return "추첨"
    if re.search(r"전원|100\s*%\s*(지급|증정)|모든\s*(고객|참여자)", t):
        return "전원"
    return ""


def _apply(text):
    t = text or ""
    if re.search(r"신청\s*없이|별도\s*신청\s*(불필요|없이)|신청\s*불필요|자동\s*(적용|참여|지급)", t):
        return False
    if re.search(r"신청\s*필수|응모|이벤트\s*신청|신청하기|참여하기|쿠폰\s*받기|쿠폰받기|신청\s*후|신청한\s*고객|신청\s*고객|사전\s*신청", t):
        return True
    return None


def _rec(co, title, start, end, url, list_text="", detail_text="", aux=""):
    title = _one(title)
    allt = " ".join(x for x in (title, list_text, detail_text) if x)
    ben = _ben(list_text, detail_text)
    return {
        "co": co,
        "title": title,
        "start": start or "",
        "end": end or "",
        "url": url,
        "cat": _cat(title, " ".join([list_text or "", ben])),
        "tgt": _tgt(allt),
        "ben": ben,
        "amt": _amt(title, list_text, ben),
        "how": _how(allt),
        "apply": _apply(allt + " " + (aux or "")),
    }


def _err(co, e):
    print("[ev_b] %s: %s" % (co, str(e)[:200].replace("\n", " ")), file=sys.stderr)


# --------------------------------------------------------------------------- 하나증권


def hana():
    co, base = "하나증권", "https://www.hanaw.com"
    items, seen = [], set()
    for page in range(1, 4):
        t = _get(base + "/corebbs5/eventNIng/list/list.cmd?curPage=%d" % page)
        new = 0
        for m in re.finditer(
            r'bbsSeq=(\d+)[^"]*"[^>]*>.*?class="title">(.*?)</span>.*?class="date">(.*?)</span>', t, re.S
        ):
            seq = m.group(1)
            if seq in seen:
                continue
            seen.add(seq)
            new += 1
            s, e = _range(_text(m.group(3)))
            items.append((seq, _text(m.group(2)), s, e))
        if not new or 'curPage=%d"' % (page + 1) not in t and "goPage(%d" % (page + 1) not in t:
            break
    out, n = [], 0
    for seq, title, s, e in items:
        if not _alive(e, True):
            continue
        url = base + "/corebbs5/eventNIng/view/view.cmd?bbsSeq=" + seq
        detail, aux = "", ""
        if n < MAX_DETAIL:
            n += 1
            try:
                d = _get(url)
                body = _between(d, 'id="contn"', ">목록<") or _between(d, "viewcon", ">목록<")
                aux = _text(body)
                detail = re.sub(r"(카카오톡|링크)\s*공유하기", "", aux)
            except Exception as ex:  # noqa
                _err(co, "detail %s %s" % (seq, ex))
        out.append(_rec(co, title, s, e, url, "", detail, aux))
    return out


# --------------------------------------------------------------------------- 대신증권


def daishin():
    co, base = "대신증권", "https://www.daishin.com"
    t = _get(base + "/content/w/customer/event/eventList.ds?p=12931&v=12831")
    out, n = [], 0
    for m in re.finditer(
        r'class="eventBox.*?<p class="tit"><a[^>]*cid=(\d+)[^>]*>(.*?)</a>.*?<p class="sub">(.*?)</p>.*?<p class="term">(.*?)<span',
        t,
        re.S,
    ):
        cid, title, sub, term = m.group(1), _text(m.group(2)), _text(m.group(3)), _text(m.group(4))
        s, e = _range(term)
        if not _alive(e, True):
            continue
        url = base + "/content/w/customer/event/eventDetail.ds?m=1109&p=12933&v=12835&cid=" + cid
        detail, aux = "", ""
        if n < MAX_DETAIL:
            n += 1
            try:
                d = json.loads(
                    _get(base + "/content/w/customer/event/eventDetail.ds?m=1109&p=12933&v=12835&proc=query&cid=" + cid,
                         data=b"", headers={"X-Requested-With": "XMLHttpRequest"})
                )
                if d.get("isEarlyEnd") == "Y" or d.get("status") == "END":
                    continue
                detail = _text(d.get("contents") or "")
                aux = " ".join(str(x.get("desc", "")) for x in (d.get("usemap") or []) + (d.get("usemap2") or []))
                if d.get("end_date"):
                    e = _date(d["end_date"]) or e
                if d.get("start_date"):
                    s = _date(d["start_date"]) or s
            except Exception as ex:  # noqa
                _err(co, "detail %s %s" % (cid, ex))
        out.append(_rec(co, title, s, e, url, sub, detail, aux))
    return out


# --------------------------------------------------------------------------- DB증권


def db():
    co, base = "DB증권", "https://www.dbsec.co.kr"
    data = json.loads(_get(base + "/appData/not_evt_lst.json")).get("data") or []
    out, n = [], 0
    for x in data:
        if str(x.get("stat")) not in ("0", "1"):  # 0 예정, 1 진행 (공식 '진행중' 탭과 동일 기준)
            continue
        s, e = _date(x.get("start")), _date(x.get("end"))
        if not _alive(e, True):
            continue
        eid = x.get("id", "")
        url = base + "/custcenter/notices/cu_NoticesEvent_viw.do?seq=" + eid
        detail = ""
        if n < MAX_DETAIL:
            n += 1
            try:
                d = json.loads(_get(base + "/appData/descNot/%s.json" % eid)).get("data") or {}
                body = d.get("body") or ""
                body = re.sub(r"(?is)<title>.*?</title>", " ", body)
                detail = _text(body)
                if d.get("btnYn") == "Y" and d.get("btnNm"):
                    detail += "\n" + d["btnNm"]
            except Exception as ex:  # noqa
                _err(co, "detail %s %s" % (eid, ex))
        out.append(_rec(co, x.get("title", ""), s, e, url, "", detail))
    return out


# --------------------------------------------------------------------------- 메리츠증권


def meritz():
    """공식 목록 XHR(/cust/ntcevnt/NtcPrgsEvntList.go)이 JS 봇 챌린지를 돌려주면 우회하지 않고 건너뜀."""
    co, base = "메리츠증권", "https://home.imeritz.com"
    try:
        raw = _fetch(
            base + "/cust/ntcevnt/NtcPrgsEvntList.go",
            data={"type": "1", "pageIngNum": "1", "pageEndNum": "1", "ingPageNum": "1", "endPageNum": "1"},
            headers={"X-Requested-With": "XMLHttpRequest"},
            retries=0,
        )
    except Exception as ex:  # HTTP 400 + 챌린지 페이지 포함
        raise RuntimeError("목록 XHR 차단/오류(%s) - 봇 챌린지로 판단, 건너뜀" % ex)
    t = _decode(raw)
    try:
        d = json.loads(t)
    except ValueError:
        raise RuntimeError("목록 XHR이 JSON 대신 JS 봇 챌린지 반환 - 우회하지 않고 건너뜀")
    out = []
    for x in d.get("evntList") or []:
        s, e = _date(x.get("evntStartDate")), _date(x.get("evntEndDate"))
        if not _alive(e, True):
            continue
        fn = x.get("fileName", "")
        url = base + "/mobile/content/support/event_view.html?file=" + urllib.parse.quote(fn)
        out.append(_rec(co, x.get("evntTitle", ""), s, e, url, _text(x.get("evntDesc", "")), ""))
    return out


# --------------------------------------------------------------------------- 유안타증권


def yuanta():
    co, base = "유안타증권", "https://www.myasset.com"
    t = _get(base + "/myasset/hello/event/CU_0203000_T1.cmd")
    panel = _between(t, "eventListWrap", "</ul>") or t
    out, n = [], 0
    for li in re.findall(r"<li>(.*?)</li>", panel, re.S):
        mt = re.search(r'<p class="tit">\s*<a[^>]*evt_url="([^"]+)"[^>]*>(.*?)</a>', li, re.S)
        if not mt:
            continue
        href, title = mt.group(1), _text(mt.group(2))
        sub = _text(_between(li, '<p class="txt">', "</p>"))
        s, e = _range(_text(_between(li, "<em>", "</em>")))
        if not _alive(e, True):
            continue
        url = urllib.parse.urljoin(base + "/", html.unescape(href))
        detail = ""
        if n < MAX_DETAIL and urllib.parse.urlparse(url).netloc.endswith("myasset.com"):
            n += 1
            try:
                d = _text(_get(url))
                i = d.find("프린트")
                j = d.find("금융상품몰\n추천펀드")
                if j < 0:
                    j = d.find("금융상품몰 추천펀드")
                detail = d[i + 3 if i >= 0 else 0: j if j > 0 else None]
            except Exception as ex:  # noqa
                _err(co, "detail %s %s" % (href, ex))
        out.append(_rec(co, title, s, e, url, sub, detail))
    return out


# --------------------------------------------------------------------------- 유진투자증권


def eugene():
    co, base = "유진투자증권", "https://m.eugenefn.com"
    t = _get(base + "/ev10r.do")
    chunks = [t]
    m = re.search(r"finalPageNo\s*=\s*(\d+)", t)
    last = min(int(m.group(1)), 5) if m else 1
    for p in range(2, last + 1):
        try:
            chunks.append(_get(base + "/ev10rAdd.do", data={"pageNo": str(p), "add": "Y"}))
        except Exception as ex:  # noqa
            _err(co, "page %d %s" % (p, ex))
    out, n, seen = [], 0, set()
    for c in chunks:
        for m in re.finditer(r"detail\('(\d+)',\s*'(\d+)',\s*'(\d+)'.*?</li>", c, re.S):
            mid, top, bid = m.groups()
            if mid in seen:
                continue
            seen.add(mid)
            blk = m.group(0)
            title = _one(_text(_between(blk, '<strong class="title">', "</strong>")).replace("\n", " "))
            if not title:
                title = _one(_text(_between(blk, "<figcaption>", "</figcaption>")))
            dates = re.findall(r'class="eventDate">(.*?)</span>', blk, re.S)
            s = e = ""
            notes = []
            for dtx in dates:
                dtx = _text(dtx)
                if "~" in dtx and re.search(r"\d", dtx):
                    s, e = _range(dtx)
                else:
                    notes.append(dtx)
            if not _alive(e, "D-" in blk):
                continue
            url = "%s/ev11r.do?msgId=%s&topFlag=%s&boardId=%s" % (base, mid, top, bid)
            detail = ""
            if n < MAX_DETAIL:
                n += 1
                try:
                    d = _get(url)
                    detail = _text(_between(d, 'class="cont"', "목록보기"))
                except Exception as ex:  # noqa
                    _err(co, "detail %s %s" % (mid, ex))
            out.append(_rec(co, title, s, e, url, " ".join(notes), detail))
    return out


# --------------------------------------------------------------------------- LS증권


def ls():
    co, base = "LS증권", "https://www.ls-sec.co.kr"
    lst = base + "/customer/event/CustomerEvent.jsp?left_menu_no=1147&front_menu_no=391&parent_menu_no=1147"
    rows, seen = [], set()
    for page in range(1, 4):
        t = _get(lst + ("&currPage=%d" % page if page > 1 else ""))
        new = 0
        for m in re.finditer(r'event_seq=(\d+)"><b class="fs15">(.*?)</b>.*?기간\s*:\s*(.*?)</p>', t, re.S):
            seq = m.group(1)
            if seq in seen:
                continue
            seen.add(seq)
            new += 1
            rows.append((seq, _text(m.group(2)), m.group(3)))
        tot = re.search(r"Total\s*<strong>(\d+)</strong>", t)
        if not new or not tot or len(rows) >= int(tot.group(1)):
            break
    out, n = [], 0
    for seq, title, term in rows:
        s, e = _range(_text(term))
        if not _alive(e, True):
            continue
        # 목록의 /event/join.jsp 링크는 세션 없이 500 → 공식 상세(CustomerEventView) 링크 사용
        url = base + "/customer/event/CustomerEventView.jsp?front_menu_no=391&left_menu_no=1147&event_seq=" + seq
        detail, aux = "", ""
        if n < MAX_DETAIL:
            n += 1
            try:
                d = _get(url)
                body = _between(d, "<!-- 글내용 -->", "<!-- 글내용 //-->")
                detail = _text(body)
                aux = " ".join(re.findall(r'<area[^>]*alt="([^"]*)"', body))
            except Exception as ex:  # noqa
                _err(co, "detail %s %s" % (seq, ex))
        out.append(_rec(co, title, s, e, url, "", detail, aux))
    return out


# --------------------------------------------------------------------------- 진입점

BROKERS = [
    ("대신증권", daishin),
    ("DB증권", db),
    ("메리츠증권", meritz),
    ("유안타증권", yuanta),
    ("유진투자증권", eugene),
]


def collect() -> list:
    res = []
    for name, fn in BROKERS:
        try:
            res.extend(fn())
        except Exception as e:  # noqa
            _err(name, e)
    return res


if __name__ == "__main__":
    print(json.dumps(collect(), ensure_ascii=False, indent=1))
