# 코인 거래소 이벤트: 업비트·빗썸 공식 공지 API만 읽는다(로그인·우회 없음).
#   업비트: api-manager.upbit.com 공지 목록(category=event) + 공지 본문(이벤트 기간·방식)
#   빗썸: api.bithumb.com/v1/notices (공식 Open API, 최근 20건뿐) 중 '이벤트' 분류. 본문 페이지는 봇 차단이라 읽지 않는다
#   고팍스·디지털엑스(구 코빗): 각 사 공식 Open API 공지(최근 20건). 코인원은 robots.txt가 전부 막고 공지 API가 없어 읽지 않는다
# 결과 한 건: {x 거래소, title, start, end, url, hw[방식들], pub 게시일, tot 총 경품(원), totw 환산 근거, dep 입금 조건, trd 거래 금액 조건들}
import json, re, sys, time, html, urllib.request, datetime

UA = {"User-Agent": "Mozilla/5.0 (sunset-note rate collector)", "Accept": "application/json"}

def _get(url):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=20) as r:
        return json.loads(r.read().decode("utf-8"))

def _today():
    return (datetime.datetime.utcnow() + datetime.timedelta(hours=9)).strftime("%Y-%m-%d")

def _how(s):
    s = s or ""
    out = []
    if re.search(r"선착순", s): out.append("선착순")
    if re.search(r"추첨|럭키|랜덤\s*추첨|당첨자\s*발표", s): out.append("추첨")
    if re.search(r"TOP\s*\d*|랭킹|순위", s, re.I): out.append("랭킹")
    if re.search(r"전원|100%\s*(지급|증정)|모든\s*참여자|N분의\s*1|n분의\s*1|1/N|1/n|나눠\s*드", s): out.append("전원")
    if re.search(r"에어드랍|에어드롭", s) and not out: out.append("에어드랍")
    return out

_D = r"(20\d\d)[-.\s]+(\d{1,2})[-.\s]+(\d{1,2})"
def _period(t):
    for lab in (r"이벤트\s*기간",):   # 공지 전체 기간으로 확실한 것만. 나머지는 본문 날짜 범위로
        m = re.search(lab + r"\s*[:：]?\s*" + _D + r".{0,40}?~\s*" + r"(?:(20\d\d)[-.\s]+)?(\d{1,2})[-.\s]+(\d{1,2})", t)
        if m:
            y, mo, d = m.group(1), int(m.group(2)), int(m.group(3))
            y2 = m.group(4) or (str(int(y) + 1) if (int(m.group(5)), int(m.group(6))) < (mo, d) else y)
            return "%s-%02d-%02d" % (y, mo, d), "%s-%02d-%02d" % (y2, int(m.group(5)), int(m.group(6)))
    return "", ""

def _txt(b):
    t = re.sub(r"<[^>]+>", " ", b or "")
    t = re.sub(r"!\[[^\]]*\]\([^)]*\)", " ", html.unescape(t))
    return re.sub(r"\s+", " ", t)

def upbit():
    out, today = [], _today()
    for page in (1, 2):
        j = _get("https://api-manager.upbit.com/api/v1/announcements?os=web&page=%d&per_page=20&category=event" % page)
        for n in j["data"]["notices"]:
            if "이벤트 종료" in n.get("title", ""):
                continue
            pub = (n.get("first_listed_at") or n.get("listed_at") or "")[:10]
            if pub and pub < (datetime.date.fromisoformat(today) - datetime.timedelta(days=45)).isoformat():
                continue
            st, en, body = "", "", ""
            try:
                d = _get("https://api-manager.upbit.com/api/v1/announcements/%d" % n["id"])["data"]
                raw = d.get("body", "") or ""
                body = _txt(raw)
                st, en = _period(body)
                # 공지마다 일정 쓰는 법이 달라, 지급일 줄을 뺀 본문 날짜 중 가장 이른/늦은 날을 기간으로 본다
                ds = sorted({"%s-%02d-%02d" % (m.group(1), int(m.group(2)), int(m.group(3)))
                             for ln in raw.splitlines() if not re.search(r"지급|발표|안내\s*예정", ln)
                             for m in re.finditer(r"(20\d\d)-(\d{1,2})-(\d{1,2})", ln)})
                if ds:
                    st = st or ds[0]
                    en = en or ds[-1]   # 본문에 "이벤트 기간"이 있으면 그 끝날을 쓴다
                time.sleep(0.3)
            except Exception as e:
                print("[ev_coin] 업비트 %s 본문 건너뜀: %s" % (n["id"], str(e)[:120]), file=sys.stderr)
            if en and en < today:
                continue
            out.append({"x": "업비트", "title": n["title"].strip(), "start": st, "end": en, "pub": pub,
                        "url": "https://upbit.com/service_center/notice?id=%d" % n["id"],
                        "hw": _how(n["title"] + " " + body[:4000]),
                        "apply": bool(re.search(r"참여\s*(신청|하기)|신청\s*(필수|해\s*주)", body)),
                        "_b": body[:6000]})
    return out

