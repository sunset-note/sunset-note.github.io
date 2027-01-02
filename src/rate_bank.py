# 은행(시중·인터넷·지방) 파킹통장(수시입출금) 금리를 각 은행 공식 홈페이지에서 모은다.
# 저축은행은 모으지 않는다. 표준 라이브러리만 쓴다.
#
# 원칙
# - 각 은행 공식 상품 페이지(또는 그 페이지가 스스로 부르는 공개 XHR/JSON)만 쓴다. 로그인·우회·집계사이트 없음.
# - 상품마다 요청 1~2회. 은행 하나가 깨져도 나머지는 그대로 (경고 한 줄만 stderr).
# - 숫자를 못 읽으면 그 상품은 버린다(엉터리 값을 내보내지 않음). 금리 정상범위 0.01~10%.
#
# 필드 뜻 (rate.py 저축은행 레코드와 같은 모양)
# - hi  : 우대·이벤트 포함 최고금리
# - lo  : 우대 없이 '가장 작은 잔액 구간'에 붙는 기본금리 (누구나 받는 금리).
#         은행 표기의 '기본 0.01%'(최상위 초과구간 금리)와 다를 수 있음 → 원문은 note에 남김
# - cap : hi가 적용되는 금액 상한(원). 모르거나 제한 없으면 0
# - t   : 우대 없는 '기본' 잔액 구간표 [[상한원 or None, 금리]]. 구간이 없거나 전 구간 같은 금리면 []
# - via : 가입 채널 "1"영업점 "2"인터넷 "3"앱, 여러 개면 VIA_SEP로 이음
# - d   : 은행이 밝힌 금리 기준일(YYYY-MM-DD). 페이지에 없으면 ''
import unicodedata
import datetime, html, json, re, sys, time, urllib.parse, urllib.request

UA = "Mozilla/5.0"  # 전체 크롬 UA는 일부 은행이 막음
TIMEOUT = 25
VIA_SEP = ","   # 저축은행 공시(JOIN_LOCATION)와 같은 쉼표


# ---------------------------------------------------------------- 공통 도우미
def fetch(url, data=None, headers=None, t=TIMEOUT):
    """GET(data 없음) 또는 POST. 1회 재시도. 문자셋(EUC-KR 포함) 판별해 str로 돌려준다."""
    h = {"User-Agent": UA, "Accept": "*/*"}  # Accept 없으면 빈 응답을 주는 곳이 있음(IBK)
    h.update(headers or {})
    if isinstance(data, dict):
        data = urllib.parse.urlencode(data).encode()
    elif isinstance(data, str):
        data = data.encode()
    err = None
    for i in range(2):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, data=data, headers=h), timeout=t) as r:
                raw = r.read()
                cs = r.headers.get_content_charset()
            return decode(raw, cs)
        except Exception as e:
            err = e
            if i == 0: time.sleep(2)
    raise err


def decode(raw, cs=None):
    if not cs:
        m = re.search(rb"""charset=["']?([\w-]+)""", raw[:3000], re.I)
        cs = m.group(1).decode() if m else "utf-8"
    cs = cs.lower()
    if cs in ("euc-kr", "euckr", "ks_c_5601-1987", "x-windows-949", "ms949"):
        cs = "cp949"  # EUC-KR 상위집합
    try:
        return raw.decode(cs)
    except (UnicodeDecodeError, LookupError):
        try:
            return raw.decode("utf-8")
        except UnicodeDecodeError:
            return raw.decode("cp949", "replace")


def text(s):
    """HTML → 한 줄 평문"""
    s = re.sub(r"<(script|style)\b.*?</\1>", " ", s, flags=re.S | re.I)
    s = re.sub(r"<!--.*?-->", " ", s, flags=re.S)
    s = html.unescape(re.sub(r"<[^>]+>", " ", s))
    return re.sub(r"\s+", " ", s.replace("​", " ")).strip()


def grab(pat, s, g=1, default=None):
    m = re.search(pat, s, re.S)
    return m.group(g).strip() if m else default


