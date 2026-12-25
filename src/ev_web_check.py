# 웹 검색으로 찾은 증권사 이벤트(NH·한투·하나·LS·키움·SK)를 검사해서 저장한다. 이 회사들은 홈페이지 자동 수집을 막아 두어서 검색 결과로만 찾는다.
# 사용: python3 ev_web_check.py <새로 찾은 목록.json>
#   목록: [{"co","title","start"(모르면 ""),"end","ben","cat","tgt","amt","how","apply","url"}]
# 저장: PRIV_DIR(기본 ~/Library/Application Support/sunset-site/private)/ev_web.json → rate.py가 증권사 이벤트에 합친다.
# 이번에 다시 안 잡힌 것도 마감 전이면 두되, 21일 넘게 한 번도 안 잡히면 버린다.
import datetime as dt, json, os, re, sys, time
# 홈페이지를 직접 수집하는 회사는 넣지 않는다(수집이 실패한 날 검색 항목만 남고 지난 값이 사라진다)
CO = {"NH투자증권", "한국투자증권", "하나증권", "LS증권", "키움증권", "SK증권"}
CAT = {"계좌개설", "국내주식", "해외주식", "연금·ISA", "금융상품", "이전·입고", "파생", "기타"}
# 카드사(홈페이지를 자동으로 못 읽는 곳)도 같은 목록에 섞어 넣으면 private/card_web.json으로 나눠 저장한다 → card.py가 카드 회원 혜택에 합친다
CARD = {"신한카드", "삼성카드", "IBK기업은행"}
CCAT = {"해외·여행", "쇼핑·생활", "생활요금·구독", "문화·레저", "응모·챌린지", "기타", "무이자 할부", "금융·보험"}
# 네이버페이·카카오페이·토스 앱의 카드 발급 행사(공개 비교 글에서 찾은 금액) → private/card_ch.json → card.py가 '새로 발급'에 합친다
#   {"co","ch","title"(카드 이름),"amt"(1차 혜택, 원),"fee"(연회비 원, 모르면 null),"asof"(금액 기준일),"url"}
CH = {"네이버페이", "카카오페이", "토스"}
CHCO = CARD | {"KB국민카드", "현대카드", "롯데카드", "우리카드", "하나카드", "NH농협카드", "BC 바로카드"}
P = os.path.join(os.environ.get("PRIV_DIR") or os.path.expanduser("~/Library/Application Support/sunset-site/private"), "ev_web.json")
today = (dt.datetime.utcnow() + dt.timedelta(hours=9)).date()

def day(s): return dt.date(*map(int, re.fullmatch(r"(\d{4})-(\d\d)-(\d\d)", s).groups()))

def check(x):
    card = x.get("co") in CARD
    if x.get("co") not in CO and not card: return "회사 이름이 목록에 없음"
    t = (x.get("title") or "").strip()
    if not 4 <= len(t) <= 60: return "제목 길이(4~60자)"
    try: e = day(x.get("end") or "")
    except Exception: return "마감일이 없거나 형식이 다름"
    if e < today: return "이미 끝남"
    if e > today + dt.timedelta(days=500): return "마감일이 너무 멂"
    if x.get("start"):
        try: s = day(x["start"])
        except Exception: return "시작일 형식"
        if s > e or s < today - dt.timedelta(days=900): return "시작일이 이상함"
    if not re.match(r"https?://[\w.-]+/", x.get("url") or ""): return "출처 주소 없음"
    if x.get("cat") not in (CCAT if card else CAT): return "분야 이름"
    if x.get("tgt", "") not in ("", "신규", "휴면", "기존") or x.get("how", "") not in ("", "전원", "추첨", "선착순"): return "대상·방식 값"
    if len(x.get("ben") or "") > 160: return "혜택 설명은 160자까지(원문을 옮기지 말고 짧게 요약)"
    if not isinstance(x.get("amt", 0), int) or not 0 <= x.get("amt", 0) <= 10**8: return "금액(원, 정수)"

def check_ch(x):
    if x.get("ch") not in CH or x.get("co") not in CHCO: return "채널·카드사 이름"
    if not 2 <= len((x.get("title") or "").strip()) <= 40: return "카드 이름 길이"
    if not isinstance(x.get("amt"), int) or not 10000 <= x["amt"] <= 500000: return "금액(원, 1만~50만). 해외·리볼빙까지 다 채운 최대 금액은 넣지 않는다"
    if x.get("fee") is not None and (not isinstance(x["fee"], int) or not 0 <= x["fee"] <= 10**6): return "연회비(원)"
    try: a = day(x.get("asof") or "")
    except Exception: return "금액 기준일 형식"
    if a > today or (a.year, a.month) != (today.year, today.month): return "이번 달 금액이 아님(행사가 매달 바뀜)"
    if not re.match(r"https?://[\w.-]+/", x.get("url") or ""): return "출처 주소 없음"

