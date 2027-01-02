# -*- coding: utf-8 -*-
"""증권사 공식 이벤트 게시판 수집기 (A그룹)

대상: 한국투자증권, KB증권, 미래에셋증권, 삼성증권, 신한투자증권, NH투자증권, 키움증권
- 각 증권사 공식 공개 게시판(또는 그 페이지가 스스로 호출하는 목록 XHR)만 읽는다.
- 로그인/계정 전용 페이지, 봇 차단·JS 챌린지 우회는 하지 않는다 (차단되면 skip).
- 표준 라이브러리만 사용 (Python 3.9).

collect() -> list[dict]
  {"co","title","start","end","url","cat","tgt","ben","amt","how","apply"}
"""
import datetime as _dt
import html as _html
import json
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request


import http.client as _hc, urllib.request as _ur


class _KeepConn(_hc.HTTPSConnection):
    def request(self, method, url, body=None, headers={}, **kw):
        super().request(method, url, body, {k: v for k, v in headers.items() if k.lower() != "connection"}, **kw)


class _Keep(_ur.HTTPSHandler):
    """미래에셋 서버는 'Connection: close'로 부르면 페이지를 중간중간 빼먹고 절반만 보낸다 → 그 헤더 없이 부른다(다른 곳은 그대로)"""
    def https_open(self, req):
        return self.do_open(_KeepConn, req) if (req.host or "").split(":")[0].endswith("miraeasset.com") else super().https_open(req)


_ur.install_opener(_ur.build_opener(_Keep))

UA = "Mozilla/5.0"
TIMEOUT = 25
MAX_DETAIL = 15  # 증권사별 상세 페이지 요청 상한


# ---------------------------------------------------------------- HTTP
def _decode(raw, ctype=""):
    m = re.search(r"charset=([\w-]+)", ctype or "", re.I)
    cs = m.group(1).lower() if m else ""
    if not cs:
        m = re.search(rb"<meta[^>]+charset=[\"']?([\w-]+)", raw[:4000], re.I)
        cs = m.group(1).decode("ascii", "ignore").lower() if m else ""
    if cs in ("euc-kr", "euckr", "ks_c_5601-1987", "x-windows-949", "ms949"):
        cs = "cp949"
    if not cs:
        try:
            return raw.decode("utf-8")
        except UnicodeDecodeError:
            cs = "cp949"
    try:
        return raw.decode(cs)
    except (UnicodeDecodeError, LookupError):
        try:
            return raw.decode("utf-8")
        except UnicodeDecodeError:
            return raw.decode("cp949", "replace")


def _get(url, data=None, headers=None, encoding=None):
    """GET/POST. 반환 (text, final_url). 1회 재시도."""
    h = {"User-Agent": UA, "Accept": "*/*"}
    if headers:
        h.update(headers)
    body = None
    if data is not None:
        body = urllib.parse.urlencode(data).encode() if isinstance(data, dict) else data
    last = None
    for attempt in range(2):
        try:
            req = urllib.request.Request(url, data=body, headers=h)
            with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
                raw = r.read()
                if encoding:
                    return raw.decode(encoding, "replace"), r.geturl()
                return _decode(raw, r.headers.get("Content-Type", "")), r.geturl()
        except urllib.error.HTTPError as e:
            last = e
            if e.code < 500:
                break
        except Exception as e:  # noqa
            last = e
        if attempt == 0:
            time.sleep(2)
    raise last


# ---------------------------------------------------------------- 텍스트 유틸
def _text(s):
    s = re.sub(r"(?is)<(script|style)[^>]*>.*?</\1>", " ", s or "")
    s = re.sub(r"(?s)<!--.*?-->", " ", s)
    s = re.sub(r"(?i)<br\s*/?>", " ", s)
    s = re.sub(r"<[^>]+>", " ", s)
    s = _html.unescape(s).replace("\xa0", " ")
    return re.sub(r"\s+", " ", s).strip()


def _alts(s, minlen=12):
    out = []
    for a in re.findall(r'alt="([^"]*)"', s or "", re.S):
        a = re.sub(r"\s+", " ", _html.unescape(a)).strip()
        if len(a) >= minlen and a not in out:
            out.append(a)
    return out