def between(s, a, b, n=2000):
    """s에서 a 다음부터 b 앞까지(없으면 n자)"""
    i = s.find(a)
    if i < 0: return ""
    i += len(a)
    j = s.find(b, i) if b else -1
    return s[i:j if j > i else i + n].strip()


def ymd(s):
    """'2026.12.01' '2026-12-01' '20261201' → '2026-12-01'"""
    m = re.search(r"(20\d\d)[.\-/]?\s*(\d{1,2})[.\-/]?\s*(\d{1,2})", s or "")
    return f"{m.group(1)}-{int(m.group(2)):02d}-{int(m.group(3)):02d}" if m else ""


def kst_today():
    return (datetime.datetime.utcnow() + datetime.timedelta(hours=9)).date()


def via_of(s):
    """채널 문구 → '1|2|3'"""
    out = []
    if "영업점" in s or "창구" in s: out.append("1")
    if "인터넷" in s: out.append("2")
    if re.search(r"앱|스마트|모바일|폰|비대면|i-ONE|JBANK", s): out.append("3")
    return VIA_SEP.join(out)


# rate.py의 금액·구간 파서를 그대로 복사(모듈끼리 독립 유지)
def amount(s):
    """'1억원', '3백만원', '5,000만 원', '2억5천만원', '1천5백만원', '1000000원' → 원"""
    s = s.replace(",", "").replace(" ", "")
    tot = 0.0
    # '1천5백만'은 (1천+5백)×만. 억·만 앞의 천·백·십을 먼저 더한 뒤 곱한다
    for m in re.finditer(r"((?:\d+(?:\.\d+)?[천백십]?)+)(억|만)?", s):
        n = sum(float(d) * {"천": 1e3, "백": 1e2, "십": 10}.get(u, 1) for d, u in re.findall(r"(\d+(?:\.\d+)?)([천백십]?)", m.group(1)))
        tot += n * {"억": 1e8, "만": 1e4}.get(m.group(2), 1)
    return tot

AMT = r"\d[\d,\.]*\s*(?:억|천만|백만|십만|만|천)?(?:\s*\d[\d,\.]*\s*(?:천만|백만|십만|만|천))*\s*원?"

def tiers(text):
    """기타 유의사항에서 [(상한 원, 금리%)] 목록. 상한 없는 마지막 구간은 inf."""
    out = []
    for line in re.split(r"[\n;]|(?<=%\))|(?<=%)\s*(?=-|\d\))|(?<=%)\s*,", text or ""):
        line = re.sub(r"^\s*(?:[-*※·•]|\d+[.)]|[①-⑩]|\(\d+\))\s*", "", line.strip())
        rates = re.findall(r"(\d+(?:\.\d+)?)\s*%", line)
        if not rates: continue
        amts = [amount(a) for a in re.findall(AMT, line) if re.search(r"(억|만|천|원)", a) and amount(a) >= 1000]
        if not amts: continue
        rs = [float(x) for x in rates if float(x) < 20]
        if not rs: continue
        r = max(rs)
        if "이하" in line or "까지" in line or "미만" in line:
            out.append(("le", max(amts), r))
        elif "초과" in line or "이상" in line:
            out.append(("gt", min(amts), r))
    clean, pend = [], None
    for kind, a, r in out:
        if pend and a > pend[0]:
            clean.append((a, pend[1])); pend = None
        if kind == "le": clean.append((a, r))
        else: pend = (a, r)
    if pend: clean.append((float("inf"), pend[1]))
    if len(clean) < 2 or any(clean[i][0] >= clean[i + 1][0] for i in range(len(clean) - 1)): return []
    return [[None if c == float("inf") else int(c), r] for c, r in clean]


def seg_tiers(seg):
    """'5천만원 이하 1.81 % 5천만원 초과분 2.20 %' 같은 한 줄 표 → 구간표. 전 구간 같은 금리면 []"""
    pieces = re.findall(r"[^%]*?\d\s*%", seg or "")
    t = tiers("\n".join(pieces))
    return t if len({r for _, r in t}) > 1 else []


