# 미국·한국 시가총액 상위 10개와 1년 주가 흐름을 모아 mcap.json을 만든다.
# 미국 순위: companiesmarketcap.com CSV(미국 기업만), 한국 순위: 후보는 companiesmarketcap 한국 목록,
# 시총은 OpenDART 보통주 발행주식 수 x 야후 현재가로 직접 계산(우선주 제외, 네이버는 robots.txt가 막아 쓰지 않음). 주식 수는 src/kr_shares.json에 7일 보관.
# p는 순위 출처가 시총을 잴 때 쓴 가격(페이지가 오늘 가격으로 시총을 다시 맞출 때 기준).
# 주가 흐름: 야후 차트 일봉 1년. 페이지는 이 파일로 순위·크기를 그리고, 오늘 시세는 워커로 따로 받아 덮어쓴다.
# 실패하면 기존 파일을 그대로 둔다(빈 값으로 덮지 않음).
import csv, datetime, io, json, os, re, sys, time, urllib.parse, urllib.request, zipfile

UA = {"User-Agent": "Mozilla/5.0"}   # 전체 브라우저 문자열을 쓰면 야후가 429로 막는다
def get(u, t=30):
    for i in range(3):
        try:
            with urllib.request.urlopen(urllib.request.Request(u, headers=UA), timeout=t) as r:
                return r.read()
        except Exception as e:
            err = e; time.sleep(3)
    raise err

KO = {"AAPL": "애플", "MSFT": "마이크로소프트", "GOOG": "알파벳(구글)", "GOOGL": "알파벳(구글)", "NVDA": "엔비디아", "AMZN": "아마존",
      "META": "메타", "TSLA": "테슬라", "AVGO": "브로드컴", "BRK-B": "버크셔 해서웨이", "LLY": "일라이 릴리", "JPM": "JP모건",
      "WMT": "월마트", "V": "비자", "ORCL": "오라클", "MA": "마스터카드", "XOM": "엑슨모빌", "NFLX": "넷플릭스", "COST": "코스트코",
      "SPCX": "스페이스X", "PLTR": "팔란티어", "JNJ": "존슨앤드존슨", "HD": "홈디포", "PG": "P&G", "UNH": "유나이티드헬스",
      "ABBV": "애브비", "AMD": "AMD", "BAC": "뱅크오브아메리카", "KO": "코카콜라", "CRM": "세일즈포스"}

def us_top():
    rows = list(csv.DictReader(io.StringIO(get("https://companiesmarketcap.com/?download=csv").decode("utf-8"))))
    out = []
    for r in rows:
        if r["country"] != "United States": continue
        s = r["Symbol"].replace(".", "-")
        out.append({"s": s, "n": KO.get(s, r["Name"]), "cap": float(r["marketcap"]), "p": float(r["price (USD)"])})
        if len(out) == 10: break
    return out

ADR = {"KB": "105560", "SHG": "055550", "PKX": "005490", "KEP": "015760", "SKM": "017670", "KT": "030200", "WF": "316140", "LPL": "034220"}   # 목록에 미국 예탁증서로 올라온 회사
KRN = {"005930": "삼성전자", "000660": "SK하이닉스", "402340": "SK스퀘어", "373220": "LG에너지솔루션", "009150": "삼성전기", "207940": "삼성바이오로직스",
       "005380": "현대차", "032830": "삼성생명", "068270": "셀트리온", "105560": "KB금융", "028260": "삼성물산", "055550": "신한지주", "000270": "기아",
       "012330": "현대모비스", "012450": "한화에어로스페이스", "034020": "두산에너빌리티", "034730": "SK", "066570": "LG전자", "086790": "하나금융지주",
       "329180": "HD현대중공업", "035420": "NAVER", "005490": "POSCO홀딩스", "035720": "카카오", "051910": "LG화학", "006400": "삼성SDI", "015760": "한국전력"}
SH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "kr_shares.json")

def dart(path, **q):
    q["crtfc_key"] = os.environ["DART_KEY"]
    try: return get("https://opendart.fss.or.kr/api/%s?%s" % (path, urllib.parse.urlencode(q)), 60)
    except Exception as e: raise RuntimeError(f"DART {path} {type(e).__name__}") from None   # 주소에 키가 있어 원문 오류는 남기지 않음

