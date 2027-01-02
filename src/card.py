# 카드 발급 이벤트: 같은 카드사 이벤트를 채널(카드고릴라·뱅크샐러드·아정당)마다 다르게 진행하므로
# 세 곳의 공개 안내문을 모아 card.json으로 저장한다. 숫자는 원문에서 정규식으로 찾은 것만 쓰고,
# 못 찾으면 비워 둔다(추정해서 채우지 않음). 원문 요약과 원래 링크를 같이 남긴다.
#   python3 -I card.py card.json
import calendar, html, json, re, sys, time, urllib.request

UA = {"User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131 Safari/537.36"}
CORPS = [("KB국민카드", r"KB|국민"), ("신한카드", r"신한"), ("삼성카드", r"삼성"), ("현대카드", r"현대카드"), ("롯데카드", r"롯데|LOCA|디지로카"),
         ("우리카드", r"우리카드|카드의정석"), ("하나카드", r"하나"), ("NH농협카드", r"NH|농협|zgm"), ("BC 바로카드", r"BC|바로"), ("IBK기업은행", r"IBK|기업은행")]

def get(u, t=25):
    with urllib.request.urlopen(urllib.request.Request(u, headers=UA), timeout=t) as r:
        return r.read().decode("utf-8", "ignore")

def text(h):
    t = re.sub(r"<script.*?</script>|<style.*?</style>", "", h or "", flags=re.S)
    t = re.sub(r"<(p|li|div|tr|h\d|br|ul|dt|dd)[^>]*>", "\n", t)
    t = html.unescape(re.sub(r"<[^>]+>", "", t)).replace("\xa0", " ")
    t = re.sub(r"[ \t]+", " ", t)
    return re.sub(r"\n\s*\n+", "\n", t).strip()

def corp(*s):
    for nm, pat in CORPS:
        for x in s:
            if x and (x == nm or re.search(pat, x)): return nm
    return ""

N = r"(\d+(?:\.\d+)?)"
def man(s):
    """'1만 2천원'·'12,000원'·'1.2만원' → 만원 단위 숫자"""
    s = s.replace(",", "").replace(" ", "")
    m = re.fullmatch(r"(?:(\d+(?:\.\d+)?)만)?(?:(\d+)천)?(\d+)?원", s)
    if not m: return None
    v = float(m.group(1) or 0) + float(m.group(2) or 0) / 10 + float(m.group(3) or 0) / 10000
    return round(v, 2) or None

def more(t, o):
    """1차 혜택 뒤에 이어지는 작은 혜택(한 번 더 쓰기·마케팅 동의). 원문에 금액이 똑똑히 적힌 것만, 종류마다 하나씩"""
    L, out = [l.strip() for l in t.split("\n")], []
    for i, l in enumerate(L):
        if len(l) > 70 or re.search(r"해외|자동납부|정기\s*결제|리볼빙|이월약정|최대|매월|상품권|필수", l): continue
        m = re.search(N + r"\s*만\s*원\s*(?:이상|추가|할부|더)?[^\n%]{0,20}?(?:이용|쓰고|쓰면|결제)[^\n\d%]{0,10}?" + N + r"\s*만\s*원\s*(?:캐시백|받)", l)
        if m and not any(x["k"] == "use" for x in out):
            sp, c = float(m.group(1)), float(m.group(2))
            if sp <= 10 and c <= sp and c < o["cash"] and sp != o["spend"]:
                x = {"k": "use", "spend": sp, "cash": c}
                if "할부" in l: x["inst"] = True
                for y in L[i + 1:i + 4]:   # 바로 아래 줄에 적힌 이용 기간만
                    d = re.match(r"(?:이용|결제|이벤트|행사)\s*기간\s*[:：]\s*(20\d\d)\.(\d\d?)\.(\d\d?)\s*~\s*(20\d\d)\.(\d\d?)\.(\d\d?)", y)
                    if d: g = d.groups(); x["from"], x["to"] = "%s-%02d-%02d" % (g[0], int(g[1]), int(g[2])), "%s-%02d-%02d" % (g[3], int(g[4]), int(g[5])); break
                PD = r"(?:캐시백|지급|제공|입금)[^\n]{0,8}[:：]\s*[^\n]*?(\d{2,4})\s*[.년]\s*(\d{1,2})\s*[.월][^\n]{0,8}|(\d{2,4})년\s*(\d{1,2})월\s*말경"   # 받는 날: 앞 혜택과 같은 달이면 한 번에, 다르면 나중에
                f = lambda a: next((((g[0] or g[2])[-2:], int(g[1] or g[3]), "말" in z.group(0)) for z in re.finditer(PD, a) for g in [z.groups()]), None)
                J = [j for j, y in enumerate(L) for z in [re.search(N + r"\s*만\s*원\s*(?:이상|추가)[^\n%]{0,20}?(?:이용|쓰고|쓰면|결제)[^\n\d%]{0,10}?" + N + r"\s*만\s*원\s*(?:캐시백|받)", y)] if z and float(z.group(1)) == sp and float(z.group(2)) == c]
                j = J[-1] if J else i   # 위쪽 요약이 아니라 아래 자세한 설명에서 찾는다
                p1, p2 = f("\n".join(L[:j])), f("\n".join(L[j:j + 12]))
                if p1 and p2 and p1[:2] == p2[:2]: x["same"] = True
                elif p2 and p1: x["pay"] = "%d월%s" % (p2[1], " 말" if p2[2] else "")
                if re.search(r"NH\s*pay[^\n]{0,40}1원 이상", t, re.I): x["need"] = "NH Pay로 1원 이상 결제 포함"
                out.append(x)
        m = re.search(r"마케팅[^\n\d]{0,12}동의[^\n\d]{0,10}" + N + r"\s*만\s*원", l)
        if m and not o.get("plus") and not any(x["k"] == "mkt" for x in out) and float(m.group(1)) <= 5:
            out.append({"k": "mkt", "cash": float(m.group(1))})
    return out