def _ymd(s):
    if not s:
        return ""
    d = re.sub(r"\D", "", s)
    if len(d) >= 8:
        return "%s-%s-%s" % (d[:4], d[4:6], d[6:8])
    return ""


def _range(s):
    """'2026.11.13 ~ 2026.12.18' / '2026/10/12 ~ 2026/12/18' / '2026.11.16(월)~12.04(금)'"""
    m = re.search(r"(20\d\d)[./-](\d{1,2})[./-](\d{1,2})\D{0,8}?[~∼\-]\s*(?:(20\d\d)[./-])?(\d{1,2})[./-](\d{1,2})", s or "")
    if not m:
        return "", ""
    y1, m1, d1, y2, m2, d2 = m.groups()
    y2 = y2 or (y1 if int(m2) >= int(m1) else str(int(y1) + 1))
    return ("%s-%02d-%02d" % (y1, int(m1), int(d1)), "%s-%02d-%02d" % (y2, int(m2), int(d2)))


def _today():
    return (_dt.datetime.utcnow() + _dt.timedelta(hours=9)).strftime("%Y-%m-%d")


def _cut(s, n=160):
    s = re.sub(r"\s+", " ", s or "").strip()
    s = re.sub(r"^[\]\)\}>,.:;·\-*\s]+", "", s)
    return s if len(s) <= n else s[: n - 1].rstrip() + "…"


# ---------------------------------------------------------------- 분류 휴리스틱
_CAT_RULES = [
    ("연금·ISA", r"연금|IRP|ISA|퇴직|DC|디폴트옵션|TDF"),
    ("파생", r"선물|옵션|파생|FX|CFD"),
    ("해외주식", r"해외|미국주식|미국\s?주식|글로벌|달러|환전|US\b|나스닥"),
    ("이전·입고", r"입고|타사|옮기|대체입고|이관|이전\s*(이벤트|고객|하고|시)"),
    ("금융상품", r"발행어음|RP|CMA|채권|ELS|DLS|ELB|펀드|랩|Wrap|WRAP|어음|특판|예탁|MMW|국채|ETN|공모주"),
    ("계좌개설", r"계좌\s*개설|신규\s*고객|첫\s*고객|처음|최초|웰컴|Welcome|WELCOME|비대면|신규가입"),
    ("국내주식", r"국내주식|주식|ETF|수수료|매매|거래|모으기|배당|쿠폰"),
]


def _cat(title, hint="", body=""):
    h = hint or ""
    if re.search(r"연금|ISA", h):
        return "연금·ISA"
    if re.search(r"파생|선물", h):
        return "파생"
    if re.search(r"해외", h):
        return "해외주식"
    if re.search(r"금융상품", h):
        return "금융상품"
    for cat, pat in _CAT_RULES:
        if re.search(pat, title or ""):
            return cat
    if re.search(r"비대면|은행연계", h):
        return "계좌개설"
    if re.search(r"국내", h):
        return "국내주식"
    for cat, pat in _CAT_RULES:
        if re.search(pat, (body or "")[:400]):
            return cat
    return "기타"


def _tgt(s):
    s = s or ""
    if re.search(r"휴면", s):
        return "휴면"
    if re.search(r"신규|최초|처음|첫\s*(고객|거래|투자)|웰컴|Welcome|WELCOME", s):
        return "신규"
    if re.search(r"기존\s*고객|기존고객|보유\s*고객|전\s*고객|모든\s*고객|대고객", s):
        return "기존"
    return ""


def _how(s):
    s = s or ""
    if re.search(r"선착순", s):
        return "선착순"
    if re.search(r"전원\s*(지급|제공|증정)|100%\s*(증정|지급)|모든\s*고객에게", s):
        return "전원"
    if re.search(r"추첨|응모|럭키|당첨", s):
        return "추첨"
    if re.search(r"전원", s):
        return "전원"
    return ""


def _apply(s):
    s = s or ""
    if re.search(r"별도\s*신청\s*(없이|불필요|필요\s*없)|자동\s*(적용|지급|참여)|신청\s*없이", s):
        return False
    if re.search(r"이벤트\s*(참여\s*)?신청|신청\s*하기|신청하기|응모\s*하기|응모하기|참여\s*신청|신청\s*후|신청\s*고객|신청\s*시|eventSave|JoinEvent", s):
        return True
    return None


