# -*- coding: utf-8 -*-
"""카드사 공식 이벤트 게시판 수집기 (진행 중 이벤트 전체 목록)

대상: KB국민, 삼성, 현대, 롯데, 우리, 하나(모바일웹), NH농협, BC바로(페이북)
- 각 카드사가 자기 이벤트 페이지에서 스스로 부르는 공개 목록만 읽는다. 로그인·차단 우회 없음.
- 신한은 목록 JSON이 robots.txt가 막아 둔 /mob/ 아래에 있어 읽지 않는다.
- 금액은 제목·요약 문구에서 그대로 찾은 것만 쓴다(못 찾으면 0). 대상(신규/기존)·분야는 제목 낱말로 나눈다.
- GitHub(src/card.py)와 맥미니(kr.py, 한국 회선) 양쪽에서 부른다. 표준 라이브러리만.

collect() -> list[dict]  {"co","title","sub","start","end","url","cat","tgt","amt"}
"""
import html as _html, http.cookiejar, json, re, sys, time, urllib.parse, urllib.request

UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
MUA = "Mozilla/5.0 (Linux; Android 14; SM-S918N) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Mobile Safari/537.36"
T = 15
BUDGET = [time.time() + 10**9]   # 전체 시간 상한(GitHub 빌드 20분 제한 때문에 card.py가 줄여 씀)


def _op(ua=UA):
    o = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
    o.addheaders = [("User-Agent", ua)]
    return o


def _rd(o, url, data=None, headers=None, enc="utf-8"):
    if isinstance(data, dict): data = urllib.parse.urlencode(data).encode()
    elif isinstance(data, str): data = data.encode()
    with o.open(urllib.request.Request(url, data=data, headers=headers or {}), timeout=T) as r:
        return r.read().decode(enc, "ignore")


def _clean(s):
    s = re.sub(r"<br\s*/?>", " / ", s or "", flags=re.I)
    s = _html.unescape(_html.unescape(re.sub(r"<[^>]+>", "", s)))
    return re.sub(r"\s+", " ", s.replace("\r", " ").replace("\n", " / ")).strip(" /")


def _ymd(s):
    m = re.search(r"(\d{4})\s*[.\-/년]?\s*(\d{1,2})\s*[.\-/월]?\s*(\d{1,2})", s or "")
    return f"{m.group(1)}-{int(m.group(2)):02d}-{int(m.group(3)):02d}" if m else ""


def _span(s):
    """'2026.12.1 ~ 12.25' 같은 기간 → (시작, 끝). 끝에 연도가 없으면 시작 연도"""
    a, _, b = (s or "").partition("~")
    st = _ymd(a)
    if re.search(r"\d{4}", b): return st, _ymd(b)
    m = re.search(r"(\d{1,2})\s*[.\-/월]\s*(\d{1,2})", b)
    if not (m and st): return st, ""
    y = int(st[:4]) + (1 if (int(m.group(1)), int(m.group(2))) < (int(st[5:7]), int(st[8:10])) else 0)
    return st, f"{y}-{int(m.group(1)):02d}-{int(m.group(2)):02d}"


def _d8(s):
    s = re.sub(r"\D", "", s or "")
    return f"{s[:4]}-{s[4:6]}-{s[6:8]}" if len(s) >= 8 else ""


# ---- 분류 (제목·요약 낱말 기준. 상세 본문은 공식 페이지에서 확인)
NEW = re.compile(r"신규\s*(?:발급|회원|고객|손님|가입\s*고객)|신규\s*하면|신규발급|첫\s*발급|최초\s*발급|첫\s*만남|발급\s*(?:시|후|하고|하면|만\s*해도)|발급\s*이벤트|체크\s*신규|연회비\s*(?:100|캐시백|전액|지원|상당)")
DORM = re.compile(r"한번\s*써\s*보세요|오랜만|다시\s*(?:만나|돌아|이용)|휴면|그동안\s*안\s*쓰")
CATS = [("금융·보험", r"리볼빙|일부결제금액이월|카드론|대출|할부금융|보험|오토|신차|중고차|K\s*Car|구매는|다이렉트|리스|렌탈|저축은행|증권|투자|햇살론|상조|Audi|자동차\s*구매"),
        ("무이자 할부", r"무이자|할부\s*(?:혜택|안내)|분할납부"),
        ("해외·여행", r"해외|여행|항공|면세|트래블|유니온페이|Visa|VISA|비자|마스터|Master|JPY|중국|일본|베트남|마카오|호텔|리조트|투어|타오바오|Grab|아멕스|AMEX|마일"),
        ("생활요금·구독", r"자동납부|정기\s*결제|구독|통신|요금|관리비|결제계좌|세금|국세|지방세|아파트|4대보험|학원"),
        ("쇼핑·생활", r"쇼핑|마트|백화점|쿠팡|G마켓|컬리|배달|편의점|커피|아울렛|홈쇼핑|이마트|트레이더스|올리브영|다이소|CU|GS25|요기요|스타벅스|메가|주유"),
        ("문화·레저", r"롯데월드|에버랜드|서울랜드|공연|영화|골프|CC|스파|워터파크|야구|배구|베어스|콘서트|오케스트라|뮤지컬|전시"),
        ("응모·챌린지", r"응모|챌린지|출석|미션|룰렛|랜덤|경품|추첨|퀴즈|트리")]