def tiers_str(t):
    def won(a):
        if a is None: return ""
        return f"{a / 1e8:g}억원" if a >= 1e8 and a % 1e7 == 0 else f"{a / 1e4:g}만원"
    out, prev = [], None
    for c, r in t:
        out.append(f"{won(c)} 이하 {r:g}%" if c else f"{won(prev)} 초과 {r:g}%")
        prev = c
    return ", ".join(out)


def rec(bank, n, hi, lo, url, cap=0, t=None, note="", sw="", tgt="", biz=False, via="", pay="", d="", **ex):
    # ex: bm 우대가 붙는 달 수(가입일부터), bp 그동안의 구간금리, ap 그 뒤(또는 이벤트가 끝난 지금)의 구간금리, w 잔액 전체에 한 금리, ee 끝난 이벤트 날짜
    hi, lo = float(hi), float(lo)
    if hi < lo: hi, lo = lo, hi
    for v in (hi, lo):
        if not 0.01 <= v <= 10: raise ValueError(f"{bank} {n}: 금리 {v} 범위 밖")
    for c, r in (t or []):
        if not 0.01 <= r <= 10: raise ValueError(f"{bank} {n}: 구간금리 {r} 범위 밖")
    for k in ("bp", "ap"):
        for c, r in ex.get(k) or []:
            if not 0.01 <= r <= 10: raise ValueError(f"{bank} {n}: {k} 금리 {r} 범위 밖")
    return {**{k: v for k, v in ex.items() if v}, "k": "bank", "bank": bank, "n": n, "hi": round(hi, 3), "lo": round(lo, 3), "cap": int(cap or 0),
            "t": t or [], "note": (note or "")[:600], "sw": (sw or "")[:900], "tgt": (tgt or "")[:200],
            "biz": bool(biz), "via": via, "pay": pay, "d": d, "url": url}


def months(x):
    """'가입일로부터 N개월간/동안' 우대 기간. 원문에 없으면 0(짐작하지 않음)"""
    m = re.search(r"가입일로?부터\s*(\d+)\s*개월\s*(?:간|동안)", x)
    return int(m.group(1)) if m else 0


def ended(x):
    """이벤트 기간이 지났으면 끝난 날(YYYYMMDD), 아니면 ''"""
    m = re.search(r"(?:대상 기간|이벤트\s*기간)\s*:?\s*[^~]{0,30}~\s*(\d{4})\.\s*(\d{1,2})\.\s*(\d{1,2})", x)
    e = "%s%02d%02d" % (m.group(1), int(m.group(2)), int(m.group(3))) if m else ""
    return e if e and e < kst_today().strftime("%Y%m%d") else ""


def plus(t, add, upto=None):
    """구간금리 t에 upto원까지 add%p를 더한다"""
    out, low = [], 0
    for c, r in t:
        top = c if c is not None else float("inf")
        if upto and low < upto < top: out += [[upto, round(r + add, 3)], [c, r]]
        else: out.append([c, round(r + (add if not upto or low < upto else 0), 3)])
        low = top
    return out


# ---------------------------------------------------------------- 인터넷은행
def toss():
    # 상품 페이지(product-service/savings/account)가 금리표 빈칸(${{baseRate}})을 채울 때 부르는 공개 API
    api = "https://api.tossbank.com/api-public/savings-interest/products/"
    url = "https://www.tossbank.com/product-service/savings/account"
    out = []
    for pid, name, tgt, extra in (
        (31, "토스뱅크 통장", "14세 이상 실명의 개인(1인 1계좌)",
         "매일 이자받기 가능. 금액구간 잔액은 「토스뱅크 모으기」와 합산하며 모으기 잔액에 높은 금리를 우선 적용."),
        (117, "토스뱅크 나눠모으기 통장", "토스뱅크 통장 보유 개인",
         "토스뱅크 수시입출금 금리 공시(demand-deposit) 기준."),
    ):
        try:
            j = json.loads(fetch(api + str(pid), headers={"Referer": url}))
            base = float(j["baseRate"])
            after = float(j.get("afterLimitRate") or base)
            lim = int(float(j.get("limitAmountValue") or 0))
            t = [[lim, base], [None, after]] if lim and after != base else []
            note = f"연 {base:g}%" + (f" ({lim / 1e4:,.0f}만원 초과분 연 {after:g}%)" if t else "") + ". " + extra
            out.append(rec("토스뱅크", name, max(base, after), base if not t else t[0][1], url,
                           cap=lim if t and base > after else 0, t=t, note=note, tgt=tgt, via="3",
                           d=ymd(j.get("baseDate", ""))))
        except Exception as e:
            warn(f"토스뱅크 {name}", e)
    return out