def shares(codes):
    """보통주 발행주식 수. 7일 안에 받은 값은 다시 받지 않고, 새로 못 받으면 예전 값을 쓴다."""
    try: S = json.load(open(SH))
    except Exception: S = {}
    now = int(time.time()); need = [c for c in codes if now - S.get(c, {}).get("at", 0) > 7 * 86400]
    if need and os.environ.get("DART_KEY"):
        try:
            z = zipfile.ZipFile(io.BytesIO(dart("corpCode.xml"))); x = z.read(z.namelist()[0]).decode("utf-8")
            corp = {}
            for b in re.findall(r"<list>(.*?)</list>", x, re.S):
                g = lambda k: (re.search(rf"<{k}>(.*?)</{k}>", b, re.S) or [0, ""])[1].strip()
                if g("stock_code") in need: corp[g("stock_code")] = (g("corp_code"), g("corp_name"))
            y = datetime.date.today().year
            for c in need:
                if c not in corp: print(f"DART 회사 없음: {c}", file=sys.stderr); continue
                for yy, rp in ((y, "11014"), (y, "11012"), (y, "11013"), (y - 1, "11011"), (y - 1, "11014")):   # 최신 정기보고서부터
                    d = json.loads(dart("stockTotqySttus.json", corp_code=corp[c][0], bsns_year=yy, reprt_code=rp)); time.sleep(0.1)
                    v = [r["istc_totqy"].replace(",", "") for r in d.get("list", []) if "보통" in r.get("se", "") or r.get("se", "").strip() == "의결권 있는 주식"]
                    if v and v[0].isdigit() and int(v[0]) > 0: S[c] = {"n": int(v[0]), "name": corp[c][1], "at": now, "rp": f"{yy}-{rp}"}; break
                else:
                    print(f"DART 주식 수 없음: {c} {corp[c][1]}", file=sys.stderr); S[c] = {"n": S.get(c, {}).get("n", 0), "name": corp[c][1], "at": now}   # 매시간 다시 찾지 않게 7일 뒤에 재시도
            json.dump(S, open(SH, "w"), ensure_ascii=False, indent=0, sort_keys=True)
        except Exception as e: print(f"주식 수 갱신 실패: {e}", file=sys.stderr)
    return S

def kr_top():
    rows = list(csv.DictReader(io.StringIO(get("https://companiesmarketcap.com/south-korea/largest-companies-in-south-korea-by-market-cap/?download=csv").decode("utf-8"))))
    fx = hist("KRW=X")[1]; cand = {}
    for r in rows[:26]:
        s = r["Symbol"]; m = re.fullmatch(r"(\d{5})(\w)\.KS", s)
        if not m and s not in ADR: continue
        code = m[1] + "0" if m else ADR[s]
        cand.setdefault(code, float(r["marketcap"]) * fx if m and m[2] == "0" else None)   # 우선주·예탁증서로 올라온 회사는 비교값 없음
    if len(cand) < 15: raise ValueError(f"한국 후보 {len(cand)}개뿐")
    S = shares(list(cand)); out = []
    for c, ref in cand.items():
        if not S.get(c, {}).get("n"):
            print(f"시총 계산 제외(주식 수 없음): {c}", file=sys.stderr); continue
        h, p, _ = hist(c + ".KS"); time.sleep(0.3); cap = S[c]["n"] * p
        if ref and not 0.6 < cap / ref < 1.2:   # 액면분할 등으로 보고서 주식 수가 낡았을 때
            print(f"{c} 시총 어긋남: 계산 {cap/1e12:.1f}조 · 목록 {ref/1e12:.1f}조 → 목록 값 사용", file=sys.stderr); cap = ref
        out.append({"s": c + ".KS", "n": KRN.get(c, S[c]["name"]), "cap": cap, "p": p})
    if len(out) < len(cand) - 2: raise ValueError(f"한국 주식 수 {len(out)}/{len(cand)}")
    return sorted(out, key=lambda x: -x["cap"])[:10]

def hist(s):
    r = json.loads(get(f"https://query1.finance.yahoo.com/v8/finance/chart/{s}?range=1y&interval=1d"))["chart"]["result"][0]
    ts, cl = r["timestamp"], r["indicators"]["quote"][0]["close"]
    h = [[t, round(c, 4)] for t, c in zip(ts, cl) if c is not None]
    m = r["meta"]
    return h, m["regularMarketPrice"], m.get("chartPreviousClose")

def main(path):
    try: old = json.load(open(path))
    except Exception: old = {}
    res = {"t": int(time.time())}
    for k, f in (("us", us_top), ("kr", kr_top)):
        try:
            L = f()
            for x in L:
                h, p, _ = hist(x["s"])
                x["h"] = [c for _, c in h]; x["d0"] = h[0][0]      # 1년 일봉 종가
                time.sleep(0.3)
            if len(L) < 10: raise ValueError(f"{k} {len(L)}개뿐")
            res[k] = L
        except Exception as e:
            print(f"{k} 시총 수집 실패: {e}", file=sys.stderr)
            if k in old: res[k] = old[k]
    if "us" not in res and "kr" not in res: sys.exit(1)
    json.dump(res, open(path, "w"), ensure_ascii=False, separators=(",", ":"))
    print("시총 Top10:", {k: [x["n"] for x in res.get(k, [])] for k in ("us", "kr")})

main(sys.argv[1])