MONEY = re.compile(r"(\d{1,3}(?:,\d{3})+|\d+(?:\.\d+)?)\s*(만|천)?\s*(?:원|(?:네이버페이|Npay|N페이|면세)?\s*포인트|P\b|하나머니|머니|마이신한포인트|M포인트|L\.?POINT|엘포인트)")


def _amt(s):
    """받는 쪽 금액 중 가장 큰 것(만원 단위). '이상·이하·당'처럼 조건 금액은 뺀다. 할인율·'상당'도 금액으로 본다."""
    best = 0.0
    s = re.sub(r"(\d+)\s*만\s*(\d)\s*천\s*원", r"\1.\2만원", s)   # '13만 6천원' → 13.6만원
    for m in MONEY.finditer(s):
        after = s[m.end():m.end() + 6]
        if re.match(r"\s*(?:이상|이하|미만|초과|결제\s*시|이용\s*시|당|씩\s*결제|부터)", after): continue
        before = s[max(0, m.start() - 4):m.start()]
        if re.search(r"월\s*$", before) and "최대" not in before: pass
        v = float(m.group(1).replace(",", ""))
        v = v if m.group(2) == "만" else v / 10 if m.group(2) == "천" else v / 10000
        if v > best: best = v
    return round(best, 2)


def _rec(co, title, sub, start, end, url):
    t = _clean(title); sb = _clean(sub)
    if sb == t: sb = ""
    s = t + " " + sb
    cat = next((nm for nm, p in CATS if re.search(p, s)), "기타")
    tgt = "신규" if NEW.search(s) and cat != "금융·보험" else "휴면" if DORM.search(s) else "기존"
    return {"co": co, "title": t[:90], "sub": sb[:140], "start": start, "end": end, "url": url, "cat": cat, "tgt": tgt, "amt": _amt(s)}


# ---- 카드사별 목록
def kb():
    out = []
    for p in range(1, 30):
        s = _rd(_op(), "https://card.kbcard.com/BON/DVIEW/HBBMCXCRVNEC0001?isAjax=Y&isNoFrame=Y",
                {"pageCount": p, "카드이벤트구분": "", "이벤트혜택구분": "ALL", "prevUrl": "HBBMCXCRVNEC0001"})
        rows = 0
        for m in re.finditer(r"goDetail\('(\d+)'.*?</li>", s, re.S):
            b = re.sub(r"<!--.*?-->", "", m.group(0), flags=re.S)
            subj = re.search(r'class="subject">(.*?)</span>', b, re.S); dt = re.search(r'class="date">(.*?)<', b)
            if not subj: continue
            a, e = _span(dt.group(1) if dt else "")
            tt = re.sub(r"<br\s*/?>", " / ", subj.group(1)).split(" / ", 1)
            out.append(_rec("KB국민카드", " ".join(tt), "", a, e, "https://card.kbcard.com/BON/DVIEW/HBBMCXCRVNEC0001?mainCC=a&eventNum=" + m.group(1)))
            rows += 1
        if not rows: break
        time.sleep(0.4)
    return out


