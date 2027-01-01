# 증권사 CMA 수익률 수집 (금리 비교 탭용). 표준 라이브러리만 사용.
# 각 증권사 '공식' 페이지 또는 그 페이지가 부르는 공개 JSON/스크립트만 읽는다(로그인·우회 없음).
# 증권사마다 함수 하나, 각자 try/except: 한 곳이 깨져도 나머지는 계속, stderr에 한 줄 경고.
# 회당 요청 수: 증권사별 1회(+실패 시 재시도 1회).
#
# 레코드: {"k":"cma","co":증권사,"n":상품명,"type":RP|발행어음|MMW|MMF|종금형,
#          "r":최고(우대 포함)%, "cond":조건, "base":우대 없는 %, "d":기준일 YYYY-MM-DD 또는 '',
#          "url":공식 페이지, "prot":예금자보호(종금형만 true)}
#
# 못 하는 곳(2026-12 확인): NH투자증권(공개 페이지에 수익률 수치 없음), 메리츠(수익률 XHR이 봇 차단 JS 응답),
# 토스증권·카카오페이증권(CMA 상품/공식 수익률 페이지 없음). 삼성증권은 홈페이지 점검시간
# (매일 20:00~07:30 KST, 휴일 전일)엔 안내 페이지로 넘어가므로 그때는 경고만 남기고 건너뛴다.
import html, json, re, sys, time, urllib.parse, urllib.request


import http.client as _hc, urllib.request as _ur


class _KeepConn(_hc.HTTPSConnection):
    def request(self, method, url, body=None, headers={}, **kw):
        super().request(method, url, body, {k: v for k, v in headers.items() if k.lower() != "connection"}, **kw)


class _Keep(_ur.HTTPSHandler):
    """미래에셋 서버는 'Connection: close'로 부르면 페이지를 중간중간 빼먹고 절반만 보낸다 → 그 헤더 없이 부른다(다른 곳은 그대로)"""
    def https_open(self, req):
        return self.do_open(_KeepConn, req, context=self._context) if (req.host or "").split(":")[0].endswith("miraeasset.com") else super().https_open(req)


_ur.install_opener(_ur.build_opener(_Keep))

UA = "Mozilla/5.0"
TIMEOUT = 25
LO, HI = 0.5, 8.0  # 상식 범위(연 %)


import ssl
# 오래된 TLS 재협상을 쓰는 서버(우리투자증권)도 열리게: OpenSSL 3 기본값이 막는 호환 옵션만 켠다
_CTX = ssl.create_default_context()
_CTX.options |= getattr(ssl, "OP_LEGACY_SERVER_CONNECT", 0x4)
_OP = _ur.build_opener(_Keep(context=_CTX))

def _get(url, data=None, headers=None, enc=None, want_url=False):
    """GET(또는 data 있으면 POST). 재시도 1회. 문자열(또는 (문자열, 최종URL)) 반환."""
    h = {"User-Agent": UA}
    h.update(headers or {})
    body = None
    if data is not None:
        body = data if isinstance(data, bytes) else urllib.parse.urlencode(data).encode()
    err = None
    for i in range(2):
        try:
            req = urllib.request.Request(url, data=body, headers=h)
            with _OP.open(req, timeout=TIMEOUT) as r:
                raw, final = r.read(), r.geturl()
                cs = r.headers.get_content_charset()
            txt = _decode(raw, enc or cs)
            return (txt, final) if want_url else txt
        except Exception as e:
            err = e
            if i == 0:
                time.sleep(2)
    raise err


def _decode(raw, enc=None):
    """명시 인코딩 → UTF-8(엄격) → CP949(EUC-KR 상위호환) 순."""
    if enc:
        e = enc.lower()
        if e in ("euc-kr", "euc_kr", "ks_c_5601-1987", "ksc5601"):
            e = "cp949"
        try:
            return raw.decode(e)
        except (UnicodeDecodeError, LookupError):
            pass
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError:
        return raw.decode("cp949", "replace")


def _text(s):
    """HTML → 한 줄 텍스트(스크립트·스타일·주석 제거)."""
    s = re.sub(r"(?is)<script.*?</script>|<style.*?</style>|<!--.*?-->", " ", s)
    s = re.sub(r"<[^>]+>", " ", s)
    return re.sub(r"\s+", " ", html.unescape(s)).strip()