_MONEY = re.compile(r"(\d[\d,]*(?:\.\d+)?)\s*(억|천만|백만|만|천)?\s*원")
_UNIT = {None: 1, "": 1, "천": 1000, "만": 10000, "백만": 1000000, "천만": 10000000, "억": 100000000}
_GOOD_AFTER = re.compile(r"^.{0,14}?(혜택|지급|상품권|쿠폰|캐시|지원금|증정|드려|드립|리워드|받|경품|기프티|백화점|모바일|포인트|현금|투자금|축하금|적립)")
_BAD_AFTER = re.compile(r"^\s*(이상|이하|미만|초과|이내|단위|당|씩\s*입금|입금|순입금|거래|매수|매도|투자\s*시|약정|한도|가입|예치|보유|잔고|까지\s*(?:세제|비과세|세금|공제)|세제|비과세)")


_STRICT_AFTER = re.compile(r"^.{0,12}?(상품권|쿠폰|캐시백|지원금|증정|드려|드립|리워드|경품|기프티|현금|투자금|축하금|혜택|지급)")


def _won_norm(t):
    """'1천5백만원'·'1억 5천만원'·'1만 5천원'처럼 단위가 겹친 금액을 숫자 하나로 바꾼다(1500만원·15000만원·15000원).
    '1억 40만원'(1억 넣으면 40만원)처럼 두 금액을 나란히 쓴 표는 합치지 않는다. 수집 파일은 하나씩 따로 받아 쓰므로 ev_a·ev_b·ev_c·ev_coin·ev_sum에 같은 함수를 둔다"""
    f = lambda v: float((v or "0").replace(",", ""))
    t = re.sub(r"(\d[\d,]*(?:\.\d+)?)\s*억\s*(?:(\d)\s*천\s*(?:(\d)\s*백)?\s*(?:(\d)\s*십)?|(\d{1,2},?\d{3}|\d{3}))\s*만(?=\s*원)",
               lambda m: "%d만" % round(f(m[1]) * 10000 + f(m[2]) * 1000 + f(m[3]) * 100 + f(m[4]) * 10 + f(m[5])), t or "")
    t = re.sub(r"(?<![\d.,])(?:(\d)\s*천\s*(\d)\s*백\s*(?:(\d)\s*십\s*)?|(\d)\s*백\s*(\d)\s*십\s*)만(?=\s*원)",
               lambda m: "%d만" % (f(m[1]) * 1000 + (f(m[2]) + f(m[4])) * 100 + (f(m[3]) + f(m[5])) * 10), t)
    return re.sub(r"(?<![\d.,])(\d[\d,]*)\s*만\s*(\d)\s*천(?:\s*(\d)\s*백)?(?=\s*원)", lambda m: "%d" % (f(m[1]) * 10000 + f(m[2]) * 1000 + f(m[3]) * 100), t)


def _amt(s, strict=False):
    """혜택(현금/상품권/쿠폰)으로 명시된 최대 원화 금액. 불명확하면 0.
    strict=True(본문용): '최대' 또는 혜택 단어가 바로 뒤따르는 금액만, 1억 미만만.
    '최대 N원' 표현이 있으면 그 중 최댓값을 우선한다."""
    best = best_max = 0
    s = _won_norm(s)
    for m in _MONEY.finditer(s):
        try:
            v = float(m.group(1).replace(",", "")) * _UNIT[m.group(2)]
        except (ValueError, KeyError):
            continue
        after = s[m.end(): m.end() + 20]
        before = s[max(0, m.start() - 12): m.start()]
        if _BAD_AFTER.search(after):
            continue
        if strict:
            ok = (re.search(r"최대", before) and not re.search(r"한도|납입", before + after[:6])) or _STRICT_AFTER.search(after)
            if v >= 1e8:
                ok = False
        else:
            ok = re.search(r"최대|총|1인당|인당", before) or _GOOD_AFTER.search(after)
        if ok and v >= 1000:
            if re.search(r"최대", before):
                best_max = max(best_max, v)
            best = max(best, v)
    return int(best_max or best)


