# 38커뮤니케이션에서 공모주 청약일정·신규상장 수집 -> ipo.json
import os, re, sys, json, math, time, html, urllib.request, datetime as dt

BASE = os.environ.get("FUND_BASE", "https://www.38.co.kr/html/fund/")
OUT = sys.argv[1] if len(sys.argv) > 1 else "ipo.json"
KST = dt.timezone(dt.timedelta(hours=9))
TODAY = dt.datetime.now(KST).date()  # GitHub 서버(UTC)에서도 한국 날짜로
CUT = TODAY - dt.timedelta(days=380)  # 최근 1년 통계용
HCUT = dt.date(2021, 1, 1)  # 상장 결과 통계: 균등배정 도입(2021) 이후

BROKERS = [("한국투자", "한투"), ("미래에셋", "미래"), ("NH", "NH"), ("대신", "대신"), ("KB", "KB"),
           ("삼성", "삼성"), ("신한", "신한"), ("키움", "키움"), ("하나", "하나"), ("유안타", "유안타"),
           ("DB", "DB"), ("교보", "교보"), ("IBK", "IBK"), ("신영", "신영"), ("SK", "SK"),
           ("한화", "한화"), ("유진", "유진"), ("아이엠", "iM"), ("iM", "iM"), ("하이투자", "iM"),
           ("LS", "LS"), ("이베스트", "LS"), ("현대차", "현대차"), ("BNK", "BNK"), ("상상인", "상상인"),
           ("케이프", "케이프"), ("부국", "부국"), ("다올", "다올"), ("메리츠", "메리츠"), ("우리투자", "우리"),
           ("토스", "토스"), ("카카오", "카카오"), ("한양", "한양"), ("코리아에셋", "코리아에셋"), ("흥국", "흥국")]


def short(name):
    for k, v in BROKERS:
        if k in name:
            return v
    return name.replace("증권", "").replace("투자", "").strip()


def get(url):
    for i in range(3):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
            b = urllib.request.urlopen(req, timeout=20).read()
            time.sleep(0.4)
            return b.decode("euc-kr", "ignore")
        except Exception:
            time.sleep(2)
    raise RuntimeError("fetch fail " + url)


def text(s):
    return html.unescape(re.sub(r"<[^>]+>", " ", s)).replace("\xa0", " ").strip()


def num(s):
    s = re.sub(r"[^\d.\-]", "", s or "")
    try:
        return float(s) if s not in ("", "-", ".") else None
    except ValueError:
        return None


def d(s):
    return dt.date(*map(int, re.split(r"[./]", s)))


def rows(h, summary):
    i = h.find(summary)
    j = h.find("</table>", h.find("<tbody", i))
    for r in re.findall(r"<tr[^>]*>(.*?)</tr>", h[i:j], re.S):
        tds = re.findall(r"<td[^>]*>(.*?)</td>", r, re.S)
        m = re.search(r"no=(\d+)", r)
        if m and len(tds) >= 6:
            yield int(m.group(1)), [text(t) for t in tds]


# 1) 청약일정 (o=k)
sched = {}
for p in range(1, 60):
    h = get(BASE + "index.htm?o=k&page=%d" % p)
    old = False
    for no, t in rows(h, 'summary="공모주 청약일정"'):
        m = re.match(r"(\d{4})\.(\d\d)\.(\d\d)~(\d\d)\.(\d\d)", t[1].replace(" ", ""))
        if not m:
            continue
        y, a, b, c, e = map(int, m.groups())
        s = dt.date(y, a, b)
        en = dt.date(y + (1 if c < a else 0), c, e)
        sched[no] = dict(no=no, name=re.sub(r"\s+", " ", t[0]), sub=[s.isoformat(), en.isoformat()], price=num(t[2]),
                         band=t[3], comp=t[4] or None,
                         brokers=[short(x) for x in re.split(r"[,/]", t[5]) if x.strip()])
        if en < HCUT:
            old = True
    if old:
        break