def kakao():
    # 2026-12 개편: '1억원 이하분까지 연 1.80% / 1억원 초과분부터 연 2.70%' 금액구간형, 보관한도 무제한.
    url = "https://www.kakaobank.com/products/safeboxes"
    x = text(fetch(url))
    seg = " ".join(re.findall(r"[\d,.]+\s*(?:억|천만|백만|만)?\s*원\s*(?:이하분까지|이하|초과분부터|초과)\s*연\s*[\d.]+\s*%", x))
    t = seg_tiers(seg)
    rates = [float(v) for v in re.findall(r"연\s*([\d.]+)\s*%", seg)]
    if not rates:
        m = re.search(r"기본\s*연\s*([\d.]+)\s*%", x)
        if not m: raise ValueError("금리 문구 없음")
        rates = [float(m.group(1))]
    lo = t[0][1] if t else min(rates)
    hi = max(rates)
    m = re.search(r"(\d{4}\.\d{1,2}\.\d{1,2})\s*기준", x)
    unlimited = "한도 무제한" in x or "한도 제한 없이" in x
    lim = None if unlimited else grab(r"증액한도\s*:\s*([\d,]+\s*(?:억|천만|백만|만)?원)", x)
    coupon = grab(r"금리쿠폰\s*(금리쿠폰 사용 시.*?제공)", x, default="")
    tier_s = tiers_str(t) if t else f"연 {lo:g}%"
    return [rec("카카오뱅크", "세이프박스", hi, lo, url, cap=0 if unlimited else int(amount(lim or "0")), t=t, via="3",
                d=ymd(m.group(1)) if m else "",
                note=f"금액구간별 금리(세전): {tier_s}. 초과분에만 높은 금리 적용. "
                     f"보관한도 {'무제한' if unlimited else (lim or '-')}, 매일 이자받기 가능. 금리쿠폰 우대는 쿠폰별로 달라 hi에 넣지 않음.",
                sw=coupon, tgt=grab(r"가입대상\s*(.*?)\s*가입제한", x, default=""))]


def kbank():
    url = "https://www.kbanknow.com/web/product/deposit/plusbox"
    x = text(fetch(url))
    seg = between(x, "금액구간 금리", "이자계산방법", 300)
    t = seg_tiers(seg)
    rates = [float(v) for v in re.findall(r"([\d.]+)\s*%", seg)]
    if not rates: raise ValueError("금리표 없음")
    lo = t[0][1] if t else rates[0]
    hi = max(rates)
    return [rec("케이뱅크", "플러스박스", hi, lo, url, cap=0, t=t,
                note=f"금액구간별 금리: {tiers_str(t) if t else seg[:200]}. 큰 금액일수록 높은 구간(초과분에만 적용). 한도·조건 없음, 매일 이자받기.",
                tgt=grab(r"가입대상\s*:\s*(.*?)\s*예금종", x, default=""), via="3",
                d=ymd(grab(r"조회기준일\s*:\s*([\d.]+)", x, default="")))]