def samsung():
    out = []
    for p in range(0, 20):
        body = {"cmpId": "M171028654", "query": "", "cmpCtgId": "100", "pgeNo": p, "enddtAdvtYn": 0, "onGoing": "1",
                "common": {"scrnId": "UHPPBE1401M0", "stdEtxtCrtSysNm": "P1234567", "stdEtxtSn": "12000000000001", "stdEtxtPrgDvNo": 0, "stdEtxtPrgNo": 0, "usid": "USERID0"}}
        d = json.loads(_rd(_op(), "https://www.samsungcard.com/frontservice/SHPPBE1401S02", json.dumps(body),
                           {"Content-Type": "application/json; charset=UTF-8", "Referer": "https://www.samsungcard.com/personal/event/ing/UHPPBE1401M0.jsp"}))
        L = d.get("listPeiHPPPrgEvnInqrDVO") or []
        if not L: break
        for e in L:
            out.append(_rec("삼성카드", e.get("cmpTitNm", ""), "", _d8(e.get("cmsCmpStrtdt")), _d8(e.get("cmsCmpEnddt")),
                            "https://www.samsungcard.com/personal/event/ing/UHPPBE1403M0.jsp?cms_id=" + str(e.get("cmsId"))))
        time.sleep(0.4)
    return out


def hyundai():
    o = _op(); base = "https://www.hyundaicard.com/cpb/ev/"
    s = _rd(o, base + "CPBEV0101_01.hc")
    out, seen = [], set()
    for code, tit, dt in re.findall(r'bnftWebEvntCd=(\w+)[^"]*">.*?class="txt_title">(.*?)</span>\s*<span class="txt_date">(.*?)</span>', s, re.S):
        if code in seen: continue
        seen.add(code); a, e = _span(dt)
        out.append(_rec("현대카드", tit, "", a, e, base + "CPBEV0101_06.hc?bnftWebEvntCd=" + code))
    tot = int((re.search(r"totCount\D{0,10}(\d+)", s) or [0, len(out)])[1])
    rnum, idx = 56, 29
    while len(seen) < tot and idx < 400:
        d = json.loads(_rd(o, base + "apiCPBEV0101_05s.hc", {"rnum": rnum, "index": idx, "searchWord": "", "evntCtgrVl": ""},
                           {"X-Requested-With": "XMLHttpRequest", "Referer": base + "CPBEV0101_01.hc", "Origin": "https://www.hyundaicard.com"}))
        L = (d.get("bdy") or {}).get("eventList") or []
        if not L: break
        for e in L:
            c = e.get("bnftWebEvntCd")
            if not c or c in seen: continue
            seen.add(c)
            out.append(_rec("현대카드", e.get("bnftEvntNm", ""), "", _ymd(e.get("srtDttm")), _ymd(e.get("endDttm")), base + "CPBEV0101_06.hc?bnftWebEvntCd=" + c))
        rnum += 28; idx += 28; time.sleep(0.4)
    return out


def lotte():
    o = _op(); base = "https://www.lottecard.co.kr/app/"
    _rd(o, base + "LPBNFDA_V100.lc")
    out = []
    for p in range(1, 15):
        s = _rd(o, base + "LPBNFDA_A100.lc", dict(pageNo=p, bigTabGubun=2, tabGubun=9999, evnBultSeq="", finishYn="N", sort="EVN_BULT_SDT", evnTc="", evnCtgSeq=9999),
                {"X-Requested-With": "XMLHttpRequest", "Referer": base + "LPBNFDA_V100.lc"})
        j = json.loads(s[s.find("{"):])
        for seq, tit, dt in re.findall(r"tlfLoad\('\d+','click','(\d+)'.*?<b>(.*?)</b>\s*<span class=\"date\">(.*?)</span>", j.get("Content", ""), re.S):
            a, e = _span(dt)
            out.append(_rec("롯데카드", tit, "", a, e, base + "LPBNFDA_V300.lc?evnBultSeq=" + seq))
        if p >= int((j.get("Param") or {}).get("totalPage") or 1): break
        time.sleep(0.4)
    return out


def woori():
    o = _op(); base = "https://pc.wooricard.com/dcpc/yh1/bnf/bnf02/prgevnt/"
    _rd(o, base + "H1BNF202S00.do")
    out = []
    for p in range(1, 6):
        d = json.loads(_rd(o, base + "getPrgEvntList.pwkjson",
                           json.dumps({"bnf02PrgEvntVo": {"evntCtgrNo": "", "searchKwrd": "", "sortOrd": "1", "pageIndex": p, "pageSize": 100, "evntItgCfcd": ""}}),
                           {"Content-Type": "application/json", "Proworks-Body": "Y", "X-Requested-With": "XMLHttpRequest", "Referer": base + "H1BNF202S00.do"}))
        L = d.get("prgEvntList") or []
        for e in L:
            out.append(_rec("우리카드", e.get("cardEvntNm", ""), e.get("evntSumTxt", ""), _ymd(e.get("evntSdt")), _ymd(e.get("evntEdt")),
                            base + "movePrgEvntDtl.do?evntSrno=" + str(e.get("evntSrno"))))
        if len(L) < 100: break
    return out