def _date(s):
    """'2026.11.30' / '2026/11/30' / '20261130' / '2026년 11월 30일' → '2026-11-30'."""
    m = re.search(r"(20\d\d)\D{0,2}(\d{1,2})\D{0,2}(\d{1,2})", s or "")
    if not m:
        return ""
    y, mo, d = int(m.group(1)), int(m.group(2)), int(m.group(3))
    if not (1 <= mo <= 12 and 1 <= d <= 31):
        return ""
    return "%04d-%02d-%02d" % (y, mo, d)


def _f(x):
    return float(str(x).replace("%", "").replace("연", "").strip())


def _rec(co, n, typ, r, url, base=None, cond="", d="", prot=False):
    r = round(_f(r), 2)
    base = r if base is None else round(_f(base), 2)
    for v in (r, base):
        if not (LO <= v <= HI):
            raise ValueError("%s %s 수익률 범위 밖: %s" % (co, n, v))
    return {"k": "cma", "co": co, "n": n, "type": typ, "r": r, "cond": cond,
            "base": base, "d": d, "url": url, "prot": bool(prot)}


def _need(m, what):
    if not m:
        raise ValueError(what + " 못 찾음(페이지 구조 변경?)")
    return m


# ---------------------------------------------------------------- 증권사별

def mirae():
    # RP 상품 페이지의 'CMA 구분' 표(회사 고시 RP 수익률). 발행어음형·Wrap형 CMA는 공지 게시물로만 고시돼 제외.
    url = "https://securities.miraeasset.com/hks/hks4033/n01.do"
    t = _text(_get(url))
    m = _need(re.search(r"CMA\s*RP_개인\s*연\s*([\d.]+)\s*%", t), "미래에셋 CMA RP_개인")
    return [_rec("미래에셋증권", "CMA-RP", "RP", m.group(1), url)]


def kis():
    # PC 페이지(TF04ca010000.jsp)는 봇 차단 스크립트가 붙어 있어, 같은 회사 모바일 CMA 안내 페이지를 읽는다.
    url = "https://securities.koreainvestment.com/mobile/asset/CmaInfo.jsp"
    t = _text(_get(url))
    out = []
    m = _need(re.search(r"RP\s*투자형 수익률\s*\(CMA용[^)]*\)\s*기준일\s*:?\s*([\d.]+).{0,120}?개인\s*연\s*([\d.]+)\s*%", t),
              "한투 RP투자형")
    out.append(_rec("한국투자증권", "CMA RP투자형", "RP", m.group(2), url, cond="1~30일 구간, 31일부터 당시 수익률로 재투자",
                    d=_date(m.group(1))))
    m = _need(re.search(r"발행어음\s*투자형 수익률\s*기준일\s*:?\s*([\d.]+).{0,120}?개인\s*연\s*([\d.]+)\s*%", t),
              "한투 발행어음투자형")
    out.append(_rec("한국투자증권", "CMA 발행어음투자형", "발행어음", m.group(2), url, d=_date(m.group(1))))
    return out


def samsung():
    # 금리는 페이지 HTML이 아니라 XHR(JSON)로 채워짐(2026-12 확인). 점검시간(20:00~07:30·휴일)엔 실패할 수 있음.
    url = "https://www.samsungpop.com/mbw/finance/cma.do?cmd=guide"
    h = {"X-Requested-With": "XMLHttpRequest", "Referer": url,
         "Content-Type": "application/x-www-form-urlencoded; charset=UTF-8"}
    ymd = lambda s: "%s-%s-%s" % (s[:4], s[4:6], s[6:8]) if s and len(s) >= 8 else ""
    out = []
    try:
        j = json.loads(_get("https://www.samsungpop.com/ux/kor/finance/cma/cma/getAihr103p.do", data=b"", headers=h))
        o = j["result"]["outRec1"]
        out.append(_rec("삼성증권", "CMA RP형", "RP", float(o["A_NDVL_RP_ANCT_YILD"]), url, d=ymd(o.get("ANCT_DATE", ""))))
    except Exception as e:
        print("  삼성 RP형 실패:", e)
    try:
        txt, fin = _get("https://www.samsungpop.com/mbw/finance/cma.do", data=b"cmd=getList&A_RFRN_SECT_CODE=1", headers=h, want_url=True)
        if "index_info" in fin:
            raise RuntimeError("점검 시간")
        j = json.loads(txt)
        d = ymd(j["result"].get("outRec1", {}).get("BSNS_DATE", ""))
        for x in j["result"]["outRec2"]:
            if x.get("shrt_BILL_PRDT_SECT_CODE") == "5":
                out.append(_rec("삼성증권", "CMA 발행어음형", "발행어음", float(x["frst_SHRT_BILL_ANCT_YILD"]), url, d=d))
                break
    except Exception as e:
        # 점검시간(평일 20:00~07:30 KST·휴일 전일)엔 안내 페이지(index_info.html)로 넘어가는 게 정상: 실패가 아니라 점검으로 남긴다
        print("  삼성 발행어음형", "건너뜀: 점검 시간" if "점검" in str(e) else "실패: %s" % e)
    _need(out, "삼성 CMA 수익률")
    return out