def bithumb():
    out = []
    for n in _get("https://api.bithumb.com/v1/notices?count=20"):
        if "이벤트" not in (n.get("categories") or []):
            continue
        pub = (n.get("published_at") or "")[:10]
        out.append({"x": "빗썸", "title": n["title"].strip(), "start": pub, "end": "", "pub": pub,
                    "url": n.get("pc_url", ""), "hw": _how(n["title"]), "apply": None})
    return out

def gopax():
    # 고팍스 공식 Open API 공지(최근 20건, 본문 포함)
    out, today = [], _today()
    for n in _get("https://api.gopax.co.kr/notices?limit=20"):
        t = n.get("title", "")
        if "이벤트" not in t or re.search(r"종료|당첨자|지급\s*(완료|안내)", t):
            continue
        body = _txt(n.get("content", ""))
        st, en = _period(body)
        if not en:
            ds = sorted({"%s-%02d-%02d" % (m.group(1), int(m.group(2)), int(m.group(3))) for m in re.finditer(r"(20\d\d)[-.]\s*(\d{1,2})[-.]\s*(\d{1,2})", body)})
            if ds: st, en = st or ds[0], ds[-1]
        if en and en < today:
            continue
        pub = str(n.get("createdAt", ""))[:10]
        out.append({"x": "고팍스", "title": re.sub(r"^\[[^\]]*\]\s*", "", t).strip(), "start": st, "end": en, "pub": pub,
                    "url": "https://www.gopax.co.kr/notice/%s" % n.get("id", ""), "hw": _how(t + " " + body[:4000]),
                    "apply": bool(re.search(r"참여\s*신청|응모\s*(필수|하기)|신청\s*필수", body)), "_b": body[:6000]})
    return out

def digitalx():
    # 디지털엑스(구 코빗) 공식 Open API 공지(최근 20건, 제목만)
    out = []
    for n in _get("https://api.korbit.co.kr/v2/notices")["data"]:
        t = n.get("title", "")
        if "이벤트" not in t or re.search(r"종료|당첨자|지급\s*(완료|안내)", t):
            continue
        pub = datetime.datetime.utcfromtimestamp(n.get("createdAt", 0) / 1000 + 9 * 3600).strftime("%Y-%m-%d")
        out.append({"x": "디지털엑스", "title": t.strip(), "start": pub, "end": "", "pub": pub, "url": n.get("url", ""), "hw": _how(t), "apply": None})
    return out

# ---- 중요도: 선착순 (순)입금, 거래 금액 조건, 총 경품 규모(원화 환산) ----
_KRW = re.compile(r"총\s*([\d.,]+)\s*(억|천만|만)?\s*원")
_TOK = re.compile(r"총\s*([\d,]+(?:\.\d+)?)\s*([A-Z][A-Z0-9]{1,11})\b")
_UNIT = {None: 1, "": 1, "만": 1e4, "천만": 1e7, "억": 1e8}
_PX = {}
def _price(sym):
    if sym in _PX: return _PX[sym]
    v = None
    for u in ("https://api.upbit.com/v1/ticker?markets=KRW-%s" % sym, "https://api.bithumb.com/v1/ticker?markets=KRW-%s" % sym):
        try:
            j = _get(u)
            if isinstance(j, list) and j: v = float(j[0]["trade_price"]); break
        except Exception:
            pass
    _PX[sym] = v
    return v