def hana():
    o = _op(MUA); base = "https://m.hanacard.co.kr/"
    _rd(o, base + "MKEVT1000M.web", enc="euc-kr")
    out = []
    for p in range(1, 12):
        d = json.loads(_rd(o, base + "MKEVT1000M.ajax", {"page": p, "schTxt": "", "evnCate": ""},
                           {"X-Requested-With": "XMLHttpRequest", "X-Ajax-Error-Accept": "application/json", "Referer": base + "MKEVT1000M.web",
                            "Content-Type": "application/x-www-form-urlencoded;charset=euc-kr"}, enc="euc-kr"))
        m = (d.get("DATA") or {}).get("eventListMap") or {}   # CODE가 오류여도 list가 있으면 정상
        for e in m.get("list") or []:
            out.append(_rec("하나카드", e.get("EVN_TIT_NM", ""), e.get("ITG_APP_EVN_MC_NM") or "", _ymd(e.get("EVN_SDT")), _ymd(e.get("EVN_EDT")),
                            base + "MKEVT1010M.web?EVN_SEQ=" + str(e.get("EVN_SEQ"))))
        if not m.get("list") or p >= int(m.get("totalPage") or 1): break
        time.sleep(0.4)
    return out


def nh():
    o = _op(); base = "https://card.nonghyup.com/servlet/"
    _rd(o, base + "IpCo0001M.act")
    out = []
    for p in range(1, 15):
        s = _rd(o, base + "IpCb2001R.act", dict(pageNum=p, pageSize=12, ORDER_CONDITION="", DTL_CNM="", DTL_CNM_DT="", SEARCH_TEXT=""),
                {"Referer": base + "IPCB010501.menu"})
        rows = 0
        for m in re.finditer(r"goEvtDtail\('(\d+)'\s*,\s*'(\w*)'\).*?</li>", s, re.S):
            parts = [x for x in (re.sub(r"\s+", " ", _html.unescape(y)).strip() for y in re.split(r"<[^>]+>", m.group(0))) if x and not x.startswith("goEvt")]
            end = next((_ymd(x) for x in parts if re.search(r"\d{4}\.\d{2}\.\d{2}\s*까지", x)), "")
            # [분류, 제목, '기간 :', '…까지', D-n, …]
            tit = parts[1] if len(parts) > 1 else parts[0]
            out.append(_rec("NH농협카드", tit, parts[0] if parts else "", "", end,
                            "https://card.nonghyup.com/servlet/IPCB010501.menu?EVT_CRT_SQNO=" + m.group(1)))
            rows += 1
        if not rows: break
        time.sleep(0.4)
    return out


def bc():
    o = _op(); base = "https://web.paybooc.co.kr/web/evnt/"
    _rd(o, base + "main")
    out, seen = [], set()
    for p in range(1, 6):
        d = json.loads(_rd(o, base + f"lst-evnt-data?reqType=more&inqrDv=ING&pgeNo={p}&evntMrktTypCd=&ordering=", None,
                           {"X-Requested-With": "XMLHttpRequest", "Accept": "application/json", "Referer": base + "main"}))
        L = (d.get("data") or {}).get("evntInqrList") or []
        new = 0
        for e in L:
            no = e.get("pybcUnifEvntNo")
            if not no or no in seen: continue
            seen.add(no); new += 1
            n = [e.get(k) or "" for k in ("pybcUnifEvntNm1", "pybcUnifEvntNm2", "pybcUnifEvntNm3")]
            out.append(_rec("BC 바로카드", " ".join(n[1:]), n[0], _d8(e.get("evntBltnStrtDtm")), _d8(e.get("evntBltnEndDtm")),
                            base + f"evnt-dts?pybcUnifEvntNo={no}&evntMrktTypCd={e.get('evntMrktTypCd') or ''}"))
        if not new: break
        time.sleep(0.4)
    return out