_BEN_KEY = re.compile(r"만원|천원|\d원|쿠폰|상품권|포인트|캐시백|지원금|수수료\s*(면제|우대|무료|0)|우대|금리|연\s*\d|%|경품|증정|드려|드립|혜택")


def _main_text(t):
    """유의사항/투자유의 이후(조건·제한 문구)는 잘라낸 본문."""
    t = re.sub(r"\s+", " ", t or "")
    cut = re.search(r"꼭\s*!?\s*알아두세요|이벤트\s*유의\s*사항|유의\s*사항|투자\s*유의|투자자\s*유의", t)
    if cut and cut.start() > 30:
        t = t[: cut.start()]
    return t


def _ben_from_text(t, title=""):
    """공식 본문 텍스트에서 혜택 문장을 짧게 뽑는다."""
    if not t:
        return ""
    t = re.sub(r"\s+", " ", t)
    t = _main_text(t)
    # 1) '최대 N만원' 처럼 금액 혜택을 직접 밝힌 짧은 구절
    m = re.search(r"[^.!?]{0,60}최대\s*[\d,.]+\s*(?:억|천만|백만|만|천)?\s*원[^.!?]{0,60}", t)
    if m and not re.search(r"마케팅|폐쇄|한도|납입", m.group(0)):
        return _cut(m.group(0).strip(" -·:"))
    # 2) '이벤트 혜택' / '혜택 N' 같은 소제목 뒤 구간 우선 (조사 '혜택을/은/이…'는 제외)
    for m in re.finditer(r"(이벤트\s*혜택|혜택\s*내용|혜택\s*안내|혜택\s*\d|혜택)(?![을를이은는도과와의에으로만까])\s*[:·\-]?", t):
        seg = t[m.end(): m.end() + 240].strip(" :·-")
        head = seg[:120]
        if not _BEN_KEY.search(head) or re.search(r"마케팅|유의|제한|폐쇄|해지하|제외", head[:40]) \
                or re.match(r"(지급|수령|금액|적용|보러|제공\s*(일|시기)|기간)", head):
            continue
        seg = re.split(r"(꼭\s*!?\s*알아두세요|유의사항|투자유의|이벤트 대상|이벤트 기간|이벤트 문의|마케팅|좋은정보는|카카오톡 공유)", seg)[0]
        seg = re.sub(r"^[은는이가을를의에도]\s", "", seg).strip()
        if len(seg) > 8:
            return _cut(seg)
    # 3) 혜택 키워드 문장
    for sent in re.split(r"(?<=[.!?])\s|\s(?=[-※•·])", t):
        if title and sent.strip() == title.strip():
            continue
        if re.search(r"마케팅|유의|폐쇄|제외", sent):
            continue
        if re.search(r"만원|천원|쿠폰|상품권|포인트|캐시백|지원금", sent) and 6 < len(sent) < 300:
            return _cut(sent)
    return ""


def _rec(co, title, start, end, url, cat="기타", tgt="", ben="", amt=0, how="", apply=None):
    return {
        "co": co, "title": _cut(_html.unescape(title or "").strip(), 200), "start": start or "", "end": end or "",
        "url": url, "cat": cat, "tgt": tgt, "ben": _cut(ben), "amt": int(amt or 0), "how": how, "apply": apply,
    }


def _alive(end, ing=False):
    if end:
        return end >= _today()
    return bool(ing)


def _warn(co, e):
    print("[ev_a] %s skip: %s" % (co, str(e)[:200].replace("\n", " ")), file=sys.stderr)


def _finish(r, blob):
    """제목+목록요약+본문 묶음(blob)으로 tgt/how/apply/amt 채우기."""
    full = r["title"] + " " + r["ben"] + " " + (blob or "")
    r["tgt"] = r["tgt"] or _tgt(r["title"] + " " + r["ben"] + " " + (blob or "")[:600])
    r["how"] = r["how"] or _how(full)
    if r["apply"] is None:
        r["apply"] = _apply(full)
    r["amt"] = r["amt"] or _amt(r["title"] + " " + r["ben"]) or _amt(_main_text(blob)[:2500], strict=True)
    return r