# ---------------------------------------------------------------- 시중은행(외국계)
def sc():
    # 금리안내 > 입출금자유 화면(InterestRateDeposit3P.jsp)이 부르는 공개 JSON
    page = "https://www.standardchartered.co.kr/np/kr/pl/et/InterestRateDeposit3P.jsp"
    today = kst_today()
    body = {"serviceID": "HP_AP_RM_DepRate.selectFrontDepRateList",
            "task": "com.scfirstbank.web.ap.rm.task.HP_AP_RM_DepRateTask",
            "action": "selectFrontDepRateList", "PARTY_FG": "P", "TYPE_CD": "243",
            "searchdate": "", "searchexist": "", "searchprdctid": "",
            "searchyear": str(today.year), "searchmonth": f"{today.month:02d}", "searchday": f"{today.day:02d}"}
    s = fetch("https://www.standardchartered.co.kr/np/kr/pl/et/selectFrontDepRateList",
              data=json.dumps(body), headers={"Content-Type": "application/json;charset=UTF-8", "Referer": page})
    rows = [v["OUTPUT"] for v in json.loads(s)["vector"]]
    sb = [r for r in rows if r.get("PRDCT_NM") == "스마트박스통장"]
    if not sb: raise ValueError("스마트박스통장 행 없음")
    rates = [float(r["DFLT_INT_RATE"]) + float(r.get("PRFRNCL_INT_RATE") or 0) for r in sb]
    parts = [f"{r['INT_RATE_TTL']} 연 {float(r['DFLT_INT_RATE']):g}%" + (f" ({r['RMK']})" if r.get("RMK") else "") for r in sb]
    chan = {r.get("ENTRNC_TYPE", "") for r in sb}
    m = re.search(r"잔액 중\s*(\d+)%.*?(\d+\s*(?:억|천만|백만|만)원)\s*이상", " ".join(r.get("RMK") or "" for r in sb))
    p = int(m.group(1)) / 100 if m else 0
    ap = [[int(amount(m.group(2))), min(rates)], [None, round(max(rates) * p + min(rates) * (1 - p), 3)]] if m else []
    return [rec("SC제일은행", "스마트박스통장", max(rates), min(rates),
                "https://www.standardchartered.co.kr/np/kr/pl/se/SavingDetail.jsp?id=smartbox",
                note="; ".join(parts) + ". 스마트박스 금리는 매일 잔액의 50%(1백만원 이상일 때)에만 적용 → 실효금리는 대략 두 금리의 평균. 잔액 구간표가 아니라 t는 비움.",
                ap=ap, w=bool(ap), via=VIA_SEP.join(sorted({"1" if c == "영업점" else "2" for c in chan})),
                d=max(ymd(r.get("INT_EFFCTV_DT", "")) for r in sb))]


# ---------------------------------------------------------------- 지방은행
def kjb():
    # 금리 고시(입출금자유상품) 1회 + 상품별 상세 1회
    rate_url = "https://www.kjbank.com/ib20/mnu/ITRIRIF010300"
    s = fetch(rate_url)
    tables = {}
    for m in re.finditer(r'<div class="all-tables" id="(DEP\d+)".*?</table>', s, re.S):
        rows, last = [], None
        for tr in re.findall(r"<tr>(.*?)</tr>", m.group(0), re.S):
            cells = [text(c) for c in re.findall(r"<td[^>]*>(.*?)</td>", tr, re.S)]
            lab = next((c for c in cells if re.search(r"(이하|초과|미만|이상)", c)), None)
            r = next((c for c in cells if re.fullmatch(r"[\d.]+\s*%", c)), None)
            last = r or last
            if lab and last: rows.append(f"{lab} {last}")
        tables[m.group(1)] = "\n".join(rows)
    out = []
    for code, name in (("DEP20260327001", "매일이자Wa파킹통장"), ("DEP20231123001", "365파킹통장")):
        try:
            url = f"https://www.kjbank.com/ib20/mnu/FPMDPTR030100?INBN_GDS_NO={code}"
            x = text(fetch(url))
            hi = float(grab(r"최고 연\s*([\d.]+)\s*%", x))
            head = between(x, "최고 연", "가입기간", 200)
            capt = grab(r"(\d[\d,]*(?:\s*[억천]\s*\d[\d,]*)*\s*(?:억|천만|백만|만)원)\s*이하", head)
            t = tiers(tables.get(code, ""))
            t = t if len({r for _, r in t}) > 1 else []
            base = [float(v) for v in re.findall(r"([\d.]+)%", tables.get(code, ""))]
            lo = t[0][1] if t else (base[0] if base else float(grab(r"기본 연\s*([\d.]+)\s*%", x)))
            sw = between(x, "추가 우대금리", "이자지급시기", 300) if "추가 우대금리" in x else ""
            out.append(rec("광주은행", name, hi, lo, url, cap=int(amount(capt)) if capt else 0, t=t,
                           note=f"페이지 표기: 최고 연 {head[:120]}. 고시 기본금리: {tables.get(code, '').replace(chr(10), ', ')}",
                           sw=sw, tgt=grab(r"해지\s*:[^:]*?가입대상\s*(.*?)\s*상품유형", x, default=""),
                           via=via_of(grab(r"신규\s*:\s*(.*?)\s*해지", x, default=""))))
        except Exception as e:
            warn(f"광주은행 {name}", e)
    return out