# ---- 상세 본문 (대상·조건 판정용). 카드사별로 공개 상세 페이지/그 페이지가 부르는 본문 요청
def _txt(h):
    t = re.sub(r"(?is)<script.*?</script>|<style.*?</style>|<!--.*?-->", "", h or "")
    t = re.sub(r'(?i)<img[^>]*alt="([^"]{6,})"[^>]*>', r"\n\1\n", t)   # 이미지로만 안내한 곳(NH 등)은 alt 문구
    t = _html.unescape(t) if "&lt;" in t else t   # 우리카드: 본문 HTML이 한 번 더 이스케이프돼 옴
    t = re.sub(r"(?i)<br\s*/?>|</(p|li|tr|div|h\d|dt|dd|span|strong)>", "\n", t); t = _html.unescape(re.sub(r"<[^>]+>", " ", t))
    t = re.sub(r"[ \t\xa0]+", " ", t)
    return re.sub(r"\n\s*\n+", "\n", t).strip()


# ---- 이미지로만 안내한 본문(NH 등) 글자 인식: 맥미니(macOS Vision)에서만. 이벤트당 한 번 읽고 dtl=2로 캐시
_OCR_SRC = r"""
import Foundation
import Vision
import AppKit
for path in CommandLine.arguments.dropFirst() {
    guard let img = NSImage(contentsOfFile: path), let cg = img.cgImage(forProposedRect: nil, context: nil, hints: nil) else { continue }
    let req = VNRecognizeTextRequest()
    req.recognitionLevel = .accurate
    req.recognitionLanguages = ["ko-KR", "en-US"]
    req.usesLanguageCorrection = true
    try? VNImageRequestHandler(cgImage: cg, options: [:]).perform([req])
    for o in (req.results ?? []) { if let t = o.topCandidates(1).first { print(t.string) } }
}
"""
NEED_OCR = [False]
OCR_LEFT = [8]   # 실행당 OCR할 이벤트 수 상한(이미지당 10~20초)


def _ocr(o, urls):
    import os, subprocess, tempfile, shutil
    if os.environ.get("GITHUB_ACTIONS") or sys.platform != "darwin" or not urls or OCR_LEFT[0] <= 0 or time.time() > BUDGET[0] - 120:
        return ""
    d = os.path.expanduser("~/Library/Application Support/sunset-kr")
    exe = os.path.join(d, "ocr")
    if not os.path.exists(exe):
        if not shutil.which("swiftc"): return ""
        src = os.path.join(tempfile.gettempdir(), "sunset_ocr.swift"); open(src, "w").write(_OCR_SRC)
        os.makedirs(d, exist_ok=True)
        if subprocess.run(["swiftc", "-O", "-o", exe, src], capture_output=True, timeout=300).returncode: return ""
    OCR_LEFT[0] -= 1
    with tempfile.TemporaryDirectory() as td:
        paths = []
        for i, u in enumerate(urls):
            p = os.path.join(td, "%d.png" % i)
            try:
                with o.open(urllib.request.Request(u, headers={"User-Agent": UA}), timeout=T) as r: open(p, "wb").write(r.read())
                paths.append(p)
            except Exception: pass
        if not paths: return ""
        r = subprocess.run([exe] + paths, capture_output=True, text=True, timeout=240)
        return r.stdout.strip()