def save_ch(new):
    p = os.path.join(os.path.dirname(P), "card_ch.json")
    try: old = json.load(open(p, encoding="utf-8"))
    except Exception: old = []
    out = {(x["co"], x["ch"], x["title"]): x for x in old if not check_ch(x)}
    for x in new:
        w = check_ch(x)
        if w: print("뺌:", x.get("co"), x.get("ch"), x.get("title"), "—", w); continue
        r = {k: x.get(k) for k in ("co", "ch", "title", "amt", "fee", "asof", "url")}; r["title"] = r["title"].strip()
        o = out.get((r["co"], r["ch"], r["title"]))
        if not o or r["asof"] >= o["asof"]: out[(r["co"], r["ch"], r["title"])] = r
    os.makedirs(os.path.dirname(p), exist_ok=True)
    json.dump(sorted(out.values(), key=lambda x: (x["co"], x["ch"])), open(p + ".tmp", "w", encoding="utf-8"), ensure_ascii=False, indent=1); os.replace(p + ".tmp", p)
    print("발급 채널 저장", len(out), {c: sum(x["ch"] == c for x in out.values()) for c in sorted(CH)})

# 빗썸·디지털엑스 이벤트 기간(공지 본문을 자동으로 못 읽는 곳) → private/cx_per.json → cx_per.py가 채운다
#   {"cx": 공지 주소(cx_todo.json에 있는 그대로), "start"(모르면 ""), "end"(별도 공지까지면 "상시"), "url": 출처}
def save_cx(new):
    d = os.path.dirname(P)
    try: todo = {x["cx"]: x for x in json.load(open(os.path.join(d, "cx_todo.json"), encoding="utf-8"))}
    except Exception: todo = {}
    try: K = json.load(open(os.path.join(d, "cx_per.json"), encoding="utf-8"))
    except Exception: K = {}
    n = 0
    for x in new:
        t, w = todo.get(x.get("cx")), None
        if not t: w = "cx_todo.json에 없는 공지 주소"
        elif not re.match(r"https?://[\w.-]+/", x.get("url") or ""): w = "출처 주소 없음"
        else:
            try:
                p = day(t["pub"])
                if x.get("start") and abs((day(x["start"]) - p).days) > 31: w = "시작일이 게시일과 너무 멂(지난 회차일 수 있음)"
                if x.get("end") != "상시" and not p <= day(x.get("end") or "") <= p + dt.timedelta(days=200): w = "마감일이 게시일과 안 맞음(지난 회차일 수 있음)"
            except Exception: w = "날짜 형식"
        if w: print("뺌: 코인", x.get("cx"), "—", w); continue
        o = x["end"] == "상시"
        K[x["cx"]] = dict({"start": x.get("start") or "", "end": "" if o else x["end"], "src": x["url"], "title": t["title"]}, **({"open": 1} if o else {})); n += 1
    if n:
        q = os.path.join(d, "cx_per.json"); json.dump(K, open(q + ".tmp", "w", encoding="utf-8"), ensure_ascii=False, indent=1); os.replace(q + ".tmp", q)
    print("코인 이벤트 기간 저장", n)

def main():
    new = json.load(open(sys.argv[1], encoding="utf-8"))
    cx = [x for x in new if x.get("cx")]; new = [x for x in new if not x.get("cx")]
    if cx: save_cx(cx)
    h = [x for x in new if x.get("ch")]; new = [x for x in new if not x.get("ch")]
    if h: save_ch(h)
    c = [x for x in new if x.get("co") in CARD]; b = [x for x in new if x.get("co") not in CARD]
    if b: save(b, P, CO)
    if c: save(c, os.path.join(os.path.dirname(P), "card_web.json"), CARD)

def save(new, P, CO):
    try: old = json.load(open(P, encoding="utf-8"))
    except Exception: old = []
    key = lambda x: (x["co"], re.sub(r"\W", "", x["title"]))
    now, out, bad = int(time.time()), {}, 0
    for x in old:
        if day(x["end"]) >= today and now - x.get("at", 0) < 21 * 86400: out[key(x)] = x
    n = 0
    for x in new:
        w = check(x)
        if w: bad += 1; print("뺌:", x.get("co"), x.get("title"), "—", w); continue
        r = {k: x.get(k, d) for k, d in (("co", ""), ("title", ""), ("start", ""), ("end", ""), ("url", ""), ("cat", ""), ("tgt", ""), ("ben", ""), ("amt", 0), ("how", ""), ("apply", None))}
        r.update(title=x["title"].strip(), at=now, web=1); out[key(r)] = r; n += 1
    L = sorted(out.values(), key=lambda x: (x["co"], x["end"]))
    if not L: sys.exit("남은 이벤트가 없어 저장하지 않음")
    os.makedirs(os.path.dirname(P), exist_ok=True)
    json.dump(L, open(P + ".tmp", "w", encoding="utf-8"), ensure_ascii=False, indent=1); os.replace(P + ".tmp", P)
    print(f"저장 {len(L)}개 (이번에 확인 {n}, 이전 것 유지 {len(L) - n}, 뺌 {bad})", {c: sum(x["co"] == c for x in L) for c in sorted(CO)})

if __name__ == "__main__": main()