# 2) 신규상장 (o=nw): 상장일·공모가·시초가·첫날종가
listed = {}
for p in range(1, 60):
    h = get(BASE + "index.htm?o=nw&page=%d" % p)
    old = False
    for no, t in rows(h, "신규상장일"):
        try:
            ld = d(t[1])
        except Exception:
            continue
        listed[no] = dict(no=no, name=re.sub(r"\s+", " ", t[0]), list=ld.isoformat(), price=num(t[4]),
                          open=num(t[6]), close=num(t[8]))
        if ld < HCUT:
            old = True
    if old:
        break

# 38이 표 없는 200 페이지(점검·차단)를 주면 위 두 목록이 비고, 그대로 쓰면 공모주 탭·캘린더가 통째로 비어 버린다.
# 평소 상장 이력은 수백 건이므로 그보다 훨씬 적으면 실패로 끝내 기존 ipo.json·cal.json을 유지한다(build.sh가 페이지 갱신을 건너뜀)
if not sched or len(listed) < 100:
    sys.exit("ipo: 38 표를 못 읽음(청약 %d건, 상장 %d건) — 점검·차단 페이지로 보임" % (len(sched), len(listed)))

# 2b) 수요예측 결과 (o=r1): 기관경쟁률·의무보유확약·주간사
demand = {}
for p in range(1, 60):
    h = get(BASE + "index.htm?o=r1&page=%d" % p)
    old = False
    for no, t in rows(h, "의무보유"):
        if len(t) < 8:
            continue
        # 기관경쟁률은 "714.52:1" 또는 ":1" 없이 "714.52"로 나온다
        demand[no] = dict(inst=num(t[5].split(":")[0]) if re.search(r"\d", t[5]) else None, lock=num(t[6]),
                          brokers=[short(x) for x in re.split(r"[,/]", t[7]) if x.strip()])
        try:
            if d(t[1]) < HCUT - dt.timedelta(days=40):
                old = True
        except Exception:
            pass
    if old:
        break

def parse_float(t):
    """38 상세 텍스트에서 '공모후 유통가능 물량' 표 합계 행 → {total, shares, pct} (주식 수: 공모전, 공모후, 매각제한, 유통가능 순)"""
    i = t.find("공모후 유통가능")
    if i < 0: return None
    j = t.find("5.요약재무제표", i); sec = t[i:j if j > 0 else i + 30000]
    m = None
    for m in re.finditer(r"(합\s*계|총\s*계)", sec): pass
    if not m: return None
    nums = [int(x.replace(",", "")) for x in re.findall(r"(?<![\d.])(\d{1,3}(?:,\d{3})+|\d{4,})(?![\d.%])", sec[m.end():m.end() + 300])]
    if len(nums) < 4: return None
    pre, post, lock, fl = nums[:4]
    if post < pre or abs(lock + fl - post) > post * 0.02: return None
    return dict(total=post, shares=fl, pct=round(fl / post * 100, 2))