def knb():
    url = ("https://www.knbank.co.kr/ib20/mnu/FPMREP020101000?ib20_wc=FPMDPT110LSTV00M%3AFPMDPT221DETV00M"
           "&FNC_PRD_NO=0000210210&FNC_PRD_DIS_CD=01")
    x = text(fetch(url))
    seg = between(x, "비고 약정금리", "우대금리", 300)
    t = seg_tiers(seg)
    hi = float(grab(r"연 최고\s*([\d.]+)\s*%", x))
    lo = t[0][1] if t else float(grab(r"([\d.]+)%", seg))
    capt = grab(r"최고금리 요약.*?(\d[\d,]*(?:\s*[억천]\s*\d[\d,]*)*\s*(?:억|천만|백만|만)원)\s*이하 금액", x)
    ev = between(x, "■ 이벤트 이율 안내", "■ 이 예금의 가입시", 600)
    name = grab(r"입출금통장\s*(BNK\s*파킹통장)", x, default="BNK 파킹통장")
    period = grab(r"판매기간\s*:\s*([\d.\s~]+)", x, default="")
    bm, bp = months(ev), t
    for m in re.finditer(r"\[이벤트[①-⑨]\].*?([\d.]+)%.*?대상금액\s*:\s*상품 잔액 중\s*(\d[\d,]*(?:\s*[억천]\s*\d[\d,]*)*\s*(?:억|천만|백만|만)원)\s*이하", ev):
        bp = plus(bp, float(m.group(1)), int(amount(m.group(2))))
    if not (bm and t and bp[0][1] == hi): raise ValueError(f"우대 기간·금액을 못 읽음 {bm} {bp}")
    return [rec("경남은행", name, hi, lo, url, cap=int(amount(capt)) if capt else 0, t=t,
                note=f"약정금리(우대 전): {tiers_str(t)}. 이벤트 우대는 가입일부터 {bm}개월. 판매기간 {period} (판매한도 소진 시 조기종료)",
                sw=ev, bm=bm, bp=bp, tgt=grab(r"가입대상\s*:\s*(.*?)\s*판매한도", x, default=""),
                via=via_of(grab(r"가입방법\s*:\s*(.*?)\s*해지방법", x, default="")),
                d=ymd(grab(r"금리조회일자\s*:\s*([\d\-]+)", x, default="")))]


