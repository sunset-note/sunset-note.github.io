#!/usr/bin/env python3
"""USD RP(외화RP, 달러 RP) 금리 수집기 — 증권사 공식 공개 페이지만 사용.

collect() -> list of dict:
  {"k":"rp","co":..,"n":..,"r":수시형 연%,"terms":[[일수,연%],..],"min":..,
   "d":"YYYY-MM-DD"(페이지 기준일, 없으면 ''),"url":공식페이지,"note":..}

terms 의 일수는 구간(예: 31~60일)의 시작일. 모든 금리는 세전 연율.
표준 라이브러리만 사용 (Python 3.9). 증권사별 1~2회 요청.
"""
import html
import http.client
import json
import re
import sys
import time
import urllib.parse


UA = "Mozilla/5.0"
TIMEOUT = 25
RMIN, RMAX = 0.5, 8.0


# ---------------------------------------------------------------- helpers
def _decode(raw, ctype=""):
    m = re.search(r"charset=([\w-]+)", ctype or "", re.I)
    enc = m.group(1) if m else None
    if not enc:
        m = re.search(rb"""<meta[^>]+charset=["']?([\w-]+)""", raw[:4000], re.I)
        enc = m.group(1).decode("ascii", "ignore") if m else None
    cands = []
    if enc:
        e = enc.lower()
        cands.append("cp949" if e in ("euc-kr", "euckr", "ks_c_5601-1987", "x-windows-949") else e)
    cands += ["utf-8", "cp949"]
    for e in cands:
        try:
            return raw.decode(e)
        except (UnicodeDecodeError, LookupError):
            continue
    return raw.decode("utf-8", "replace")


def _get_once(url, body, h):
    """http.client 직접 사용.
    urllib 은 항상 'Connection: close' 를 보내는데, 미래에셋 서버는 이 경우 응답을
    절반에서 끊어 보냄(Content-Length 없이 연결 종료). 그래서 keep-alive 로 요청하고
    리다이렉트는 직접 따라감(최대 5회)."""
    for _ in range(6):
        u = urllib.parse.urlsplit(url)
        Conn = http.client.HTTPSConnection if u.scheme == "https" else http.client.HTTPConnection
        c = Conn(u.netloc, timeout=TIMEOUT)
        try:
            path = (u.path or "/") + ("?" + u.query if u.query else "")
            hh = dict(h)
            if body is not None:
                hh.setdefault("Content-Type", "application/x-www-form-urlencoded; charset=UTF-8")
            c.request("POST" if body is not None else "GET", path, body=body, headers=hh)
            r = c.getresponse()
            raw = r.read()
            if r.status in (301, 302, 303, 307, 308) and r.getheader("Location"):
                url = urllib.parse.urljoin(url, r.getheader("Location"))
                if r.status in (301, 302, 303):
                    body = None
                continue
            if r.status >= 400:
                raise RuntimeError("HTTP %d" % r.status)
            return _decode(raw, r.getheader("Content-Type", "")), url
        finally:
            c.close()
    raise RuntimeError("리다이렉트 과다")


def _fetch(url, data=None, headers=None, want_url=False):
    """GET (data=None) 또는 POST. 1회 재시도. text 또는 (text, final_url) 반환."""
    h = {"User-Agent": UA, "Accept": "*/*", "Accept-Language": "ko-KR,ko;q=0.9"}
    if headers:
        h.update(headers)
    body = None
    if data is not None:
        body = data if isinstance(data, bytes) else data.encode("utf-8")
    last = None
    for attempt in range(2):
        try:
            txt, final = _get_once(url, body, h)
            return (txt, final) if want_url else txt
        except Exception as e:  # noqa: BLE001
            last = e
            if attempt == 0:
                time.sleep(2)
    raise last


def _text(s):
    """HTML -> 공백 정규화된 평문."""
    s = re.sub(r"(?is)<(script|style)\b.*?</\1>", " ", s)
    s = re.sub(r"(?s)<!--.*?-->", " ", s)
    s = re.sub(r"<[^>]+>", " ", s)
    s = html.unescape(s)
    return re.sub(r"\s+", " ", s).strip()