def detail(x):
    co, u = x["co"], x["url"]
    q = dict(urllib.parse.parse_qsl(urllib.parse.urlparse(u).query))
    o = _op(MUA if co == "하나카드" else UA)
    if co == "KB국민카드":
        h = _rd(o, u); i = h.find('id="main_contents"'); return _txt(h[i:] if i >= 0 else h)
    if co == "삼성카드":
        cm = {"scrnId": "UHPPBE1403M0", "stdEtxtCrtSysNm": "P1234567", "stdEtxtSn": "12000000000002", "stdEtxtPrgDvNo": 0, "stdEtxtPrgNo": 0, "usid": "USERID0"}
        d = json.loads(_rd(o, "https://www.samsungcard.com/frontservice/SHPPBE1403S00", json.dumps({"cmsId": q["cms_id"], "chnlExpsrTeryId": "HPP_UHPPBE1403M0_001", "common": cm}),
                           {"Content-Type": "application/json; charset=UTF-8", "Referer": u}))
        path = (d.get("hPPPrgEvnDtlInqrDVO") or {}).get("cmpDtlCnUrl")
        return _txt(_rd(o, "https://static11.samsungcard.com" + path)) if path else ""
    if co in ("현대카드", "롯데카드"):
        h = _rd(o, u); i = h.find("이벤트 상세"); t = _txt(h[i:] if i >= 0 else h)
        j = t.find("준법감시인"); k = t.find("\n", j) if j >= 0 else -1
        return t[:k] if k > 0 else t   # 그 뒤는 다른 이벤트 목록
    if co == "우리카드":
        base = "https://pc.wooricard.com/dcpc/yh1/bnf/bnf02/prgevnt/"
        _rd(o, base + "H1BNF202S00.do")
        d = json.loads(_rd(o, base + "getPrgEvntDtl.pwkjson", json.dumps({"bnf02PrgEvntVo": {"evntSrno": q["evntSrno"]}}),
                           {"Content-Type": "application/json; charset=UTF-8", "Proworks-Body": "Y", "X-Requested-With": "XMLHttpRequest", "Referer": base + "H1BNF202S01.do"}))
        L = d.get("prgEvntDtl") or [{}]
        return _txt(L[0].get("pcCmsCntnts") or "")
    if co == "하나카드":
        return _txt(_rd(o, u, enc="euc-kr"))
    if co == "NH농협카드":
        _rd(o, "https://card.nonghyup.com/servlet/IpCo0001M.act")
        h = _rd(o, "https://card.nonghyup.com/servlet/IpCb2002R.act", {"EVT_CRT_SQNO": q["EVT_CRT_SQNO"], "OBJ_DSC": "A", "menu_id": "IPCB010501"},
                {"Referer": "https://card.nonghyup.com/servlet/IPCB010501.menu"})
        t = _txt(h)
        imgs = [m.group(2) for m in re.finditer(r'<img\s+alt="([^"]*)"\s+src="(/images/IP/cc/event/\d+_promotion[^"]*)"', h) if m.group(1) not in ("카드상세보기", "응모하기")]
        own = [u for u in imgs if re.search(r"/%s_promotion" % q["EVT_CRT_SQNO"], u)] or imgs   # 이 이벤트 전용 이미지 우선(카드 소개 이미지는 재사용됨)
        if own and not re.search(r"이상\s*(?:이용|결제|사용)", t):   # 본문에 조건 문장이 없으면 이미지 안내
            ot = _ocr(o, ["https://card.nonghyup.com" + u for u in own[:4]])
            if not ot: NEED_OCR[0] = True   # GitHub 등 OCR 못 하는 곳: 다 읽은 걸로 표시하지 않아 맥미니가 다시 읽게
            t = ot + "\n" + t   # 판정은 앞부분(head)을 보므로 앞에 붙인다
        return t
    if co == "BC 바로카드":
        h = _rd(o, u); i = h.find("eventData")
        if i < 0: return _txt(h)
        d = json.JSONDecoder().raw_decode(h[h.find("{", i):])[0]; parts = []
        if d.get("hwtScrtUrlAddr"):   # 2026-12: 신규 발급 이벤트 본문은 CDN 정적 HTML(eventDetailsGroup 비어 있음)
            try:
                t = _txt(_rd(o, d["hwtScrtUrlAddr"]))
                if len(t) > 200: return t
            except Exception: pass
        for g in d.get("eventDetailsGroupBaseDtoList") or []:
            parts.append(g.get("evntDtGrpNm") or "")
            parts += [c.get("cntnDtCtnt") or "" for c in g.get("eventDetailGroupContentDtoList") or []]
        parts.append(((d.get("eventNoticeDto") or {}).get("ntceMainDtCtnt")) or "")
        return _txt("\n".join(parts))
    return ""


# 본문에 '처음 발급하는 사람만'이라는 문장이 있으면 신규, 오래 안 쓴 보유 회원 대상이면 휴면
NEWB = re.compile(r"신규\s*(?:회원|고객|손님|신청|발급\s*(?:회원|고객|손님|건))|최초\s*(?:발급|가입|신규)|첫\s*발급|(?:카드|신용카드)를?\s*(?:보유하지|소지하지)\s*않|미\s*(?:보유|소지)\s*(?:고객|회원|손님)|탈회\s*후\s*\d+\s*개월|재가입|신규\s*(?:발급|가입)\s*(?:후|시|하고|하신|한)")
DORMB = re.compile(r"(?:직전|최근|이벤트\s*전)\s*\d+\s*개월[^\n]{0,90}?(?:이용|결제|사용)\s*(?:이력|실적|금액|내역)[^\n]{0,30}?(?:없|0원)|한번\s*써\s*보세요")
BENL = re.compile(r"캐시백|청구\s*할인|결제일\s*할인|즉시\s*할인|적립|증정|드려|드립|지급|포인트|머니|쿠폰|상품권|할인")