def kb():
    # 'CMA 투자상품별 수익률 안내' 표가 부르는 JSON(개인: cma111=RP, cma112=발행어음, cma100=기준일).
    page = "https://www.kbsec.com/go.able?linkcd=m01030002"
    j = json.loads(_get("https://www.kbsec.com/ndataweb/json/main/rate_manage_cma.json"))
    d = _date(j.get("cma100", ""))
    out = [_rec("KB증권", "KB CMA RP형", "RP", re.search(r"[\d.]+", j["cma111"]).group(), page,
                cond="31일 단위 재투자", d=d),
           _rec("KB증권", "KB CMA 발행어음형", "발행어음", re.search(r"[\d.]+", j["cma112"]).group(), page,
                cond="1일 단위 재투자", d=d)]
    return out


def shinhan():
    # 'CMA 상품 수익률' 표가 부르는 공개 조회(POST, 로그인 불필요).
    page = "https://www.shinhansec.com/siw/wealth-management/cma/info/view.do"
    j = json.loads(_get("https://www.shinhansec.com/siw/wealth-management/cma/info/data.do", data=b"{}",
                        headers={"Content-Type": "application/json", "X-Requested-With": "XMLHttpRequest"}))
    b = j.get("body", j)
    d = _date(b.get("기준일자", ""))
    out = []
    for x in b.get("list01", []):
        nm, cls = x.get("통합종목한글명", ""), x.get("법인개인구분명", "")
        r = x.get("1개월수익율", "0")
        if cls != "개인" or not _f(r):
            continue
        if "CMA RP" in nm:
            out.append(_rec("신한투자증권", "신한명품 CMA RP", "RP", r, page, cond="28일 단위 수익률 재적용", d=d))
        elif x.get("자산구분명") == "MMW" and "수시" in nm:
            out.append(_rec("신한투자증권", "신한명품 CMA MMW", "MMW", r, page, cond="증권금융 예수금 운용, 실적배당", d=d))
    _need(out, "신한 CMA 목록")
    return out


def kiwoom():
    # 키움은 CMA 상품이 없다. 대신 수시입출 '발행어음 수시형'(직접 매수) 금리를 참고로 넣는다.
    page = "https://www.kiwoom.com/wm/bil/bd000/bilBdInfoView"
    j = json.loads(_get("https://www.kiwoom.com/wm/bil/bd000/getBilRateJson", data=b"",
                        headers={"X-Requested-With": "XMLHttpRequest"}))["result_map"]
    return [_rec("키움증권", "키움 발행어음 수시형", "발행어음", j["intrt_1"], page,
                 cond="CMA 아님: 수시입출 발행어음 직접 매수, 개인", d=_date(j.get("web_base_dt", "")))]


def hanwha():
    # 'Smart CMA 혜택' 수익률 비교 표: RP형 잔액 구간별. 기준일 표기 없음.
    url = "https://www.hanwhawm.com/static/finance/cma/FI222_1p.htm"
    t = _text(_get(url))
    seg = _need(re.search(r"CMA\s*RP형\s*자유형,\s*저축형(.{0,400}?)(?:자동 투자시간|MMW형)", t), "한화 RP형 표").group(1)
    tiers = re.findall(r"([\d백천만억원 ~]+?(?:미만|이상|원))\s*([\d.]+)\s*%", seg)
    _need(tiers, "한화 RP 구간")
    rates = [_f(r) for _, r in tiers]
    top = max(rates)
    top_lbl = [re.sub(r"\s+", " ", l).strip() for l, r in tiers if _f(r) == top][0]
    cond = "" if top == min(rates) else "잔액 %s %.2f%% (그 아래 %.2f%%)" % (top_lbl, top, min(rates))
    return [_rec("한화투자증권", "Smart CMA RP형", "RP", top, url, base=min(rates), cond=cond)]