def parse(t, head=""):
    """원문에서 찾을 수 있는 것만 뽑는다"""
    o = {}
    # 기본 혜택: 'N만원 이상 (할부) 이용(결제) 시 A(+B)만원 캐시백'
    for line in t.split("\n")[:80]:
        if re.search(r"해외|추가\s*\d|자동납부|정기\s*결제|전월\s*(?:이용|실적)|지난달", line): continue
        m = re.search(N + r"\s*만\s*원\s*(?:이상)?[^\n\d%]{0,30}?(할부\s*)?(?:이용|결제|사용|구매|쓰고|쓰면)\s*(?:시|하면|하고)?,?\s*(최대\s*)?"
                      + N + r"(?:\s*\+\s*" + N + r")?\s*만\s*원\s*(?:캐시백|받|혜택|청구\s*할인|적립|상품권|뱅샐머니)", line)
        if m and float(m.group(1)) <= 200:
            o["spend"] = float(m.group(1)); o["cash"] = float(m.group(4)); o["plus"] = float(m.group(5) or 0)
            o["inst"] = bool(m.group(2) or re.search(r"할부", line)); o["upto"] = bool(m.group(3)); o["base"] = line.strip()[:120]
            break
    if o.get("cash"): o["more"] = more(t, o)
    if not o.get("more"): o.pop("more", None)
    m = re.search(r"최대\s*" + N + r"\s*만\s*원", head) or re.search(r"최대\s*" + N + r"\s*만\s*원", t[:400])
    if m: o["max"] = float(m.group(1))
    D = r"(\d{2,4}\s*[.\-/년]\s*\d{1,2}\s*[.\-/월]\s*\d{1,2}\s*일?\s*(?:\([^)]*\))?\s*[~∼–-]\s*(?:\d{2,4}\s*[.\-/년]\s*)?\d{1,2}\s*[.\-/월]\s*\d{1,2}\s*일?)"
    for key, pat in (("apply", r"(?:응모|신청|등록|카드\s*신청)\s*기간"), ("use", r"(?:이용|결제|행사)\s*기간")):
        m = re.search(pat + r"\s*[:：]?\s*\n?\s*" + D, t)
        if m: o[key] = re.sub(r"\s+", " ", m.group(1))
    if "apply" not in o:
        m = re.search(r"(?:이벤트\s*기간|기간)\s*[:：]?\s*\n?\s*" + D, t)
        if m: o["apply"] = re.sub(r"\s+", " ", m.group(1))
    m = re.search(r"(?:제공일|지급일|받는 날짜|혜택 제공일|지급 일자|혜택제공일)\s*[:：]?\s*\n?\s*([^\n]{0,15}\d{2,4}[.년]\s*\d{1,2}[.월]\s*\d{1,2}일?[^\n]{0,30})", t)
    if m: o["pay"] = m.group(1).strip()[:80]
    # 연회비 줄: 카드 브랜드 구분(국내전용·해외겸용 등)과 금액이 같이 있는 줄만, 원문 그대로
    fee = []
    for line in t.split("\n"):
        line = line.strip(" -·ㆍ•")
        if len(line) > 200 or not re.search(r"국내\s*전용|해외\s*겸용|국내외\s*겸용|국내\s*\(|해외겸용\s*\(", line): continue
        if not re.search(r"\d\s*(?:만|천)?\s*원", line) or line in fee: continue
        fee.append(line)
        if len(fee) >= 8: break
    vals = []
    for line in fee:
        for part in re.split(r",(?!\d{3})|/|\)\s", line):
            if re.search(r"가족|캐시백|추가|상품권|실적|이상", part): continue
            for m in re.finditer(r"(\d+(?:\.\d+)?\s*만\s*(?:\d\s*천\s*)?원|\d+\s*천\s*원|\d{1,3}(?:,\d{3})+\s*원)", part):
                v = man(m.group(1))
                if v: vals.append(v)
    if vals: o["feemin"], o["feemax"] = min(vals), max(vals)
    if fee: o["fee"] = fee
    # 확인해야 할 조건(원문에 그 말이 있을 때만)
    F = [("리볼빙 신청", r"리볼빙|일부결제금액이월"), ("카드론 이용동의", r"카드론\)?\s*'?\s*이용\s*동의|장기카드대출\(카드론\)\s*.{0,10}이용\s*동의|이용동의"),
         ("마케팅 전체동의", r"마케팅|선택(?:항목|적)\s*(?:전체)?\s*동의"), ("간편결제 조건", r"KB\s*Pay|간편\s*결제로|하나페이|페이\s*\d+[,0-9]*원\s*이상"),
         ("할부 이용", r"할부'?\s*이용|‘할부‘"), ("직전 6개월 무실적", r"(?:직전|최근)\s*6\s*개월"), ("12개월 내 해지 시 환수", r"12\s*개월\s*(?:내|이내).{0,40}(?:해지|탈회)"),
         ("응모 필수", r"응모\s*(?:필수|하신|한)"), ("온라인 채널 발급만", r"온라인\s*채널")]
    o["chk"] = [nm for nm, p in F if re.search(p, t)]
    return o