CONDL = re.compile(r"이력|내역이|무실적|탈회|탈퇴|해지|제외|동의|응모|보유|재가입|최초|직전|온라인 채널|받은\s*(?:경우|회원|고객)|12개월")


def newcard(x):
    """신규 발급 캐시백 비교(card.py)에 쓰일 만한 것 — 참여 조건 원문이 있어야 내 카드 기록으로 판정할 수 있다"""
    return x.get("tgt") in ("신규", "휴면") and (x.get("amt") or 0) >= 5 and 1 <= (x.get("spend") or 0) <= 100


def judge(x, t):
    """상세 본문 t로 대상(신규/휴면/기존)·응모 여부·이용 조건·혜택 줄을 채운다(원문 문장 그대로)"""
    if not t: return x
    head = re.sub(r"[ \t]*\n[ \t]*", " ", t[:6000])   # 줄바꿈(이미지 글자 인식 포함)으로 끊긴 문장을 이어 붙여 판정
    if NEWB.search(head) and not re.search(r"(?:기존|보유)\s*회원\s*(?:및|도|포함|누구나)|신규\s*(?:및|·|/)\s*기존", head): x["tgt"] = "신규"
    elif DORMB.search(head): x["tgt"] = "휴면"
    ben = []
    for line in t.split("\n"):
        line = line.strip(" -·ㆍ•※*")
        if 8 <= len(line) <= 120 and MONEY.search(line) and BENL.search(line) and line not in ben and not re.search(r"연회비\s*[:：]|국내\s*전용|해외\s*겸용", line):
            ben.append(line)
        if len(ben) >= 4: break
    x["ben"] = " / ".join(ben)[:300]
    head = re.sub(r"(\d)\s*만\s*원\s*/\s*(?=\d)", r"\1/", head)   # '30만원/300만원 이상' → '30/300만원 이상'(첫 단계)
    pat = r"(\d+(?:[.,]\d+)?)(?:/[\d,./]+)?\s*(만|천)?\s*원\s*이상\s*(?:\S{0,6}\s*)?(?:이용|결제|사용|구매)"   # '100/300/500만원 이상'이면 첫 단계
    m = re.search(r"혜택\s*1\s*\]?\s*" + pat, head) or next((k for k in re.finditer(pat, head)
                                                          if not re.search(r"전월\s*(?:이용\s*)?(?:금액|실적)?\s*$", head[max(0, k.start() - 12):k.start()])), None)   # 카드 소개의 '전월 실적 30만원 이상'은 건너뜀
    if m:
        v = float(m.group(1).replace(",", "")); x["spend"] = round(v if m.group(2) == "만" else v / 10 if m.group(2) == "천" else v / 10000, 2)
    x["apply"] = bool(re.search(r"응모\s*(?:필수|하기|버튼|후|하신|해야|한\s*고객|대상)|이벤트\s*응모|참여\s*신청", head))
    x["dtl"] = 2   # 2: 혜택1 기본금액·단계 조건 파싱(2026-12) 반영본. 1이면 다시 읽는다
    # 제목이 'N만원 상당 혜택'(연간 할인까지 더한 광고 금액)이면 본문의 캐시백 최대 금액을 쓴다
    # '최대 108만원 혜택'처럼 해외·리볼빙까지 더한 금액이면 본문 '혜택1'의 기본 금액(청구할인·캐시백)을 쓴다
    m1 = re.search(r"혜택\s*1\s*\]?\s*(?:\n\s*|[^\n]{0,30}?이상\s*이용\s*시\s*)(\d+(?:\.\d+)?)\s*만\s*원\s*(?:청구\s*할인|캐시백|결제일\s*할인)", t)
    if m1 and 0 < float(m1.group(1)) < (x.get("amt") or 0):
        x["adv"], x["amt"] = x["amt"], float(m1.group(1))
    elif "상당" in x["title"]:
        c = max([float(v) for l in ben for v in re.findall(r"최대\s*(\d+(?:\.\d+)?)\s*만\s*원?\s*캐시백", l)] or [0]) \
            or max([float(v) for l in ben for v in re.findall(r"(\d+(?:\.\d+)?)\s*만\s*원?\s*캐시백", l)] or [0])
        if c: x["adv"], x["amt"] = x["amt"], c
    if newcard(x):
        x["cond"] = "\n".join(dict.fromkeys(l.strip()[:300] for l in t.split("\n") if CONDL.search(l) and len(l.strip()) > 7))[:5000]
    return x


