# 금리 비교 탭 자료(rate.json)를 만든다.
# 파킹통장: 저축은행중앙회 소비자포털 '입출금자유예금' 공시(공식). 화면이 부르는 공시 응답을 그대로 받는다.
# 공시의 '기타 유의사항' 글에서 잔액 구간별 금리를 읽어 내 금액 실효금리 계산에 쓴다(못 읽으면 최고·기본금리로 보수 계산).
# 실패하면 기존 파일을 그대로 둔다(빈 값으로 덮지 않음).
import json, re, sys, time, urllib.parse, urllib.request

UA = {"User-Agent": "Mozilla/5.0", "Referer": "https://www.fsb.or.kr/ratanym_0100.act"}

def post(u, body, t=40):
    data = urllib.parse.urlencode({"_JSON_": json.dumps(body, ensure_ascii=False)}).encode()
    for i in range(3):
        try:
            with urllib.request.urlopen(urllib.request.Request(u, data=data, headers=UA), timeout=t) as r:
                return json.loads(r.read())
        except Exception as e:
            err = e; time.sleep(3)
    raise err

UNIT = {"억": 1e8, "천만": 1e7, "백만": 1e6, "십만": 1e5, "만": 1e4, "천": 1e3}

def amount(s):
    """'1억원', '3백만원', '5,000만 원', '2억5천만원', '1000000원' → 원"""
    s = s.replace(",", "").replace(" ", "")
    tot, rest = 0.0, s
    for m in re.finditer(r"(\d+(?:\.\d+)?)(억|천만|백만|십만|만|천)?", s):
        n = float(m.group(1)); u = m.group(2)
        tot += n * UNIT[u] if u else n
    return tot

AMT = r"\d[\d,\.]*\s*(?:억|천만|백만|십만|만|천)?(?:\s*\d[\d,\.]*\s*(?:천만|백만|만))?\s*원?"

def tiers(text):
    """기타 유의사항에서 [(상한 원, 금리%)] 목록. 상한 없는 마지막 구간은 inf."""
    out = []
    for line in re.split(r"[\n;]|(?<=%\))|(?<=%)\s*(?=-|\d\))|(?<=%)\s*,", text or ""):
        line = re.sub(r"^\s*(?:[-*※·•]|\d+[.)]|[①-⑩]|\(\d+\))\s*", "", line.strip())
        rates = re.findall(r"(\d+(?:\.\d+)?)\s*%", line)
        if not rates: continue
        amts = [amount(a) for a in re.findall(AMT, line) if re.search(r"(억|만|천|원)", a) and amount(a) >= 1000]
        if not amts: continue
        r = max(float(x) for x in rates if float(x) < 20)
        if "이하" in line or "까지" in line or "미만" in line:
            out.append(("le", max(amts), r))
        elif "초과" in line or "이상" in line:
            out.append(("gt", min(amts), r))
    # 순서대로 구간을 잇는다: 'X 이하'는 상한, 'X 초과'만 있으면 다음 줄의 시작점이 상한
    clean, pend = [], None
    for kind, a, r in out:
        if pend and a > pend[0]:
            clean.append((a, pend[1])); pend = None
        if kind == "le": clean.append((a, r))
        else: pend = (a, r)
    if pend: clean.append((float("inf"), pend[1]))
    if len(clean) < 2 or any(clean[i][0] >= clean[i + 1][0] for i in range(len(clean) - 1)): return []
    return [[None if c == float("inf") else int(c), r] for c, r in clean]

BIZ = re.compile(r"법인|기업|사업자|개인사업|단체|임의단체|모임통장|급여통장전용")