# 3) 다가오는 종목 상세: 상장일, 주간사별 배정, 기관경쟁률, 확약
def detail(no):
    t = text(get(BASE + "?o=v&no=%d&l=&page=1" % no))
    t = re.sub(r"\s+", " ", t)
    o = {}
    m = re.search(r"수요예측일 (\d{4}\.\d\d\.\d\d) ~ (\d{4}\.\d\d\.\d\d)", t)
    o["fc"] = [d(m.group(1)).isoformat(), d(m.group(2)).isoformat()] if m else None
    m = re.search(r"환불일 (\d{4}\.\d\d\.\d\d)", t)
    o["refund"] = d(m.group(1)).isoformat() if m else None
    m = re.search(r"상장일 (\d{4}\.\d\d\.\d\d)", t)
    o["list"] = d(m.group(1)).isoformat() if m else None
    m = re.search(r"시장구분 (\S+)", t)
    o["market"] = m.group(1) if m else None
    m = re.search(r"기관경쟁률 ([\d,.]+)(?::1)?", t)
    o["inst"] = num(m.group(1)) if m else None
    m = re.search(r"의무보유확약 ([\d.]+)%", t)
    o["lock"] = num(m.group(1)) if m else None
    m = re.search(r"청약증거금율 : (\d+)% 청약 최고한도", t)
    o["margin"] = num(m.group(1)) if m else 50
    m = re.search(r"주간사 (.*?) 주요일정", t)
    bk = []
    if m:
        g = m.group(1)
        if "인수회사" in g:  # 공동주관: 인수회사별 표
            g = g.split("기타", 1)[1]
            pat = r"(\S+?(?:증권|금융투자))\s+([\d,]+)(?:\s*~\s*[\d,]+)?\s*주\s+([\d,]+\s*~\s*[\d,]+|[\d,]+|-)\s*주"
            for name, sh, lim in re.findall(pat, g):
                bk.append(dict(name=short(name), shares=int(num(sh) or 0), limit=lim.replace(" ", "")))
        else:
            for name, sh, lim in re.findall(r"(\S+?(?:증권|금융투자))\s*주식수:\s*([\d,]+)[^/]*/\s*청약한도:\s*([\d,~\- ]+?)\s*주", g):
                bk.append(dict(name=short(name), shares=int(num(sh) or 0), limit=lim.replace(" ", "")))
    o["alloc"] = bk
    # 공모후 유통가능 물량(증권신고서 표의 합계 행): 상장주식수, 유통가능 주식수·비율
    o["float"] = parse_float(t)
    m = re.search(r"기관투자자등\s+([\d,]+)\s*주", t)
    o["instAlloc"] = int(num(m.group(1))) if m else None
    # 대어 판정용: 총공모주식수, 상장 후 주식 수(유통 표 합계, 없으면 자본금 ÷ 액면가 + 신주)
    g = lambda p: (lambda x: int(num(x.group(1)) or 0) if x else 0)(re.search(p, t))
    cap, par, new = g(r"자본금 ([\d,]+) \(백만원\)"), g(r"액면가 ([\d,]+) 원"), g(r"신주모집 : ([\d,]+) 주")
    o["offer"] = g(r"총공모주식수 ([\d,]+) 주") or None
    o["shares"] = (o["float"] or {}).get("total") or (round(cap * 1e6 / par) + new if cap and par else None)
    return o


up = []
for no, s in sched.items():
    en = dt.date.fromisoformat(s["sub"][1])
    li = listed.get(no)
    if en >= TODAY - dt.timedelta(days=21) or (li and dt.date.fromisoformat(li["list"]) >= TODAY):
        s.update(detail(no))
        if li:
            s["list"] = s.get("list") or li["list"]
        up.append(s)
up.sort(key=lambda x: x["sub"][0])

# 수요예측 결과가 38에 아직 없으면 DART [발행조건확정] 증권신고서 값을 쓴다(dart_fc.py). 38에 올라오면 38 값 우선
try:
    FC = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "dart_fc.json"), encoding="utf-8"))
except Exception:
    FC = {}
for s in up:
    f = FC.get(str(s["no"]))
    if f and s.get("inst") is None:
        s["inst"] = f["inst"]; s["fcsrc"] = "DART"
        if f.get("lock") is not None: s["lock"] = f["lock"]
        if f.get("price") and not s.get("price"): s["price"] = f["price"]

# 확약·유통가능물량 변화 기록: 매일 값을 저장해 두고 처음 값과 비교한다
TRACK = os.path.join(os.path.dirname(os.path.abspath(__file__)), "ipo_track.json")
try:
    track = json.load(open(TRACK))
except Exception:
    track = {}
for s in up:
    if s.get("inst") is None:
        continue
    h = track.setdefault(str(s["no"]), [])
    cur = [TODAY.isoformat(), s.get("lock"), (s.get("float") or {}).get("shares")]
    if not h or h[-1][1:] != cur[1:]:
        h.append(cur)
    s["hist"] = h
json.dump(track, open(TRACK, "w"), ensure_ascii=False)

