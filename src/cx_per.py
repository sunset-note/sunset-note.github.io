# 코인 이벤트 기간 채우기. 빗썸은 공지 본문을 자동으로 못 읽게 막아 두어 제목·게시일만 온다(막힌 곳은 읽지 않는다).
#   1) 이코노미블록 '크립토 이벤트' 기사(robots.txt가 허용, 요청 사이 5초)에 적힌 종료일
#   2) 매일 아침 웹 검색이 찾은 기간(ev_web_check.py가 검사해 같은 파일에 저장)
#   3) '원화마켓 추가 기념' 이벤트는 기간이 확인된 5건이 모두 게시 2~3일 뒤 끝났다(2026-11~12) → 기간을 모르면 7일 뒤 목록에서 뺀다
# 저장: PRIV_DIR/cx_per.json {공지 주소: {start, end, open(별도 공지까지), src, title}}. 아직 모르는 것은 cx_todo.json
import datetime as dt, html, json, os, re, sys, time, urllib.request
from email.utils import parsedate_to_datetime

UA = {"User-Agent": "Mozilla/5.0 (sunset-note rate collector)"}
FEED = "https://economybloc.com/article/category/crypto-events/feed/"
LIST_EV = re.compile(r"원화\s*마켓\s*추가\s*기념")
COMMON = {"이벤트", "빗썸", "빗썸이", "빗썸으로", "상당", "원화마켓", "추가", "기념", "에어드랍", "리워드", "리워드를", "드립니다", "진행", "최대", "1억원", "2억원", "거래", "감사", "2026년", "2027년"}

def _get(u):
    with urllib.request.urlopen(urllib.request.Request(u, headers=UA), timeout=20) as r: return r.read().decode("utf-8", "replace")

def _day(s, pub):
    """'11월 21일 23:59' → 날짜. 연도는 기사 날짜 기준, 여섯 달 넘게 앞이면 다음 해"""
    m = re.search(r"(?:(20\d\d)년\s*)?(\d{1,2})월\s*(\d{1,2})일", s or "")
    if not m: return ""
    try:
        d = dt.date(int(m.group(1) or pub.year), int(m.group(2)), int(m.group(3)))
        if not m.group(1) and (pub - d).days > 180: d = d.replace(year=d.year + 1)
        return d.isoformat()
    except ValueError: return ""

def parse(h, pub):
    end = re.search(r"이벤트 종료</span>\s*<b>([^<]*)", h)
    per = re.search(r'eb-evt__per">\s*기간([^<~]*)~', h)
    return (_day(per.group(1), pub) if per else ""), (_day(end.group(1), pub) if end else "")

def _words(t): return {w for w in re.findall(r"[가-힣A-Za-z0-9]{2,}", t) if w not in COMMON}

def same(title, pub, ft, fd):
    """공지와 기사가 같은 이벤트인지: 날짜가 가깝고, 코인 기호가 같거나(둘 다 있을 때) 특징 단어가 2개 이상 같음"""
    if not -1 <= (fd - pub).days <= 8: return False
    a, b = (set(re.findall(r"\(([A-Z0-9]{2,12})\)", t)) for t in (title, ft))
    if a or b: return bool(a & b) and bool(LIST_EV.search(title)) == bool(LIST_EV.search(ft))
    return len(_words(title) & _words(ft)) >= 2

def feed():
    out = []
    for it in re.findall(r"(?s)<item>.*?</item>", _get(FEED)):
        t, u, p = (re.search(r"(?s)<%s>(.*?)</%s>" % (k, k), it) for k in ("title", "link", "pubDate"))
        if t and u and p and html.unescape(t.group(1)).startswith("빗썸") and u.group(1).startswith("https://economybloc.com/article/"):
            out.append((html.unescape(t.group(1)), u.group(1), (parsedate_to_datetime(p.group(1)) + dt.timedelta(hours=9)).date()))
    return out

def load(p, d):
    try: return json.load(open(p, encoding="utf-8"))
    except Exception: return d

def save(p, v):
    json.dump(v, open(p + ".tmp", "w", encoding="utf-8"), ensure_ascii=False, indent=1); os.replace(p + ".tmp", p)

def fill(v, priv, today, net=True):
    """기간을 채우고, 끝난 것은 뺀 목록을 돌려준다"""
    P = os.path.join(priv, "cx_per.json"); K = load(P, {}); T = dt.date.fromisoformat(today)
    need = [x for x in v if x.get("x") == "빗썸" and not x.get("end") and x.get("url") not in K and x.get("pub")]
    if need and net:
        try:
            F, n = feed(), 0
            for x in need:
                hit = next((f for f in F if same(x["title"], dt.date.fromisoformat(x["pub"]), f[0], f[2])), None)
                if not hit or n >= 5: continue
                time.sleep(5); n += 1
                s, e = parse(_get(hit[1]), hit[2])
                if e and e >= x["pub"]: K[x["url"]] = {"start": s, "end": e, "src": hit[1], "title": x["title"]}
            if n: save(P, K)
        except Exception as e: print("[cx_per] 이코노미블록 건너뜀: %s" % str(e)[:150], file=sys.stderr)
    out = []
    for x in v:
        k = K.get(x.get("url"))
        if k and not x.get("end"):
            x = dict(x, end=k.get("end") or "", psrc=k.get("src") or "")
            if k.get("start"): x["start"] = k["start"]
            if k.get("open") and not x["end"]: x["open"] = 1
        if re.search(r"\((종료\s*안내|지급\s*완료|이벤트\s*종료)\)", x.get("title", "")): continue
        if x.get("end") and x["end"] < today: continue
        if x.get("x") == "빗썸" and not x.get("end") and not x.get("open") and x.get("pub") and LIST_EV.search(x["title"]):
            if (T - dt.date.fromisoformat(x["pub"])).days >= 7: continue
            x = dict(x, short=1)
        out.append(x)
    save(os.path.join(priv, "cx_todo.json"), [{"cx": x["url"], "title": x["title"], "pub": x.get("pub", "")} for x in out if x.get("x") in ("빗썸", "디지털엑스") and not x.get("end") and not x.get("open")])
    return out