# ================================================================ 한국투자증권
def _ev_truefriend():
    co = "한국투자증권"
    base = "https://www.truefriend.com/main/customer/notice/Event.jsp"
    items, seen = [], set()
    for page in range(1, 6):
        h, _ = _get(base + "?gubun=i&currentPage=%d" % page)
        found = 0
        for m in re.finditer(r"doView\('(\d+)'\);?\"\s*class=\"event_thum_box\">(.*?)</a>\s*</li>", h, re.S):
            num, blk = m.group(1), m.group(2)
            if num in seen:
                continue
            seen.add(num)
            found += 1
            title = _text((re.search(r'class="title">(.*?)</p>', blk, re.S) or [None, ""])[1])
            con = _text((re.search(r'class="con">(.*?)</p>', blk, re.S) or [None, ""])[1])
            st, en = _range(_text((re.search(r'class="date">(.*?)</p>', blk, re.S) or [None, ""])[1]))
            ing = "event_ing" in blk
            items.append((num, title, con, st, en, ing))
        if not found or ("goPage('%d')" % (page + 1)) not in h:
            break
    out, nd = [], 0
    for num, title, con, st, en, ing in items:
        if not _alive(en, ing):
            continue
        url = base + "?gubun=i&cmd=TF04gb010002&num=" + num
        r = _rec(co, title, st, en, url, ben=con)
        blob = ""
        if nd < MAX_DETAIL:
            nd += 1
            try:
                d, _ = _get(url)
                i = d.find('id="ifrmContent"')
                body = d[i: d.find("</dd>", i)] if i >= 0 else ""
                blob = _text(body) + " " + " ".join(_alts(body, 4))
                if "eventSave" in body or "Event_Save" in body:
                    r["apply"] = True
                if not r["ben"]:
                    r["ben"] = _cut(_ben_from_text(blob, title))
            except Exception as e:  # 상세 실패는 무시
                _warn(co + " 상세 " + num, e)
        r["cat"] = _cat(title, "", con + " " + blob)
        out.append(_finish(r, blob))
    return out


# ================================================================ KB증권
_KB_CLS = {"1": "국내주식", "2": "해외주식", "3": "금융상품", "4": "연금/ISA", "6": "은행연계/비대면", "7": "ETF", "9": "기타"}


def _ev_kb():
    co = "KB증권"
    h, _ = _get("https://www.kbsec.com/go.able?linkcd=m06090002")  # 진행중인 이벤트
    out, nd = [], 0
    for m in re.finditer(r'<dl class="item">(.*?)</dl>', h, re.S):
        blk = m.group(1)
        a = re.search(r'<span class="itxt\w*">(.*?)</span>.*?<a href="([^"]+)"[^>]*class="subj">(.*?)</a>', blk, re.S)
        if not a:
            continue
        hint, href, title = _text(a.group(1)), _html.unescape(a.group(2)), _text(a.group(3))
        st, en = _range(_text((re.search(r'class="date">(.*?)</dd>', blk, re.S) or [None, ""])[1]))
        if not _alive(en, True):
            continue
        url = urllib.parse.urljoin("https://www.kbsec.com/", href)
        r = _rec(co, title, st, en, url)
        blob = ""
        if nd < MAX_DETAIL:
            nd += 1
            try:
                d, _ = _get(url)
                i = d.find('class="viewCont')
                j = d.find('class="btnArea', i) if i >= 0 else -1
                body = d[i: j if j > 0 else i + 60000] if i >= 0 else ""
                blob = _text(body) + " " + " ".join(_alts(body, 4))
                r["ben"] = _ben_from_text(_text(body), title)
            except Exception as e:
                _warn(co + " 상세", e)
        if not r["ben"] and re.search(r"\d\s*(만|천)?원|쿠폰|0원|무료", title):
            r["ben"] = title  # 제목 자체가 혜택을 밝히는 경우
        r["cat"] = _cat(title, hint, blob)
        out.append(_finish(r, blob))
    return out