def parking():
    d = post("https://www.fsb.or.kr/ratanym_0100.jct", {
        "ORDERBY": "BANK_NAME ASC", "RATE_HIGH": "0", "RATE_HIGH_UPPER": "true",
        "DEPO_INTS_PRVS_MTHD_CD": "1|2|3|4|5|6", "JOIN_LOCATION": "1|2|3|4|5|9",
        "END_NUM": "100000", "START_NUM": "1", "SEARCH_SELECT_IN": "", "SEARCH_TEXT_IN": ""})
    rec = d.get("ANYM_REC") or []
    if len(rec) < 50: raise ValueError(f"입출금자유예금 {len(rec)}개뿐")
    out = []
    for x in rec:
        name, tgt = x.get("PRODUCT_NAME", "").strip(), (x.get("JOIN_TARGET") or "").strip()
        hi, lo = float(x.get("RATE_HIGH") or 0), float(x.get("RATE_LOW") or 0)
        if hi <= 0: continue
        biz = bool(BIZ.search(name) or (BIZ.search(tgt) and "개인" not in tgt))
        note = (x.get("ETC_NOTE_MATTER") or "").strip()
        sw = (x.get("SWEETENER") or "").strip()
        out.append({
            "k": "sb", "bank": x.get("BANK_NAME", "").strip() + "저축은행", "n": name,
            "hi": hi, "lo": lo, "cap": int(float(x.get("HGST_INTR_APL_AMT") or 0)),
            "t": tiers(note) or tiers(sw), "note": note[:600], "sw": "" if sw in ("없음", "해당사항없음", "-") else sw[:900],
            "tgt": tgt[:200], "biz": biz, "via": x.get("JOIN_LOCATION", ""),
            "pay": x.get("DEPO_INTS_PRVS_MTHD_CD", ""), "d": x.get("START_DATE", ""),
            "url": (x.get("PRODUCT_URL") or x.get("URL") or "").strip(),
        })
    return out

def main(path):
    try: old = json.load(open(path))
    except Exception: old = {}
    res = {"t": int(time.time())}
    srcs = [("park", parking)]
    # 은행 파킹통장·CMA·달러 RP는 각 금융사 공식 페이지를 읽는 별도 파일(python -I라 경로로 불러온다)
    import importlib.util, os
    here = os.path.dirname(os.path.abspath(__file__))
    for k, fn in (("bank", "rate_bank.py"), ("cma", "rate_cma.py"), ("rp", "rate_rp.py"),
                  ("ev", "ev_a.py"), ("ev", "ev_b.py"), ("ev", "ev_c.py")):
        p = os.path.join(here, fn)
        if not os.path.exists(p): continue
        try:
            spec = importlib.util.spec_from_file_location(fn[:-3], p); m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
            srcs.append((k, m.collect))
        except Exception as e:
            print(f"{fn} 불러오기 실패: {e}", file=sys.stderr)
    got = {}
    for k, f in srcs:
        try:
            v = f()
            if not v: raise ValueError("0개")
            got.setdefault(k, []).extend(v)
        except Exception as e:
            print(f"{k} 수집 실패: {e}", file=sys.stderr)
    today = time.strftime("%Y-%m-%d", time.gmtime(time.time() + 9 * 3600))
    for k in ("park", "bank", "cma", "rp", "ev"):
        v = got.get(k, [])
        # 이번에 빠진 회사(사이트 일시 오류·점검)는 지난 값을 남겨 둔다. 이벤트는 끝난 것 빼고
        if k != "park" and k in old:
            key = "bank" if k == "bank" else "co"
            have = {x.get(key) for x in v}
            v = v + [x for x in old[k] if x.get(key) not in have and (k != "ev" or (x.get("end") or "9") >= today)]
        elif k == "park" and not v:
            v = old.get("park", [])
        if v: res[k] = v
    if len(res) == 1: sys.exit(1)
    json.dump(res, open(path, "w"), ensure_ascii=False, separators=(",", ":"))
    p = res.get("park", [])
    print("금리 수집: 저축은행", len(p), "개(구간표", sum(1 for x in p if x["t"]), ") 은행", len(res.get("bank", [])), "CMA", len(res.get("cma", [])), "달러RP", len(res.get("rp", [])), "이벤트", len(res.get("ev", [])))

if __name__ == "__main__":
    main(sys.argv[1])