def jb():
    # 예금금리안내(개인)>입출금자유예금 화면이 부르는 공개 조회(.jct) 1회 + 상품설명(.jct) 상품당 1회
    page = "https://www.jbbank.co.kr/intr_mndp_frdp.act"
    hdr = {"Referer": page, "X-Requested-With": "XMLHttpRequest"}

    def jct(name, body):
        return json.loads(fetch(f"https://www.jbbank.co.kr/{name}.jct",
                                data={"_JSON_": urllib.parse.quote(json.dumps(body))}, headers=hdr))

    today = kst_today().strftime("%Y%m%d")
    d = jct("28116511_01", {"PT_HEADER": {"pageindex": "1", "pagingInfo": [], "SKIP_CNT": "100"},
                            "IDVD_CORP_DIV_S2": "01", "GDS_KIND_S2": "01", "STA_S2": "00", "IQRY_DT_S8": today})
    grid = d.get("GRID") or []
    if not grid: raise ValueError("금리 조회 결과 없음")
    out = []
    for whol, name in (("10011002100490000", "씨드모아(소액우대) 통장"),
                       ("10011002100500000", "씨드모아(고액우대) 통장"),
                       ("10011002100510000", "씨드모아(카드우대) 통장")):
        try:
            rows = [r for r in grid if (r.get("GRP_NM_S100") or "").replace(" ", "") == name.replace(" ", "")]
            if not rows: raise ValueError("고시금리 행 없음")
            base = [float(r["RT_S4"]) for r in rows]
            lines = "\n".join(f"{r.get('AMT_SECT_S30') or '전 금액'} {r['RT_S4']}%" for r in rows)
            whole = any("경우" in (r.get("AMT_SECT_S30") or "") for r in rows)  # 잔액 전체에 붙는 금리(구간별 아님)
            t = [] if whole else tiers(lines)
            det = jct("EBCIB_GDSDT_I_R001", {"PT_HEADER": {}, "GDS_WHOL_CD": whol})
            x = text(det.get("GDS_DTL_VAL", ""))
            hi = float(grab(r"최고\s*연\s*([\d.]+)\s*%", x, default=max(base)))
            lo = t[0][1] if t else min(base)
            bm, ap = months(x), t or (tiers(re.sub(r"(미만|이상)일 경우", lambda m: "이하" if m.group(1) == "미만" else "초과", lines)) if whole else [[None, base[0]]])
            if not bm or not ap: raise ValueError("우대 기간이나 기본금리 구간을 못 읽음")
            out.append(rec("전북은행", name, hi, lo, page, bm=bm, bp=plus(ap, hi - max(base)), ap=ap, w=whole,
                           cap=t[0][0] if t and t[0][1] >= t[-1][1] else 0, t=t,
                           note=("기본금리: " + lines.replace("\n", ", ") +
                                 (" (잔액 전체에 해당 금리 적용)" if whole else "") +
                                 ". " + grab(r"(상품금리\s*:.*?세전\))", x, default="")),
                           sw=between(x, "우대조건 별 우대금리", "우대서비스", 300) or between(x, "우대조건", "우대서비스", 300),
                           tgt=grab(r"가입대상\s*(실명.*?)\s*예금과목", x, default=""),
                           via=via_of(grab(r"신규\s*:\s*(.*?)\s*전환", x, default="")), d=ymd(today)))
        except Exception as e:
            warn(f"전북은행 {name}", e)
    return out


def jeju():
    out = []
    for pid, name in (("SID_6778befa2d734940aa50a11927942330", "달리자 파킹통장"),
                      ("SID_af687f88b9e14aebb6cf98e3bb9fe5bb", "탐나는전 파킹통장")):
        try:
            url = f"https://www.jejubank.co.kr/hmpg/prdGdnc/sid/mndp.do?mode=detail&prdId={pid}"
            x = text(fetch(url))
            m = re.search(r"최고금리 연\s*([\d.]+)\s*%(?:\((\d[\d,]*(?:\s*[억천]\s*\d[\d,]*)*\s*(?:억|천만|백만|만)원)\s*이하)?", x)
            hi = float(m.group(1))
            seg = between(x, "입출금 기본금리 안내 구간 금리", "원금 또는", 400)
            seg = re.split(r"우대이자율|우대금리", seg)[0]
            t = seg_tiers(seg)
            lo = t[0][1] if t else float(grab(r"기본금리 연\s*([\d.]+)\s*%", x))
            sw = (between(x, "우대금리 아래", "유의사항", 600) or between(x, "우대이자율 금액 구간", "이자계산방법", 600))
            ev = grab(r"(이벤트 우대금리 대상 기간.*?)\s*유의사항", x, default="") or grab(r"(이벤트 기간\s*:.*?까지)", x, default="")
            ee, ap, cap = ended(ev), [], int(amount(m.group(2))) if m.group(2) else 0
            if ee:   # 이벤트가 끝났으면 이벤트 몫을 뺀 금리만 보여 준다
                if t:
                    q = re.search(r"우대금리\s*([\d.]+)%\s*제공 \(단, 매일 최종 예금잔액 중\s*(\d+\s*(?:억|천만|백만|만)원)", sw)
                    ap = plus(t, float(q.group(1)), int(amount(q.group(2))))
                else:
                    for row in re.finditer(r"(\d+)\s*(백만|천만|억)원\s*(이하|초과)((?:\s*(?:[\d.]+%|-)){3,5})", unicodedata.normalize("NFKC", sw).replace(" 백만", "백만").replace(" 천만", "천만").replace(" 억", "억")):
                        v = [0 if a == "-" else float(a[:-1]) for a in row.group(4).split()]
                        ap.append([int(amount(row.group(1) + row.group(2) + "원")) if row.group(3) == "이하" else None, round(v[-1] - v[-2], 3)])
                if not ap or ap[-1][0] is not None: raise ValueError(f"이벤트 뺀 금리를 못 읽음 {ap}")
                hi = max(r for _, r in ap); cap = next(c for c, r in ap if r == hi) or 0
            out.append(rec("제주은행", name, hi, lo, url, cap=cap, t=t, ap=ap, ee=ee,
                           note=f"기본금리 구간: {seg[:200]}. {ev}",
                           sw=sw, tgt=grab(r"가입대상\s*(.*?)\s*가입금액", x, default="")))
        except Exception as e:
            warn(f"제주은행 {name}", e)
    return out