# ================================================================ 미래에셋증권
def _ev_miraeasset():
    co = "미래에셋증권"
    out, seen = [], set()
    for page in range(1, 6):
        h, _ = _get("https://securities.miraeasset.com/hki/hki7000/r05.do?currentPage=%d" % page)
        found = 0
        for m in re.finditer(r'<li class="colSec">(.*?)</li>', h, re.S):
            blk = m.group(1)
            v = re.search(r"doView\('(\d+)'", blk)
            if not v or v.group(1) in seen:
                continue
            eid = v.group(1)
            seen.add(eid)
            found += 1
            title = _text((re.search(r'class="evTit">(.*?)</dd>', blk, re.S) or [None, ""])[1])
            st, en = _range(_text((re.search(r'class="evDate">(.*?)</dd>', blk, re.S) or [None, ""])[1]))
            ing = "진행중" in blk
            if not _alive(en, ing):
                continue
            alt = " ".join(a for a in _alts(blk, 4) if a != title)
            url = "https://securities.miraeasset.com/mw/mki/mki7000/v01.do?cs_ecis_id=%s&mod=S" % eid
            ben = _ben_from_text(alt, title) if alt else ""
            r = _rec(co, title, st, en, url, ben=ben)
            r["cat"] = _cat(title, "", alt)
            out.append(_finish(r, alt))
        if not found or ("paging('%d')" % (page + 1)) not in h:
            break
    # 신청 필요 여부: 상세에 신청 버튼(JoinEvent 등)이 있는지 확인 (최대 MAX_DETAIL)
    for r in out[:MAX_DETAIL]:
        if r["apply"] is not None:
            continue
        try:
            eid = re.search(r"cs_ecis_id=(\d+)", r["url"]).group(1)
            d, _ = _get("https://securities.miraeasset.com/hki/hki7000/v05.do?cs_ecis_id=%s&strEnd=S" % eid)
            i = d.find("이벤트 상세")
            body = d[i: d.find("prev-next", i)] if i >= 0 else ""
            if re.search(r"JoinEvent|goJoinEvent|evTarg", body):
                r["apply"] = True
            if not r["ben"]:
                r["ben"] = _cut(_ben_from_text(_text(body), r["title"]))
        except Exception as e:
            _warn(co + " 상세", e)
    return out