hist = []
for no, l in listed.items():
    s = sched.get(no, {})
    dm = demand.get(no, {})
    l["brokers"] = s.get("brokers") or dm.get("brokers", [])
    l["sub"] = s.get("sub")
    l["inst"], l["lock"] = dm.get("inst"), dm.get("lock")
    l["comp"] = num((s.get("comp") or "").split(":")[0]) if re.search(r"\d", s.get("comp") or "") else None
    if l["list"] >= HCUT.isoformat():
        hist.append(l)
hist.sort(key=lambda x: x["list"], reverse=True)

# 대어: 예상 시가총액 1조 원 이상 또는 공모금액 2,000억 원 이상(공모가가 정해지기 전에는 희망가 상단으로 계산). 스팩·리츠·인프라펀드는 뺀다.
# 상장한 종목의 값은 ipo_big.json에 남겨 지난 대어 성적을 낼 때 쓴다: 번호 -> [시총(억), 공모금액(억)]
FUNDISH = re.compile(r"스팩|기업인수목적|리츠|인프라|투융자")
BIG_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "ipo_big.json")
try:
    bigc = json.load(open(BIG_PATH))
except Exception:
    bigc = {}
isbig = lambda name, v: bool(v and not FUNDISH.search(name) and ((v[0] or 0) >= 10000 or (v[1] or 0) >= 2000))
for s in up:
    px = s.get("price") or num((s.get("band") or "").split("~")[-1])
    sh, of = s.pop("shares", None), s.pop("offer", None)
    if px and (sh or of):
        s["mc"], s["amt"] = round(sh * px / 1e8) if sh else None, round(of * px / 1e8) if of else None
        bigc[str(s["no"])] = [s["mc"], s["amt"]]
        if isbig(s["name"], bigc[str(s["no"])]): s["big"] = 1
for x in hist:
    if x["list"] >= "2023-06-26" and isbig(x["name"], bigc.get(str(x["no"]))): x["big"] = 1
json.dump(bigc, open(BIG_PATH, "w"), separators=(",", ":"))

# 대어 후보: 상장 심사를 통과했거나 받는 중인 코스피 기업(청약일 미정). 공모가가 없어 시총을 못 재므로 코스피 심사 기업을 후보로 본다.
# 승인 목록(key=1)은 통과 뒤 6개월, 청구 목록(key=2)은 1년 안의 것만. 읽기에 실패하면 지난번 목록을 쓴다
CAND_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "ipo_cand.json")
base = lambda n: re.sub(r"\(.*?\)|\s", "", n)


def candidates():
    seen, out, n = {base(s["name"]) for s in up} | {base(x["name"]) for x in listed.values()}, {}, 0
    for key, days in ((1, 183), (2, 365)):
        for p in range(1, 6):
            h = get(BASE.replace("/fund/", "/ipo/") + "ipo.htm?key=%d&page=%d" % (key, p))
            k = 0
            for r in re.findall(r"<tr[^>]*>(.*?)</tr>", h, re.S):
                t = [re.sub(r"\s+", " ", text(c)) for c in re.findall(r"<td[^>]*>(.*?)</td>", r, re.S)]
                if len(t) != 8 or not re.fullmatch(r"\d{4}/\d\d/\d\d", t[0]):
                    continue
                k += 1
                when = d(t[0]); nm = re.sub(r"\s*\(유가\)", "", t[1])
                if "(유가)" not in t[1] or FUNDISH.search(nm) or (key == 2 and re.search("미승인|철회|기각", t[2])) or when < TODAY - dt.timedelta(days=days) or base(nm) in seen or base(nm) in out:
                    continue
                out[base(nm)] = dict(name=nm, ok=key == 1, date=when.isoformat(), sales=round((num(t[4]) or 0) / 100) or None,
                                     brokers=[b for b in dict.fromkeys(short(x) for x in t[6].split(",") if x.strip()) if b in KNOWN])
            n += k
            if not k:
                break
    if not n:
        raise RuntimeError("심사 목록을 못 읽음")
    return list(out.values())


KNOWN = {v for _, v in BROKERS}
try:
    cand = candidates()
    json.dump(cand, open(CAND_PATH, "w"), ensure_ascii=False, separators=(",", ":"))