def _ymd(y, m, d):
    return "%04d-%02d-%02d" % (int(y), int(m), int(d))


def _f(x):
    return round(float(str(x).replace(",", "").strip()), 3)


def _ok(r):
    return r is not None and RMIN <= r <= RMAX


def _rec(co, n, r, terms, d, url, note, mn=""):
    terms = [[int(a), _f(b)] for a, b in terms if _ok(_f(b))]
    terms.sort()
    return {"k": "rp", "co": co, "n": n, "r": r, "terms": terms, "min": mn,
            "d": d, "url": url, "note": note}


# ---------------------------------------------------------------- brokers
def kb():
    url = "https://m.kbsec.com/go.able?linkcd=s010600010001"
    t = _text(_fetch(url))
    i = t.index("USD RP 온라인 상품 수익률")
    seg = t[i:t.index("USD RP 영업점", i)]
    r = _f(re.search(r"수시식\(개인/법인\)\s*([\d.]+)\s*%", seg).group(1))
    terms = re.findall(r"(\d+)일\s*([\d.]+)\s*%", seg)
    m = re.search(r"(20\d\d)/(\d\d)/(\d\d)\s*기준", t)
    d = _ymd(*m.groups()) if m else ""
    m = re.search(r"최소 가입금액 USD\(\$\)\s*([\d,]+)", t)
    mn = "$" + m.group(1) if m else ""
    return [_rec("KB증권", "외화RP(USD) 온라인", r, terms, d, url,
                 "수시식, 31일 단위 자동재투자, 매수 영업일 09:00~15:30", mn)]


def kis():
    url = "https://www.truefriend.com/main/mall/product/bond/foreign_rp.jsp"
    t = _text(_fetch(url))
    i = t.index("USD(미국달러) 금리 기준일")
    j = t.find("JPY(엔) 금리", i)
    seg = t[i:j if j > 0 else i + 1500]
    m = re.search(r"기준일\s*:\s*(20\d\d)\.(\d{1,2})\.(\d{1,2})", seg)
    d = _ymd(*m.groups()) if m else ""
    r = _f(re.search(r"수시형\s*개인/법인\s*연\s*([\d.]+)\s*%", seg).group(1))
    terms = re.findall(r"(\d+)(?:~\d+)?일(?:\s*중 특정일)?\s*연\s*([\d.]+)\s*%", seg)
    return [_rec("한국투자증권", "외화RP(USD)", r, terms, d, url,
                 "수시형(개인/법인), 기간형 7~365일")]


def shinhan():
    url = "https://www.shinhansec.com/siw/wealth-management/bond-rp/5990/view.do"
    api = "https://www.shinhansec.com/siw/wealth-management/bond-rp/5990/data.do"
    js = json.loads(_fetch(api, data="{}", headers={
        "Content-Type": "application/json; charset=UTF-8",
        "X-Requested-With": "XMLHttpRequest", "Referer": url}))
    b = js.get("body", js)
    rows = [x for x in b["resultList2"] if x.get("대고객RP통화코드", "USD") == "USD"]
    r = None
    terms = []
    for x in rows:
        if x.get("RP펀드코드") == "2610" and str(x.get("이율조회순번")) == "1":
            r = _f(x["대고객RP개인약정이율"])
        elif x.get("RP펀드코드") == "2611":
            m = re.match(r"\s*(\d+)", x.get("RP구간", ""))
            if m and int(m.group(1)) >= 7:   # 1~6일 구간은 0.1% 패널티 구간
                terms.append((int(m.group(1)), x["대고객RP개인약정이율"]))
    ymd = str(b.get("적용일자", ""))
    d = _ymd(ymd[:4], ymd[4:6], ymd[6:8]) if re.fullmatch(r"\d{8}", ymd) else ""
    return [_rec("신한투자증권", "USD RP 온라인", r, terms, d, url,
                 "수시형(28일 자동재투자), 매매 영업일 09:00~15:00", "$1")]