# ================================================================ 삼성증권
def _ev_samsung():
    """삼성증권: 이벤트 목록 페이지(cmd=eventList)가 스스로 부르는 목록 XHR(cmd=getEventList, JSON)을 읽는다.
    목록 HTML에는 이벤트가 없고 이 XHR이 채운다(2026-12 웹 아카이브 보관본으로 구조 확인).
    홈페이지는 평일 20:00~07:30 KST·휴일 전일 점검 페이지로 리다이렉트 → 그때는 skip(점검)."""
    co = "삼성증권"
    base = "https://www.samsungpop.com/mbw/customer/noticeEvent.do"
    _, final = _get(base + "?cmd=eventList")
    if "index_info" in final or "maintenance" in final.lower():
        raise RuntimeError("점검 시간(점검 페이지로 리다이렉트)")
    hd = {"X-Requested-With": "XMLHttpRequest", "Referer": base + "?cmd=eventList",
          "Content-Type": "application/x-www-form-urlencoded; charset=UTF-8"}
    rows, tot = [], 0
    for page in range(1, 6):
        form = {"cmd": "getEventList", "currentPage": page, "rowsPerPage": 50, "finNews": "", "sd01": "1",
                "SearchText": "", "searchStartDate": "", "searchEndDate": "", "ntcSect": "3", "utm_id": "",
                "cust_id": "", "cate1": "", "cate2": "", "todayEnd": "0", "searchType": "0", "siteGubun": "H24",
                "CustNo1": "", "CustNo2": "", "CustNo3": "", "CustNm": ""}
        raw, f2 = _get(base, data=form, headers=hd)
        if "index_info" in f2:
            raise RuntimeError("점검 시간(점검 페이지로 리다이렉트)")
        j = json.loads(raw)
        if j.get("errorMsg"):
            raise RuntimeError("목록 오류: %s" % j["errorMsg"])
        tot = int(j.get("totalCount") or 0)
        got = j.get("list") or []
        rows += got
        if not got or len(rows) >= tot:
            break
    if not rows and tot:
        raise RuntimeError("목록 구조 인식 실패(파서 점검 필요)")
    hint_of = {"1": "국내주식", "2": "해외주식", "3": "연금", "4": "금융상품/ISA", "5": "파생"}
    out, seen, nd = [], set(), 0
    for x in rows:
        seq = str(x.get("menuSeqNo") or "")
        title = _html.unescape(x.get("ntcTitle1") or "").strip()
        if not seq or seq in seen or not title:
            continue
        seen.add(seq)
        st, en = _range(x.get("period") or "")
        if not _alive(en, True):
            continue
        url = base + "?cmd=eventView&MenuSeqNo=%s&EduSeqNo=%s&ContentType=%s" % (
            seq, x.get("InvstOpinConts") or "", x.get("Etcconts3") or "H")
        summ = _html.unescape(x.get("Etcconts1") or "").strip()      # 목록 요약 문구
        alt = _html.unescape(x.get("EtcConts5") or "").strip()       # 배너 이미지 설명(대상·신청 필수 등)
        r = _rec(co, title, st, en, url, ben=summ)
        if x.get("InvstOpinConts"):   # 목록에 '신청하기' 버튼이 붙는 이벤트
            r["apply"] = True
        blob = alt + " " + summ
        if nd < MAX_DETAIL:
            nd += 1
            try:
                d, f3 = _get(url)
                if "index_info" not in f3:
                    i = d.find('id="zoomCont"')
                    k = d.find("준법감시인", i) if i >= 0 else -1
                    body = d[i:k] if i >= 0 and k > i else (d[i:] if i >= 0 else "")
                    blob += " " + _text(body) + " " + " ".join(_alts(body, 15))
                    if not r["ben"]:
                        r["ben"] = _cut(_ben_from_text(blob, title))
            except Exception as e:
                _warn(co + " 상세", e)
        if not r["ben"]:
            r["ben"] = _cut(re.sub(r"\(기간\s*:[^)]*\)\s*$", "", alt))
        r["cat"] = _cat(title, hint_of.get(str(x.get("Etc1") or ""), ""), blob)
        out.append(_finish(r, blob))
    return out


# ================================================================ 신한투자증권
_SH_LIST = "https://m.shinhansec.com/mweb/anev/evnt/aevnt0001"


def _ev_shinhan():
    co = "신한투자증권"
    # m.shinhansec.com 이벤트 페이지가 (서버 경유로) 읽는 공식 목록 피드
    raw, _ = _get("https://open.shinhansec.com/tplbbs/event_ialpha.html", encoding="cp949")
    j = json.loads(raw.strip().lstrip("﻿"), strict=False)
    out, nd = [], 0
    for x in j.get("list", []):
        title = _html.unescape(x.get("f0") or "").strip()
        st, en = _ymd(x.get("f3")), _ymd(x.get("f4"))
        if not title or not _alive(en, x.get("f2") == "진행중"):
            continue
        if x.get("f2") == "종료":
            continue
        url = (x.get("f6") or "").strip()
        if not url.startswith("http"):
            url = _SH_LIST
        r = _rec(co, title, st, en, url)
        blob = ""
        if url != _SH_LIST and nd < MAX_DETAIL:
            nd += 1
            try:
                d, _ = _get(url)
                d = re.sub(r"\{\"type\":\"page\".*$", "", d, flags=re.S)  # CMS 설정 JSON 제거
                blob = _text(d)
                r["ben"] = _ben_from_text(blob, title)
                s2, e2 = _range(blob[:3000])
                if not r["start"] and s2:
                    r["start"] = s2
            except Exception as e:
                _warn(co + " 상세", e)
        hint = x.get("f10") or ""
        r["cat"] = _cat(title, "" if hint in ("null", "기타") else hint, blob)
        out.append(_finish(r, blob))
    return out


