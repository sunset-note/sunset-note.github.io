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

def main():
    new = json.load(open(sys.argv[1], encoding="utf-8"))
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