# ---------------------------------------------------------------- 특수은행
def ibk():
    base = "https://mybank.ibk.co.kr/uib/jsp/guest/ntr/ntr70/ntr7010/"
    url = base + "PNTR701000_i2.jsp?lncd=01&grcd=11&tmcd=102&pdcd=0007"
    x = text(fetch(url))
    # 상세의 [금리보기] 버튼이 여는 이율표
    r = text(fetch(base + "PNTR701000_i3.jsp?prdc_cd=01111020007***********&prdc_nm=%EB%A8%B8%EB%8B%88%EB%B0%95%EC%8A%A4",
                   headers={"Referer": url}))
    m = re.search(r"약정이율\s*([\d,]+\s*(?:억|천만|백만|만)?원)\s*이하\s*([\d.]+)", r)
    lo = float(m.group(2)); cap = int(amount(m.group(1)))
    pref = float(grab(r"우대금리\s*연\s*([\d.]+)\s*%p", x, default=0))
    spec = float(grab(r"【특별우대금리】\s*:\s*연\s*([\d.]+)\s*%p", x, default=0))
    ee, bm = ended(x), months(x)
    if spec and not ee and not bm: raise ValueError("특별우대 기간을 못 읽음")
    now = 0 if ee else spec
    return [rec("IBK기업은행", "머니박스", lo + pref + now, lo, url, cap=cap, ee=ee if spec else "",
                bm=bm if now else 0, bp=[[None, round(lo + pref + now, 3)]] if now else [], ap=[[None, round(lo + pref, 3)]],
                note=f"약정이율 {m.group(1)} 이하 연 {lo:g}% (입금한도 {m.group(1)}). 우대 연 {pref:g}%p(연결계좌 급여·연금·카드/페이 실적) + 특별우대 연 {spec:g}%p(최초고객, 가입 후 6개월, 한도 소진 시 종료).",
                sw=between(x, "우대금리 연", "금리안내 기본이자율", 300),
                tgt=grab(r"가입대상\s*(.*?)\s*계약기간", x, default=""), via=via_of(grab(r"가입방법\s*(\S+)", x, default="")),
                d=ymd(grab(r"(\d{4}\.\d{2}\.\d{2})\.?\s*기준", r, default="")))]


# ---------------------------------------------------------------- 실행
def warn(who, e):
    print(f"[rate_bank] {who} 건너뜀: {type(e).__name__}: {str(e)[:150]}", file=sys.stderr)


# 토스뱅크(금리 API)·카카오뱅크는 robots.txt가 수집을 금지해 뺐다(2026-12-22)
BANKS = (("케이뱅크", kbank), ("SC제일은행", sc),
         ("광주은행", kjb), ("경남은행", knb), ("전북은행", jb), ("제주은행", jeju), ("IBK기업은행", ibk))


def collect() -> list:
    out = []
    for name, f in BANKS:
        try:
            out += f()
        except Exception as e:
            warn(name, e)
    return out


if __name__ == "__main__":
    print(json.dumps(collect(), ensure_ascii=False, indent=1))