# ================================================================ NH투자증권
def _ev_nh():
    co = "NH투자증권"
    out = []
    for page in range(1, 6):
        raw, _ = _get("https://m.nhsec.com/customer/event/eventList.json?page=%d&category=&keyword=" % page,
                      headers={"X-Requested-With": "XMLHttpRequest",
                               "Referer": "https://m.nhsec.com/customer/event/eventList"})
        res = json.loads(raw).get("result") or {}
        for x in res.get("content", []):
            c = x.get("condition") or x
            title = (c.get("mTitle") or x.get("mTitle") or "").strip()
            st, en = _ymd(c.get("mStartDttm") or x.get("mStartDttm")), _ymd(c.get("mEndDttm") or x.get("mEndDttm"))
            if not title or not _alive(en, True):
                continue
            mno = c.get("mNo") or x.get("mNo")
            link = x.get("mLinkUrl") or c.get("mLinkUrl")
            if (x.get("mExposurePage") or c.get("mExposurePage")) == "Y" and link and str(link).startswith("http"):
                url = link
            else:
                url = "https://m.nhsec.com/customer/event/eventView?mNo=%s" % mno
            summ = (x.get("mSummary") or c.get("mSummary") or x.get("mAlt") or c.get("mAlt") or "").strip()
            content = c.get("mContent") or x.get("mContent") or ""
            body = _text(re.sub(r"(?is)<script.*?</script>", " ", content))
            blob = body + " " + " ".join(_alts(content, 8))
            ben = summ if summ and summ != title else _ben_from_text(blob, title)
            r = _rec(co, title, st, en, url, ben=ben)
            if (x.get("mEntry") or c.get("mEntry")) == "Y":
                r["apply"] = True
            r["cat"] = _cat(title, "", summ + " " + blob)
            out.append(_finish(r, blob))
        if res.get("lastPage", True) or page >= int(res.get("totalPages") or 1):
            break
    return out


# ================================================================ 키움증권
def _ev_kiwoom():
    """키움증권: 진행중 이벤트 목록 XHR(/e/common/event/SIngEventListAjax)이 Eversafe 봇 차단
    (eversafeThreat, CD-14000)으로 JS 토큰 없이는 거부된다. 우회하지 않고 skip."""
    co = "키움증권"
    try:
        raw, _ = _get("https://www.kiwoom.com/e/common/event/SIngEventListAjax",
                      data={"gds_tp": "", "mdia_tp": "H"},
                      headers={"X-Requested-With": "XMLHttpRequest",
                               "Referer": "https://www.kiwoom.com/e/common/event/VIngEventView?tp="})
    except urllib.error.HTTPError as e:
        body = e.read().decode("utf-8", "replace") if hasattr(e, "read") else ""
        if "eversafe" in body.lower():
            raise RuntimeError("봇 차단(Eversafe CD-14000) — 우회하지 않음")
        raise
    j = json.loads(raw)
    if j.get("eversafeThreat") or j.get("result") != "Y":
        raise RuntimeError("봇 차단(Eversafe) 응답 — 우회하지 않음")
    out = []
    for v in j.get("ingList") or []:
        cd = v.get("evnt_cd") or ""
        title = _html.unescape(v.get("evnt_nm") or "")
        st, en = _ymd(v.get("startday")), _ymd(v.get("endday"))
        if not _alive(en, True):
            continue
        if cd.startswith("EC"):
            url = "https://www.kiwoom.com/e/wm/event/evtUser%sView" % cd
        else:
            url = "https://www.kiwoom.com/e/home/event/VEvent%sView" % cd
        r = _rec(co, title, st, en, url)
        r["cat"] = _cat(title)
        out.append(_finish(r, ""))
    return out


# ================================================================ 집계
BROKERS = [
    ("KB증권", _ev_kb),
    ("미래에셋증권", _ev_miraeasset),
    ("삼성증권", _ev_samsung),
    ("신한투자증권", _ev_shinhan),
    ("키움증권", _ev_kiwoom),
]


def collect() -> list:
    out = []
    for co, fn in BROKERS:
        try:
            rs = fn()
            seen = set()
            for r in rs:
                k = (r["title"], r["end"])
                if k not in seen:
                    seen.add(k)
                    out.append(r)
        except Exception as e:  # noqa
            _warn(co, e)
    return out


if __name__ == "__main__":
    print(json.dumps(collect(), ensure_ascii=False, indent=1))