def _won_norm(t):
    """'1천5백만원'·'1억 5천만원'·'1만 5천원'처럼 단위가 겹친 금액을 숫자 하나로 바꾼다(1500만원·15000만원·15000원).
    '1억 40만원'(1억 넣으면 40만원)처럼 두 금액을 나란히 쓴 표는 합치지 않는다. 수집 파일은 하나씩 따로 받아 쓰므로 ev_a·ev_b·ev_c·ev_coin·ev_sum에 같은 함수를 둔다"""
    f = lambda v: float((v or "0").replace(",", ""))
    t = re.sub(r"(\d[\d,]*(?:\.\d+)?)\s*억\s*(?:(\d)\s*천\s*(?:(\d)\s*백)?\s*(?:(\d)\s*십)?|(\d{1,2},?\d{3}|\d{3}))\s*만(?=\s*원)",
               lambda m: "%d만" % round(f(m[1]) * 10000 + f(m[2]) * 1000 + f(m[3]) * 100 + f(m[4]) * 10 + f(m[5])), t or "")
    t = re.sub(r"(?<![\d.,])(?:(\d)\s*천\s*(\d)\s*백\s*(?:(\d)\s*십\s*)?|(\d)\s*백\s*(\d)\s*십\s*)만(?=\s*원)",
               lambda m: "%d만" % (f(m[1]) * 1000 + (f(m[2]) + f(m[4])) * 100 + (f(m[3]) + f(m[5])) * 10), t)
    return re.sub(r"(?<![\d.,])(\d[\d,]*)\s*만\s*(\d)\s*천(?:\s*(\d)\s*백)?(?=\s*원)", lambda m: "%d" % (f(m[1]) * 10000 + f(m[2]) * 1000 + f(m[3]) * 100), t)


def _amt(s):
    """'100만 원', '1,000만원', '1억 원' 같은 금액 → 원"""
    m = re.match(r"([\d.,]+)\s*(억|천만|백만|만)?\s*원", _won_norm(s))
    if not m: return 0
    return float(m.group(1).replace(",", "")) * {"억": 1e8, "천만": 1e7, "백만": 1e6, "만": 1e4}.get(m.group(2), 1)

def _feat(x):
    t = x["title"]; b = x.pop("_b", "") or ""
    tb = _won_norm(t + " " + b)
    # 총 경품: 원화로 적혀 있으면 그대로, 코인 수량이면 지금 원화 시세로 환산(업비트→빗썸 순)
    tot, how = 0, ""
    m = _KRW.search(tb)
    if m:
        tot = float(m.group(1).replace(",", "")) * _UNIT.get(m.group(2), 1); how = "공지 원화 표기"
    else:
        m = _TOK.search(tb)
        if m:
            px = _price(m.group(2))
            if px: tot = float(m.group(1).replace(",", "")) * px; how = "%s %s × 지금 시세" % (m.group(1), m.group(2))
    if tot: x["tot"] = int(tot); x["totw"] = how
    # 선착순 입금·순입금
    if re.search(r"선착순.{0,30}(순입금|입금)|(순입금|입금).{0,30}선착순", tb): x["dep"] = "선착순 입금"
    elif re.search(r"순입금", tb): x["dep"] = "순입금"
    # 거래 금액 조건: '100만 원 이상 거래', '누적 거래대금 1,000만 원'
    th = set()
    for m in re.finditer(r"([\d.,]+\s*(?:억|천만|백만|만)?\s*원)\s*이상\s*(?:누적\s*)?(?:거래|매수|매도)|(?:누적\s*)?거래(?:대금|금액)?\s*([\d.,]+\s*(?:억|천만|백만|만)?\s*원)\s*이상", tb):
        v = _amt((m.group(1) or m.group(2)).replace(" ", ""))
        if 1e5 <= v <= 1e10: th.add(int(v))
    if th: x["trd"] = sorted(th)
    return x

def collect():
    res = []
    for nm, f in (("업비트", upbit), ("빗썸", bithumb), ("고팍스", gopax), ("디지털엑스", digitalx)):
        try:
            res += f()
        except Exception as e:
            print("[ev_coin] %s 건너뜀: %s" % (nm, str(e)[:200]), file=sys.stderr)
    return [_feat(x) for x in res]

if __name__ == "__main__":
    L = collect()
    for x in L: print(x["x"], x["start"], "~", x["end"], x["hw"], x.get("tot"), x.get("totw"), x.get("dep"), x.get("trd"), x["title"][:50])
    print(len(L))