def cut(t, n=2500):
    """긴 안내문은 앞 n자만 두되, 잘리는 뒷부분에서 참여 조건·동의·환수 문장은 빠짐없이 남긴다"""
    if len(t) <= n: return t
    i = t.rfind("\n", 0, n); i = i if i > n * .7 else n
    k = [l.strip()[:400] for l in t[i:].split("\n") if re.search(r"이력|탈회|탈퇴|해지|제외|동의|응모|보유|재가입|최초|무실적|개월|수신|온라인 채널|중복|불가", l)]
    return t[:i] + ("\n[뒷부분 중 조건·유의사항]\n" + "\n".join(dict.fromkeys(k))[:6000] if k else "")

def item(src, co, title, head, t, url, end=None):
    if not co: return None
    x = {"src": src, "co": co, "title": title.strip()[:60], "head": (head or "").strip()[:60], "url": url, "sum": cut(t)}
    x.update(parse(t, head or ""))
    if end: x["end"] = end
    return x

def gorilla():
    d = json.loads(get("https://api.card-gorilla.com:8080/v1/events"))["data"]
    today = time.strftime("%Y-%m-%d", time.gmtime(time.time() + 9 * 3600)); out = []
    for e in d:
        if e.get("type") != "CBK" or e.get("evt_status_txt") != "기간" or (e.get("evt_end_time") or "0") < today: continue
        if e.get("corp_name") in ("지난 이벤트", "캐시백 이벤트", "") or not e.get("detail"): continue   # '캐시백 이벤트'는 카드사별 모음 페이지(개별 항목과 중복)
        co = corp(e.get("corp_name"), e.get("title"))
        url = ("https://www.card-gorilla.com" + e["event_url"]) if (e.get("event_url") or "").startswith("/") else \
              ("https://www.card-gorilla.com/card/detail/" + str(e["card_idxs"][0]) if e.get("card_idxs") else "https://www.card-gorilla.com/event")
        x = item("카드고릴라", co, e.get("title") or "", e.get("subject") or "", text(e["detail"]), url, e.get("evt_end_time"))
        if x: out.append(x)
    return out