def mirae():
    url = "https://trading.securities.miraeasset.com/hks/hks4033/n02.do"
    t = _text(_fetch(url))
    m = re.search(r"구분/통화 USD CNY JPY EUR 연 수익률\(세전\)\s*([\d.]+)%", t)
    r = _f(m.group(1))
    i = t.index("투자기간(일) USD CNY JPY EUR")
    seg = t[i:i + 600]
    terms = [(a, c) for a, _b, c in re.findall(r"(\d+)~(\d+)\s*([\d.]+)%\s*[\d.]+%", seg)]
    return [_rec("미래에셋증권", "외화RP(USD)", r, terms, "", url,
                 "수시형(31일 자동재투자), 영업일 09:00~15:00, 기준일 표기 없음", "$10")]


def hanwha():
    url = "https://www.hanwhawm.com/static/finance/inbond/FI470_2t.htm"
    t = _text(_fetch(url))
    i = t.index("USD RP 상품수익률 상품유형")
    seg = t[i:t.index("※", i)]
    r = _f(re.search(r"수시형\s*1일 이상\s*([\d.]+)%", seg).group(1))
    j = seg.index("계약형")
    terms = [(a, c) for a, _b, c in re.findall(r"(\d+)~(\d+)\s*([\d.]+)%", seg[j:])]
    m = re.search(r"작성기준일\s*\((20\d\d)\.(\d\d)\.(\d\d)\)", t)
    d = _ymd(*m.groups()) if m else ""
    return [_rec("한화투자증권", "USD RP", r, terms, d, url, "수시형, 계약형 7~365일")]


def daishin():
    url = ("https://www.daishin.com/content/w/fnmall/bondrp/"
           "foreignCurrencyRpIntroduce.ds?p=1645&v=1125&m=1024")
    t = _text(_fetch(url))
    m = re.search(r"기준일\s*:\s*(20\d\d)/(\d\d)/(\d\d)", t)
    d = _ymd(*m.groups()) if m else ""
    i = t.index("투자구간(일)")
    seg = t[i:i + 500]
    hdr = re.findall(r"(\d+)~(\d+)", seg[:seg.index("USD RP")])
    vals = re.findall(r"([\d.]+)%\s*/\s*[\d.]+%", seg[seg.index("USD RP"):])
    if len(hdr) < 2 or len(vals) < len(hdr):
        raise ValueError("표 구조 변경")
    r = _f(vals[0])                       # 자동매매 1~30
    terms = [(hdr[k][0], vals[k]) for k in range(1, len(hdr))]
    return [_rec("대신증권", "외화RP(USD)", r, terms, d, url,
                 "자동매매(수시) 1~30일, 약정매매 7~365일, 개인/법인 동일")]


def samsung():
    # 금리는 XHR(JSON) getForeign.do 로 채워짐(2026-12 확인). rec1=외화수시RP(개인 약정이율), rec2List=약정RP 기간별
    # (a_VLTN_YL01~04 = 1~10만/10만~50만/50만~100만/100만달러 이상 구간), rec3=기간 경계. 페이지 setForeignData()와 같은 필드.
    url = "https://www.samsungpop.com/ux/kor/finance/rp/rpinfo/rp.do?purpose=1"
    # 점검시간(평일 20:00~07:30 KST·휴일 전일)엔 안내 페이지(index_info.html)로 넘어감 → 실패가 아니라 점검으로 남긴다
    s, fin = _fetch("https://www.samsungpop.com/ux/kor/finance/rp/rpinfo/getForeign.do?crnyCode=USD", data=b"",
                    headers={"X-Requested-With": "XMLHttpRequest", "Referer": url}, want_url=True)
    if "index_info" in fin:
        raise RuntimeError("점검 시간(점검 페이지로 리다이렉트)")
    j = json.loads(s)
    r1 = j.get("rec1") or {}
    r = _f(r1.get("A_CTRT_INTT_RATE"))
    if not _ok(r):
        raise ValueError("수시형 금리 없음 (getForeign.do 응답 형식 변경?)")
    r3 = j.get("rec3") or {}
    terms = []
    for i, row in enumerate((j.get("rec2List") or [])[:5]):
        start = int(r3.get("A_RP_PERD_LMT_AMNT%d" % (i + 1), "0") or 0)
        if start > 0:
            terms.append((start, row.get("a_VLTN_YL01")))
    bd = r1.get("BSNS_DATE", "")
    d = _ymd(bd[:4], bd[4:6], bd[6:8]) if len(bd) >= 8 else ""
    return [_rec("삼성증권", "외화RP(USD)", r, terms, d, url, "수시형(개인), 약정형 7~365일(10만달러 미만 구간 금리)")]