except Exception as e:
    print("ipo: 대어 후보를 못 읽어 지난 목록을 씀 —", e, file=sys.stderr)
    try:
        cand = json.load(open(CAND_PATH))
    except Exception:
        cand = []

# 점수(0~100): 기관경쟁률·확약·상장일 유통금액(확약분 제외)이 비슷한 과거 종목의 시초가 성적으로 매긴다.
# 2023.6.26 이후 상장(스팩 제외)을 비교 대상으로, 개편(2025-07-15) 이후 종목은 2배 가중.
# 상장 결과의 점수는 그 종목 상장 전에 나온 결과만으로 계산해 실제로 맞았는지 확인할 수 있게 한다.
FC_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "float_cache.json")
try:
    fcache = json.load(open(FC_PATH))
except Exception:
    fcache = {}
for s in up:
    f = s.get("float")
    if f and f.get("shares"):
        fcache[str(s["no"])] = dict(f, instAlloc=s.get("instAlloc"))
json.dump(fcache, open(FC_PATH, "w"), ensure_ascii=False)


def flt(x):
    f = fcache.get(str(x["no"])) or {}
    if not f.get("shares") or not x.get("price"):
        return None
    return (f["shares"] - round((f.get("instAlloc") or 0) * (x.get("lock") or 0) / 100)) * x["price"] / 1e8


def feat(x):
    fl = flt(x)
    return (math.log10(max(x["inst"], 1)), math.log10(1 + (x.get("lock") or 0)), None if fl is None else math.log10(max(fl, 10)))


SC_BASE = [x for x in hist if x["list"] >= "2023-06-26" and "스팩" not in x["name"] and x.get("inst") is not None and x.get("price") and x.get("open")]
for x in SC_BASE:
    x["_f"] = feat(x)


def score(u, pool):
    if u.get("inst") is None or len(pool) < 30:
        return None
    fu, ds = feat(u), []
    for x in pool:
        fx = x["_f"]
        d = ((fu[0] - fx[0]) / 0.35) ** 2 + ((fu[1] - fx[1]) / 0.25) ** 2
        d += ((fu[2] - fx[2]) / 0.3) ** 2 if fu[2] is not None and fx[2] is not None else 0.5
        ds.append((math.exp(-d / 2) * (2 if x["list"] >= "2025-07-15" else 1), x["open"] / x["price"] - 1))
    sw = sum(w for w, _ in ds)
    win = sum(w for w, r in ds if r > 0) / sw
    acc = 0
    for w, r in sorted(ds, key=lambda t: t[1]):
        acc += w
        if acc >= sw / 2:
            med = r
            break
    raw = 0.4 * win * 100 + 0.6 * max(0, min(100, 50 + 25 * math.log2(max(1 + med, 0.05))))
    return max(0, min(100, round((raw - 40) / 55 * 100)))


for s in up:
    s["score"] = None if "스팩" in s["name"] else score(s, SC_BASE)
    # 청약 뒤 확약이 늘면(상장일 매물 감소) 점수도 오른다. 처음 기록한 확약으로 매긴 점수를 같이 남겨 변화를 보여 준다
    h = [x for x in s.get("hist") or [] if x[1] is not None]
    if s["score"] is not None and h and h[0][1] != s.get("lock"):
        s["lock0"], s["score0"] = h[0][1], score(dict(s, lock=h[0][1]), SC_BASE)
for x in hist:
    if x.get("inst") is not None and x["list"] >= "2023-06-26" and "스팩" not in x["name"]:
        x["score"] = score(x, [y for y in SC_BASE if y["list"] < x["list"]])
for x in SC_BASE:
    del x["_f"]
    fl = flt(x)
    if fl is not None:
        x["fl"] = round(fl, 1)

json.dump(dict(asof=dt.datetime.now(KST).strftime("%Y-%m-%d %H:%M"), upcoming=up, listed=hist, cand=cand),
          open(OUT, "w"), ensure_ascii=False, separators=(",", ":"))
print("ipo: upcoming %d, listed %d (inst %d)" % (len(up), len(hist), sum(1 for x in hist if x["inst"])))