def daishin():
    # 'CMA안내' 상품 유형 표: CMA-RP / CMA-국공채 RP (MMW는 실적배당이라 수치 없음).
    url = "https://www.daishin.com/g.ds?m=1001&p=909&v=592"
    t = _text(_get(url))
    m = _need(re.search(r"CMA상품 유형 안내\s*\(([\d.]+)\s*개인", t), "대신 기준일")
    d = _date(m.group(1))
    seg = _need(re.search(r"상품 수익률(.{0,200})", t), "대신 수익률 행").group(1)
    rs = re.findall(r"연\s*([\d.]+)\s*%", seg)
    _need(len(rs) >= 2, "대신 RP 수익률 2개")
    return [_rec("대신증권", "대신[Balance] CMA-RP", "RP", rs[0], url, cond="우량 회사채 RP", d=d),
            _rec("대신증권", "대신[Balance] CMA-국공채 RP", "RP", rs[1], url, cond="국공채 RP", d=d)]


def hana():
    # 'RP/MMF형 CMA' 상품정보 및 수익률 페이지(RP형·발행어음형). 기준일 표기 없음.
    url = "https://www.hanaw.com/main/finance/CMA/FP_040300_P.cmd"
    t = _text(_get(url))
    out = []
    m = _need(re.search(r"RP형 CMA 수익률.{0,60}?개인\s*연\s*([\d.]+)\s*%", t), "하나 RP형")
    out.append(_rec("하나증권", "하나 CMA RP형", "RP", m.group(1), url, cond="1~90일, 90일 단위로 당시 수익률 적용"))
    m = re.search(r"발행어음형 수익률.{0,60}?개인\s*연\s*([\d.]+)\s*%", t)
    if m:
        out.append(_rec("하나증권", "하나 CMA 발행어음형", "발행어음", m.group(1), url))
    return out


def yuanta():
    # W-CMA '자동투자상품 상세' 페이지가 불러 쓰는 공개 금리표 스크립트(prodRate.tbl).
    # 그 안의 기준일(ProdRate_Base_Date)은 2010년으로 갱신되지 않는 값이라 쓰지 않는다.
    page = "https://www.myasset.com/myasset/static/mall/wcma/MA_0501004_P1.jsp"
    s = _get("https://www.myasset.com/myasset/code/prodRate.tbl")
    out = []
    m = _need(re.search(r"ProdRate_CMARP_rate\s*=\s*new Array\(\s*'([\d.]+)'", s), "유안타 CMA-RP")
    out.append(_rec("유안타증권", "W-CMA CMA-RP", "RP", m.group(1), page))
    m = re.search(r"ProdRate_CMAMMW_prvt_actual\s*=\s*'([\d.]+)'", s)
    if m:
        out.append(_rec("유안타증권", "W-CMA CMA-MMW", "MMW", m.group(1), page, cond="개인, 랩보수 차감 후"))
    return out


def woori():
    # 우리WON CMA Note(종금형, 예금자보호). '금리안내' 탭의 잔액별 이자율 표.
    url = "https://securities.wooriib.com/HPKOFngoAction.do?method=hpwoncmanoteinf&BOARD_ID=38"
    raw = _get(url)
    # 영업일 07~19시가 아니면 /system_notice/ 안내로 보낸다(2026-12-29부터) → 실패가 아니라 영업시간 외로 남긴다
    if "/system_notice/" in raw and "수시입출금식" not in raw:
        raise RuntimeError("영업시간 외(홈페이지가 영업일 07~19시에만 열림)")
    t = _text(raw)
    m = _need(re.search(r"수시입출금식\s*\(연이율,\s*기준일\s*:?\s*([\d.]+)\)(.{0,200})", t), "우리 금리표")
    d = _date(m.group(1))
    tiers = re.findall(r"(\d[\d,]*\s*(?:천만|백만|억|만)\s*원\s*(?:이하|초과|미만|이상))\s*([\d.]+)", m.group(2))
    _need(tiers, "우리 잔액 구간")
    rates = [_f(r) for _, r in tiers]
    top = max(rates)
    cond = ", ".join("%s %.2f%%" % (re.sub(r"\s+", "", l), _f(r)) for l, r in tiers)
    return [_rec("우리투자증권", "우리WON CMA Note", "종금형", top, url, base=top,
                 cond="1인 1계좌, 잔액 구간별: " + cond, d=d, prot=True)]


BROKERS = [mirae, samsung, kb, shinhan, kiwoom, hanwha, daishin, yuanta, woori]   # 한투·하나는 robots.txt 금지로 뺌(2026-12-22)


def collect() -> list:
    out = []
    for fn in BROKERS:
        try:
            out.extend(fn())
        except Exception as e:
            print("[rate_cma] %s 건너뜀: %s" % (fn.__name__, str(e)[:150]), file=sys.stderr)
    return out


if __name__ == "__main__":
    print(json.dumps(collect(), ensure_ascii=False, indent=1))