def yuanta():
    # 표는 서버 렌더링. 비영업일에는 '데이터가 없습니다.'로 비어 있음 (2026-12-05 토 확인).
    url = "https://file.myasset.com/myasset/mall/item/frgnrp/MA_0610001_P1.cmd"
    s = _fetch(url)
    i = s.index("투자기간 및 이자율</h3>")
    head = _text(s[i:i + 400])
    m = re.search(r"(20\d\d)년\s*(\d\d)월\s*(\d\d)일\s*현재", head)
    d = _ymd(*m.groups()) if m else ""
    tb = re.search(r"(?is)<tbody>(.*?)</tbody>", s[i:]).group(1)
    r = None
    terms = []
    for tr in re.findall(r"(?is)<tr\b.*?</tr>", tb):
        cells = [_text(c) for c in re.findall(r"(?is)<td\b[^>]*>(.*?)</td>", tr)]
        if len(cells) < 3 or "USD" not in cells[0].upper():
            continue
        mr = re.search(r"(\d+\.\d+)", cells[2])
        if not mr:
            continue
        rate = _f(mr.group(1))
        md = re.search(r"(\d+)", cells[1])
        if "수시" in cells[1] or (md and int(md.group(1)) <= 1 and r is None):
            r = rate
        elif md:
            terms.append((int(md.group(1)), rate))
    if r is None and not terms:
        raise ValueError("금리표 비어 있음 (비영업일/영업시간 외 가능)")
    return [_rec("유안타증권", "USD RP", r, terms, d, url,
                 "수시형 29일 단위 자동재투자, 영업일 09:00~15:00 (표 구조 일부 미검증)", "$1")]


def meritz():
    # 비활성: 페이지 및 금리 XHR(/bond/FcRpInfoSearch.do)이 JS 봇 차단 챌린지를 반환(HTTP 400).
    # 우회하지 않음. 참고용으로만 남김.
    url = "https://home.imeritz.com/bond/FcRpInfo.do"
    js = json.loads(_fetch("https://home.imeritz.com/bond/FcRpInfoSearch.do",
                           data="custClsCode=1", headers={
                               "Content-Type": "application/x-www-form-urlencoded; charset=UTF-8",
                               "X-Requested-With": "XMLHttpRequest", "Referer": url}))
    rows = js["resultList"][0]
    r = None
    terms = []
    for x in rows:
        if x.get("RpProdTypeCode") == "30" and r is None:
            r = _f(x["AplyInrt"])
        elif x.get("RpProdTypeCode") == "70":
            terms.append((int(_f(x["SctnStaDynu"])), x["AplyInrt"]))
    return [_rec("메리츠증권", "외화RP(USD) 개인", r, terms, "", url,
                 "영업점·전화 매매, 영업일 09:00~14:00", "$100")]


BROKERS = [kb, kis, shinhan, mirae, hanwha, daishin, samsung, yuanta]
# meritz 는 봇 차단으로 제외 (BROKERS 에 넣지 않음)


def collect() -> list:
    out = []
    for fn in BROKERS:
        try:
            for rec in fn():
                if not _ok(rec.get("r")):
                    print("[rate_rp] %s: 수시형 금리 이상치/없음(%r) → 제외" % (fn.__name__, rec.get("r")),
                          file=sys.stderr)
                    continue
                out.append(rec)
        except Exception as e:  # noqa: BLE001
            print("[rate_rp] %s 건너뜀: %s: %s" % (fn.__name__, type(e).__name__, str(e)[:120]),
                  file=sys.stderr)
    return out


if __name__ == "__main__":
    print(json.dumps(collect(), ensure_ascii=False, indent=1))