def worth(x):
    """상세를 읽어 볼 만한 것: 돈이 걸렸거나 대상 판단이 필요한 것(무이자·대출·보험 안내는 뺌)"""
    return x["cat"] not in ("무이자 할부", "금융·보험") and bool(x["amt"] > 0 or x["tgt"] != "기존" or re.search(r"캐시백|할인|적립|포인트|머니|증정|드려|쿠폰", x["title"] + x["sub"]))


def enrich(L, known=None, cap=150):
    """known: 이전에 상세를 읽은 결과(url→항목). 새로 생긴 것만 cap개까지 읽는다"""
    known = known or {}; n = 0
    for x in L:
        k = known.get(x["url"])
        if x.get("dtl"):   # 맥미니가 이미 읽어 온 것
            if newcard(x) and not x.get("cond") and k and k.get("cond"): x["cond"] = k["cond"]
            continue
        if k and k.get("dtl") == 2 and (k.get("cond") or not newcard(k) or n >= cap):   # 조건 원문이 빠진 신규 발급 행사는 다시 읽는다
            for f in ("tgt", "ben", "spend", "apply", "dtl", "adv", "cond"):
                if f in k: x[f] = k[f]
            if k.get("adv") or (not x["amt"] and k.get("amt")): x["amt"] = k["amt"]
            continue
        if n >= cap or not worth(x) or time.time() > BUDGET[0]: continue
        n += 1
        try:
            NEED_OCR[0] = False; judge(x, detail(x))
            if NEED_OCR[0] and x.get("dtl"): x["dtl"] = 1
            if not x.get("dtl"): raise ValueError("본문 없음")
        except Exception as e:
            print(f"[ev_card] 상세 {x['co']} {x['url'][-30:]}: {type(e).__name__}: {str(e)[:80]}", file=sys.stderr)
            if k and k.get("dtl"):
                for f in ("tgt", "ben", "spend", "apply", "dtl", "adv", "amt", "cond"):
                    if f in k: x[f] = k[f]
        time.sleep(0.3)
    return L


SRC = [("KB국민카드", kb), ("삼성카드", samsung), ("현대카드", hyundai), ("롯데카드", lotte), ("우리카드", woori),
       ("하나카드", hana), ("NH농협카드", nh), ("BC 바로카드", bc)]


def collect():
    today = time.strftime("%Y-%m-%d", time.gmtime(time.time() + 9 * 3600))
    out = []
    for nm, f in SRC:
        if time.time() > BUDGET[0]:
            print(f"[ev_card] {nm} 건너뜀: 시간 상한", file=sys.stderr); continue
        try:
            v = [x for x in f() if not x["end"] or x["end"] >= today]
            if not v: raise ValueError("0개")
            out += v
        except Exception as e:
            print(f"[ev_card] {nm} 건너뜀: {type(e).__name__}: {str(e)[:120]}", file=sys.stderr)
    import os
    if not os.environ.get("GITHUB_ACTIONS"):   # 맥미니(kr.py): 사이트에 이미 있는 상세는 다시 쓰고 새로 생긴 것만 읽는다
        try:
            with urllib.request.urlopen(urllib.request.Request("https://sunset-note.github.io/card.json?t=%d" % time.time(), headers={"User-Agent": UA}), timeout=T) as r:
                known = {x["url"]: x for x in json.loads(r.read()).get("cev") or []}
        except Exception: known = {}
        enrich(out, known, cap=200)
    return out


if __name__ == "__main__":
    r = collect()
    if "-d" in sys.argv: enrich(r, cap=int(sys.argv[sys.argv.index("-d") + 1]))
    from collections import Counter
    print(len(r), Counter(x["co"] for x in r), Counter(x["tgt"] for x in r), Counter(x["cat"] for x in r))
    if len(sys.argv) > 1 and sys.argv[1] != "-d": json.dump(r, open(sys.argv[1], "w"), ensure_ascii=False, indent=0)