def banksalad():
    s = get("https://www.banksalad.com/chart/cards")
    d = json.loads(re.search(r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>', s, re.S).group(1))
    out = []
    for q in d["props"]["pageProps"]["dehydratedState"]["queries"]:
        for p in (q.get("state", {}).get("data") or {}).get("promotions", []) or []:
            if not p.get("isEnabled") or p.get("isFinished"): continue
            end = time.strftime("%Y-%m-%d", time.gmtime(int(p.get("endDateMs") or 0) / 1000 + 9 * 3600))
            t = text(p.get("promotionDescription", "")) + "\n" + text(p.get("legalDescription", ""))
            x = item("뱅크샐러드", corp(p["organization"]["name"]), p["organization"]["name"], p.get("introductoryPhrase", ""), t,
                     "https://www.banksalad.com/cards/event/" + str(p["id"]), end)
            if x: out.append(x)
    return out

def ajd():
    s = get("https://www.ajd.co.kr/card/event/list")
    paths = []
    for p in re.findall(r'href="(/card/event/(?!past)[a-z]+(?:/\d+)?)"', s):
        if p not in paths: paths.append(p)
    out = []
    for p in paths[:40]:
        try:
            h = get("https://www.ajd.co.kr" + p)
        except Exception as e:
            print(f"[card] 아정당 {p} 건너뜀: {e}", file=sys.stderr); continue
        title = re.search(r"<title>(.*?)</title>", h, re.S)
        title = html.unescape(title.group(1)).split("—")[0].strip() if title else p
        t = text(h)
        i = t.find("화훼 주문조회"); t = t[i + 7:] if i >= 0 else t   # 사이트 공통 메뉴 잘라내기
        t = t.replace("캐시백\n", "", 1).strip()
        head = t.split("\n")[0] + " " + (t.split("\n")[1] if "\n" in t else "")
        if re.search(r"제휴|통신|렌탈|상조", title + head): continue   # 월 요금 할인 제휴카드(발급 캐시백 아님)
        x = item("아정당", corp(title), title, head, t, "https://www.ajd.co.kr" + p)
        if x: out.append(x)
    return out

NV_CO = {"SH": "신한카드", "LO": "롯데카드", "WR": "우리카드", "SS": "삼성카드", "IB": "IBK기업은행", "HD": "현대카드",
         "NH": "NH농협카드", "KB": "KB국민카드", "BC": "BC 바로카드", "SK": "하나카드"}
NV_LIST = ("query smartSearch($benefitCategoryIds:[Int],$pageNo:Int,$pageSize:Int,$device:AdDeviceType,$sortMethod:SortMethod)"
           "{cardAdList(benefitCategoryIds:$benefitCategoryIds,pageNo:$pageNo,pageSize:$pageSize,device:$device,sortMethod:$sortMethod)"
           "{cardAds{cardAdId cardName companyCode domesticAnnualFee foreignAnnualFee annualBenefitStr} totalSize}}")
NV_ONE = ("query cardAd($cardAdId:Int,$device:AdDeviceType){cardAd(cardAdId:$cardAdId,device:$device)"
          "{cardAd{cardAdId cardName companyCode domesticAnnualFee foreignAnnualFee annualBenefitStr benefits{benefitCategoryName summary descriptions}}}}")

def nv(q, v):
    r = urllib.request.Request("https://card-search.naver.com/graphql", data=json.dumps({"query": q, "variables": v}).encode(),
                               headers=dict(UA, **{"Content-Type": "application/json"}))
    with urllib.request.urlopen(r, timeout=25) as f:
        d = json.loads(f.read())
    if d.get("errors"): raise ValueError(d["errors"][0].get("message"))
    return d["data"]

def naver():
    """네이버 카드검색 '연회비지원'(분류 163): 카드사 홈페이지·앱에서 직접 발급할 때 첫해 연회비를 돌려주는 행사.
    같은 카드사·같은 안내문끼리 묶어 한 줄로 만든다(대상 카드 여러 종)."""
    cards, p = [], 1
    while True:
        L = nv(NV_LIST, {"benefitCategoryIds": [163], "pageNo": p, "pageSize": 50, "device": "pc", "sortMethod": "ri"})["cardAdList"]
        cards += L["cardAds"]
        if not L["cardAds"] or len(cards) >= L["totalSize"] or p >= 10: break
        p += 1
    groups = {}
    for c in cards:
        try:
            ca = nv(NV_ONE, {"cardAdId": c["cardAdId"], "device": "pc"})["cardAd"]["cardAd"]
        except Exception as e:
            print(f"[card] 네이버 {c['cardAdId']} 건너뜀: {e}", file=sys.stderr); continue
        b = [x for x in ca.get("benefits") or [] if x.get("benefitCategoryName") == "연회비지원"]
        if not b: continue
        t = "\n".join(text(l) for x in b for blk in (x.get("descriptions") or []) for l in blk)
        co = NV_CO.get(ca.get("companyCode")) or corp(ca.get("cardName"))
        if not co or not t.strip(): continue
        g = groups.setdefault((co, t), {"cards": [], "head": " · ".join(b[0].get("summary") or [])})
        g["cards"].append(ca)
    out = []
    for (co, t), g in groups.items():
        cs = sorted(g["cards"], key=lambda c: c.get("domesticAnnualFee") or 0)
        fees = [round((c.get("domesticAnnualFee") or c.get("foreignAnnualFee") or 0) / 10000, 2) for c in cs]
        c0 = cs[0]
        title = c0["cardName"] + (f" 외 {len(cs) - 1}종" if len(cs) > 1 else "")
        x = item("카드사 홈페이지", co, title, g["head"] or (c0.get("annualBenefitStr") or ""), t,
                 "https://card-search.naver.com/item?cardAdId=" + str(c0["cardAdId"]))
        if not x: continue
        # 받는 돈 = 그 카드 첫해 연회비(돌려받음). 실속은 0원이라 '연회비 공짜'로 따로 표시
        x.update({"refund": True, "cash": fees[0] if fees else None, "plus": 0, "upto": False,
                  "feemin": fees[0] if fees else None, "feemax": max(fees) if fees else None,
                  "fee": [f"{c['cardName']}: 국내 {c.get('domesticAnnualFee') or 0:,}원 · 해외 {c.get('foreignAnnualFee') or 0:,}원" for c in cs][:30]})
        m = re.search(r"(?:누적\s*)?" + N + r"\s*만\s*원\s*이상", t)
        x["spend"] = float(m.group(1)) if m else 0
        for k in ("base", "max"): x.pop(k, None)
        out.append(x)
    return out

def cardev(old, path):
    """카드사 공식 이벤트 게시판(ev_card.py). 미국(GitHub)에서 못 읽은 카드사는 맥미니가 올린 kr.json의 cev(3시간 이내)로 채운다.
    상세(대상·혜택 문장)는 지난번 card.json에서 읽은 것을 다시 쓰고, 새로 생긴 것만 읽는다."""
    import os
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import ev_card
    ev_card.BUDGET[0] = time.time() + int(os.environ.get("CEV_SEC", "150"))   # 목록+상세 합쳐 2분 30초까지
    L = ev_card.collect()
    fresh = bool(L)   # 이번 실행(GitHub)이나 3시간 안의 맥미니 값에서 실제로 받은 게 있어야 '수집 시각'을 새로 찍는다
    try:
        kr = json.load(open(os.path.join(os.environ["PRIV_DIR"], "kr.json")))
        if time.time() - kr.get("t", 0) < 3 * 3600:
            have = {x["co"] for x in L}
            add = [x for x in kr.get("cev") or [] if x["co"] not in have]
            if add: print("[card] 카드사 이벤트 국내(맥미니) 값으로 채움:", sorted({x["co"] for x in add}), file=sys.stderr)
            L += add; fresh = fresh or bool(add)
    except Exception as e:
        print(f"[card] kr.json cev 못 읽음: {e}", file=sys.stderr)
    # 미국에서도 맥미니에서도 못 읽은 카드사는 지난 값을 남긴다(끝난 것 빼고)
    today = time.strftime("%Y-%m-%d", time.gmtime(time.time() + 9 * 3600)); have = {x["co"] for x in L}
    L += [x for x in old.get("cev") or [] if x["co"] not in have and not x.get("web") and (x.get("end") or "9") >= today]
    L = [x for x in L if x["co"] != "삼성카드"]   # robots.txt 수집 금지라 지난 값도 싣지 않는다
    known = {x["url"]: x for x in old.get("cev") or []}
    ev_card.enrich(L, known, cap=int(os.environ.get("CEV_CAP", "60")))
    # 자동으로 못 읽는 카드사(신한·삼성·IBK)는 검색으로 찾은 것만 싣는다(ev_web_check.py가 검사). 금액은 원 → 만원
    try:
        web = json.load(open(os.path.join(os.environ["PRIV_DIR"], "card_web.json"), encoding="utf-8"))
        L += [{"co": x["co"], "title": x["title"], "sub": "", "start": x["start"], "end": x["end"], "url": x["url"], "cat": x["cat"], "tgt": x["tgt"] or "기존",
               "amt": x["amt"] / 10000, "ben": x["ben"], "apply": bool(x["apply"]), "dtl": 1, "web": 1} for x in web if x["end"] >= today]
    except Exception as e: print(f"[card] 검색 카드 이벤트 못 읽음: {e}", file=sys.stderr)
    if not L:   # 전부 실패하면 지난 값(끝난 것 빼고)
        today = time.strftime("%Y-%m-%d", time.gmtime(time.time() + 9 * 3600))
        return [x for x in old.get("cev") or [] if (x.get("end") or "9") >= today], old.get("cev_t")
    return L, int(time.time()) if fresh else old.get("cev_t")

CH_GO = {"네이버페이": "네이버페이 앱 → 금융 → 추천카드 → 캐시백 이벤트", "카카오페이": "카카오페이 앱 → 전체 → 이달의 카드 이벤트", "토스": "토스 앱 → 전체 → 카드 → 이달의 캐시백"}

def channels(ev):
    """네이버페이·카카오페이·토스 앱 행사: 앱 안에서만 보여서 공개 비교 글의 금액을 ev_web_check.py로 검사해 둔 것(card_ch.json)만 싣는다.
    행사가 매달 바뀌므로 지난달 금액은 버리고, 카드고릴라의 그 카드사 최고 행사가 기준일 뒤에 새로 시작했으면(월중 변경) 그것도 버린다."""
    import os
    L = json.load(open(os.path.join(os.environ["PRIV_DIR"], "card_ch.json"), encoding="utf-8"))
    now = time.gmtime(time.time() + 9 * 3600); mon = time.strftime("%Y-%m", now)
    last = time.strftime("%Y-%m-%d", time.gmtime(calendar.timegm((now.tm_year + now.tm_mon // 12, now.tm_mon % 12 + 1, 1, 0, 0, 0)) - 86400))
    start = {}
    for x in sorted((x for x in ev if x["src"] == "카드고릴라" and x.get("cash")), key=lambda x: x["cash"]):
        m = re.match(r"\D*(\d{2,4})\D+(\d{1,2})\D+(\d{1,2})", x.get("apply") or "")
        if m: start[x["co"]] = "%04d-%02d-%02d" % (int(m[1]) % 100 + 2000, int(m[2]), int(m[3]))
    out = []
    for x in L:
        if x["asof"][:7] != mon: continue
        if start.get(x["co"], "") > x["asof"]: print(f"[card] {x['co']} {x['ch']} 뺌: {start[x['co']]}에 행사가 바뀜", file=sys.stderr); continue
        o = {"src": x["ch"], "co": x["co"], "title": x["title"], "head": "%g만원" % (x["amt"] / 10000), "url": x["url"], "sum": "", "go": CH_GO[x["ch"]],
             "cash": x["amt"] / 10000, "plus": 0, "spend": None, "chk": [], "end": last, "asof": x["asof"], "ch": 1}
        if x.get("fee") is not None: o["feemin"] = o["feemax"] = x["fee"] / 10000
        out.append(o)
    return out

def main(path):
    out, fails = [], []
    for nm, f in (("카드고릴라", gorilla), ("뱅크샐러드", banksalad), ("아정당", ajd), ("카드사 홈페이지", naver)):
        try:
            v = f(); out += v
            if not v: raise ValueError("0개")
        except Exception as e:
            fails.append(nm); print(f"[card] {nm} 건너뜀: {type(e).__name__}: {e}", file=sys.stderr)
    if not out: sys.exit(1)
    try: old = json.load(open(path))
    except Exception: old = {}
    now = int(time.time())
    for x in out: x["at"] = now
    # 이번에 못 읽은 채널은 지난 값을 남긴다(끝난 것 빼고)
    today = time.strftime("%Y-%m-%d", time.gmtime(now + 9 * 3600))
    out += [x for x in old.get("ev", []) if x.get("src") in fails and (x.get("end") or "9") >= today]
    try:
        cev, cev_t = cardev(old, path)
    except Exception as e:
        print(f"[card] 카드사 이벤트 건너뜀: {type(e).__name__}: {e}", file=sys.stderr); cev, cev_t = old.get("cev") or [], old.get("cev_t")
    # 맥미니가 만든 이벤트 요약(ev_sum.py)을 붙인다
    import os
    sm = {x["url"]: x["sm"] for x in old.get("cev") or [] if "sm" in x}
    try: sm.update({x["url"]: x["sm"] for x in json.load(open(os.path.join(os.environ["PRIV_DIR"], "kr.json"))).get("evs") or [] if x["sm"].get("v", 0) >= (sm.get(x["url"]) or {}).get("v", 0)})
    except Exception as e: print(f"[card] 이벤트 요약 못 읽음: {e}", file=sys.stderr)
    for x in cev or []:
        if x.get("url") in sm: x["sm"] = sm[x["url"]]
    # 카드사 공식 게시판(cev) 중 신규 발급 캐시백으로 보이는 것도 "새로 발급" 비교에 넣는다.
    # 2026-12 정가거부 영상과 비교했을 때 공식 행사가 빠져 카드사별 최고가 낮게 나왔다.
    # 가전·렌탈·사업자·월 할인처럼 발급 캐시백이 아닌 것은 뺀다. 연회비·세부 조건은 게시판 목록에 없어서 원문 확인 표시를 단다
    seen = {x["url"] for x in out}
    for x in cev:
        if x.get("tgt") not in ("신규", "휴면") or (x.get("amt") or 0) < 5 or not 1 <= (x.get("spend") or 0) <= 100 or x.get("url") in seen: continue
        if x.get("cat") in ("금융·보험", "무이자 할부") or re.search(r"가전|렌탈|한샘|월\s*최대|BUSINESS|비즈니스|사업자|법인|체크|온라인몰|LGE|TMAP|해외|여행|항공|구매\s*시", x["title"]): continue
        out.append({"src": "카드사 공식", "co": x["co"], "title": x["title"][:60], "head": "최대 %g만원" % x["amt"], "url": x["url"],
                    "sum": "\n".join(v for v in (x.get("ben") or x["title"], x.get("cond")) if v), "cash": float(x["amt"]), "plus": 0, "spend": float(x["spend"]), "upto": True,
                    "chk": ["연회비·세부 조건 원문 확인"] + (["최근 몇 개월 이 카드사 결제 이력 없어야(원문 확인)"] if x.get("tgt") == "휴면" else []), "end": x.get("end") or None, "at": now, "official": 1})
    try: out += [dict(x, at=now) for x in channels(out)]
    except Exception as e: print(f"[card] 앱 발급 행사 못 읽음: {type(e).__name__}: {e}", file=sys.stderr)
    json.dump({"t": now, "ev": out, "cev": cev, "cev_t": cev_t}, open(path, "w"), ensure_ascii=False, separators=(",", ":"))
    print("카드 이벤트:", len(out), "개", {s: sum(1 for x in out if x["src"] == s) for s in ("카드고릴라", "뱅크샐러드", "아정당", "카드사 홈페이지", "카드사 공식", "네이버페이", "카카오페이", "토스")}, "/ 카드사 게시판:", len(cev), "개(상세 읽음", sum(1 for x in cev if x.get("dtl")), ")")

if __name__ == "__main__":
    main(sys.argv[1])
