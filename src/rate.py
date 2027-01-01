# 금리 비교 탭 자료(rate.json)를 만든다.
# 파킹통장: 저축은행중앙회 소비자포털 '입출금자유예금' 공시(공식). 화면이 부르는 공시 응답을 그대로 받는다.
# 공시의 '기타 유의사항' 글에서 잔액 구간별 금리를 읽어 내 금액 실효금리 계산에 쓴다(못 읽으면 최고·기본금리로 보수 계산).
# 실패하면 기존 파일을 그대로 둔다(빈 값으로 덮지 않음).
import json, os, re, sys, time, urllib.parse, urllib.request

UA = {"User-Agent": "Mozilla/5.0", "Referer": "https://www.fsb.or.kr/ratanym_0100.act"}

def post(u, body, t=40):
    data = urllib.parse.urlencode({"_JSON_": json.dumps(body, ensure_ascii=False)}).encode()
    for i in range(3):
        try:
            with urllib.request.urlopen(urllib.request.Request(u, data=data, headers=UA), timeout=t) as r:
                body, final = r.read(), r.geturl()
            if "503" in final or body[:1] not in (b"{", b"["):
                txt = body[:4000].decode("utf-8", "ignore")
                # 점검 안내 문구가 있을 때만 '점검'으로 본다. 그 밖의 비정상 응답(해외 IP 차단 등)은 일반 실패로 남겨 운영 탭에 경고가 뜨게
                raise RuntimeError("저축은행중앙회 점검 중(공시 대신 안내 페이지)" if re.search(r"점검|서비스\s*준비|일시\s*중단", txt)
                                   else "공시 대신 다른 응답(해외 접속 차단 가능) " + final[:60])
            return json.loads(body)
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
        rs = [float(x) for x in rates if float(x) < 20]
        if not rs: continue
        r = max(rs)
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

def collect():
    """맥미니(kr.py)용: 국내 회선으로 저축은행 파킹통장 공시를 받는다(해외 GitHub에선 막힘).
    공시가 막히면(2026-12-11부터 저축은행중앙회 봇 차단) 자동 접속을 허용하는 저축은행 홈페이지에서 지난 목록의 금리를 다시 확인한 상품만 돌려준다(sbv=1)"""
    try:
        return parking()
    except Exception as e:
        print(f"[rate.py] 저축은행 파킹통장 건너뜀: 공시 실패({str(e)[:80]}), 은행 홈페이지로 확인", file=sys.stderr)
        base = json.load(open(os.path.join(os.environ.get("SITE_DIR") or os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "rate.json"), encoding="utf-8")).get("park") or []
        return sb_refresh(sb_names(base))


# 저축은행 홈페이지 확인(파킹픽처럼 각 은행 공식 상품 페이지를 읽는다). robots.txt가 허용(또는 없음)이고
# 금리표가 페이지 글자로 들어 있는 곳만(2026-12-20 시험). 고려·예가람은 금리표를 스크립트로 불러와서, 교보SBI·KB·DB·웰컴 등은 자동 접속을 끊거나 화면을 스크립트로 그려서 뺐다.
SB_OK = ("daolsb.com", "moasb.co.kr", "hisntm.com", "woorisavingsbank.com",
         "incheonbank.com", "kiwoomyesbank.com", "pepperbank.kr")

def _html_text(s):
    import html as _h
    s = re.sub(r"(?is)<(script|style|noscript)\b.*?</\1>", " ", s)
    s = re.sub(r"(?i)<br\s*/?>|</(p|li|tr|div|h\d)>", "\n", s)
    return _h.unescape(re.sub(r"<[^>]+>", " ", s))

def _page_text(u):
    with urllib.request.urlopen(urllib.request.Request(u, headers={"User-Agent": "Mozilla/5.0"}), timeout=25) as r:
        b = r.read(1500000)
    try: s = b.decode("utf-8")
    except UnicodeDecodeError: s = b.decode("euc-kr", "ignore")
    return _html_text(s)

# 금리표를 스크립트로 그리는 은행(robots 허용 확인 2026-12-20). 맥의 크롬을 화면 없이 띄워 사람이 보는 것처럼 다 그린 뒤 읽는다.
# 크롬이 없는 곳(GitHub Actions 등)에선 조용히 건너뜀. OK·NH·애큐온·KB는 이렇게 해도 금리가 안 나와 뺐다(화면 없는 크롬 차단 가능성 → 우회 안 함).
SB_HL = ("goryosb.co.kr", "yegaramsb.co.kr", "sb.koreainvestment.com", "prsb.co.kr", "shinhansavings.com",
         "hbsb.co.kr", "welcomebank.co.kr")
# 공시엔 홈페이지 주소만 있어서 상품 페이지를 직접 짚어 준다(2026-12-20 확인). 웰컴은 첫 화면에 상품별 금리가 나옴
SB_URL = {("HB저축은행", "HB하루플러스통장"): "http://www.hbsb.co.kr/deposit/haru-plus"}

# 공시(중앙회)가 막힌 뒤 은행이 상품 이름을 바꾼 것: 지난 목록의 이름을 새 이름으로 바꿔 이어 쓴다
SB_NEW = {("다올저축은행", "Fi 쌈짓돈Ⅲ 통장"): "Fi 파킹통장"}   # 2026-12-23 변경(상품 페이지 '상품내용 변경 이력')
def sb_names(L): return [dict(x, n=SB_NEW.get((x.get("bank"), x.get("n")), x.get("n"))) for x in L]

def _sb_url(x):
    return SB_URL.get((x.get("bank"), x.get("n"))) or (x.get("url") or "").strip()
CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"

def _chrome_text(u):
    import subprocess, tempfile, shutil
    d = tempfile.mkdtemp(prefix="sbhl-")
    try:
        r = subprocess.run([CHROME, "--headless=new", "--disable-gpu", "--no-first-run", f"--user-data-dir={d}",
                            "--virtual-time-budget=12000", "--dump-dom", u], capture_output=True, timeout=60)
        return _html_text(r.stdout.decode("utf-8", "ignore"))
    finally:
        shutil.rmtree(d, ignore_errors=True)

def sb_refresh(base):
    """지난 목록(base) 중 허용 은행 상품의 페이지에서 최고금리가 그대로인지 본다. 그대로면 at을 지금으로(sbv=1).
    금리가 달라 보이면 잘못 읽을 위험이 있어 갱신하지 않고 경고만 남긴다(사이트엔 옛 값 + '며칠 전 값' 표시가 그대로)."""
    now, out, cache = int(time.time()), [], {}
    # 크롬으로 그릴 페이지는 3개씩 동시에 미리 받아 둔다(하나에 10~15초)
    hu = sorted({_sb_url(x) for x in base if any(urllib.parse.urlparse(_sb_url(x)).netloc.lower().endswith(d) for d in SB_HL)})
    if hu and os.path.exists(CHROME):
        from concurrent.futures import ThreadPoolExecutor
        def get(u):
            try: return u, _chrome_text(u)
            except Exception as e: print(f"[rate.py] 크롬 읽기 실패 {urllib.parse.urlparse(u).netloc}: {type(e).__name__}", file=sys.stderr); return u, None
        with ThreadPoolExecutor(3) as ex:
            cache.update({u: t for u, t in ex.map(get, hu) if t is not None})
    for x in base:
        u = _sb_url(x)
        host = urllib.parse.urlparse(u).netloc.lower()
        hl = any(host.endswith(d) for d in SB_HL)
        if not u.startswith("http") or not (hl or any(host.endswith(d) for d in SB_OK)): continue
        if hl and not os.path.exists(CHROME): continue
        try:
            if u not in cache: cache[u] = _chrome_text(u) if hl else _page_text(u)
            t = cache[u]
        except Exception as e:
            print(f"[rate.py] {x.get('bank')} 건너뜀: 홈페이지 {type(e).__name__}", file=sys.stderr); continue
        flat = re.sub(r"\s+", " ", t)
        # 상품 이름은 띄어쓰기가 공시와 달라도 찾는다(e-모아파킹통장 / e-모아 파킹통장). 대소문자도 안 가린다(공시 E-푸른보통예금 / 홈페이지 e-푸른 보통예금, 2027-01-02). 숫자는 빈칸을 살려야 표 숫자가 붙지 않음
        nm = re.sub(r"\s+", "", x.get("n") or "")
        name = re.sub(r"\s+", " ", x.get("n") or "").strip()
        spots = [m.start() for m in re.finditer(r"\s?".join(map(re.escape, nm)), flat, re.I)] if nm else []
        hi = float(x.get("hi") or 0)
        fm = "|".join(re.escape(f) for f in {f"{hi:g}", f"{hi:.1f}", f"{hi:.2f}"})
        def seen(w):
            """최고금리가 '3.30%'처럼 %와 붙어 있거나, 금리표 안(앞뒤 40자에 소수 금리가 2개 이상 더)에 있어야 인정(우연히 같은 숫자 방지)"""
            if not re.search(r"금리|이율", w): return False
            if re.search(r"(?<![\d.])(" + fm + r")\s?%", w): return True
            for m in re.finditer(r"(?<![\d.])(" + fm + r")(?![\d])", w):
                if len(re.findall(r"\d\.\d{1,2}", w[max(0, m.start() - 40):m.end() + 40])) >= 3: return True
            return False
        # 이름 바로 뒤에 '연 0.80~3.50 %'처럼 최저~최고가 적힌 곳(웰컴 첫 화면)은 잘못 읽을 일이 없어 금리를 새로 적는다
        rg = re.search(r"\s?".join(map(re.escape, nm)) + r" 연 (\d\.\d{1,2})\s?~\s?(\d{1,2}\.\d{1,2}) ?%", flat, re.I) if nm else None
        if rg and 0 < float(rg.group(1)) <= float(rg.group(2)) <= 10:
            lo2, hi2 = float(rg.group(1)), float(rg.group(2)); y = dict(x, at=now, sbv=1, lo=lo2, hi=hi2)
            if (lo2, hi2) != (x.get("lo"), x.get("hi")) and x.get("sw") and "조건별 폭" not in x["sw"]:
                y["sw"] = "※ 최고금리가 바뀌어 아래 조건별 폭은 달라졌을 수 있음\n" + x["sw"]
            out.append(y)
        elif hi and any(seen(flat[i:i + 2500]) for i in spots):
            out.append(dict(x, at=now, sbv=1))
        else:
            print(f"[rate.py] {x.get('bank')} 건너뜀: '{name}' 최고금리 {hi}%를 홈페이지에서 못 찾음(금리 변경 가능)", file=sys.stderr)
    return out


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
                  ("ev", "ev_a.py"), ("ev", "ev_b.py"), ("ev", "ev_c.py"), ("cx", "ev_coin.py")):
        p = os.path.join(here, fn)
        if not os.path.exists(p): continue
        try:
            spec = importlib.util.spec_from_file_location(fn[:-3], p); m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
            srcs.append((k, m.collect))
        except Exception as e:
            print(f"{fn} 불러오기 실패: {e}", file=sys.stderr)
    got, fails, sbv = {}, {}, {}
    import io, threading
    from concurrent.futures import ThreadPoolExecutor
    KIND = {"park": "저축은행 파킹통장", "bank": "은행 파킹통장", "cma": "CMA", "rp": "달러 RP", "ev": "증권사 이벤트", "cx": "코인 거래소 이벤트"}
    # 수집처마다 다른 회사 서버라 동시에 받는다(차례로 받으면 시간 초과 난 곳들을 하나씩 기다려 8분 넘게 걸림).
    # 각 수집기가 stderr에 남기는 '건너뜀' 줄은 스레드별로 따로 모아 아래에서 원래 순서대로 처리한다
    tl, real = threading.local(), sys.stderr
    class _Err:
        def write(self, s): return (getattr(tl, "buf", None) or real).write(s)
        def flush(self): pass
    sys.stderr = _Err()
    def one(f):
        tl.buf = buf = io.StringIO()
        try: return f(), None, buf
        except Exception as e: return None, e, buf
        finally: tl.buf = None
    with ThreadPoolExecutor(len(srcs)) as ex:
        res_ = list(ex.map(one, [f for _, f in srcs]))
    sys.stderr = real
    for (k, f), (v, err, buf) in zip(srcs, res_):
        try:
            if err: raise err
            if not v and k not in ("ev", "cx"): raise ValueError("0개")
            got.setdefault(k, []).extend(v or [])
        except Exception as e:
            print(f"[{k}] 전체 실패: {e}", file=buf)
        sys.stderr.write(buf.getvalue())
        # 수집기들이 남긴 '[모듈] 회사 건너뜀: 이유' 줄에서 회사별 실패를 모은다
        for line in buf.getvalue().splitlines():
            r = fail_line(line, k, KIND)
            if r: fails[(k, r[0])] = r[1]
    now = int(time.time())
    for k, v in got.items():
        for x in v: x["at"] = now      # 이번에 새로 받은 값(남겨 둔 지난 값과 구별)
    # 해외(GitHub)에서 막힌 회사는 맥미니가 한국 회선으로 받아 올린 kr.json(3시간 이내)으로 채운다
    kr_age = None
    try:
        kr = json.load(open(os.path.join(os.environ["PRIV_DIR"], "kr.json")))
        kr_age = now - kr.get("t", 0)
        if kr_age < 3 * 3600:
            for k in ("bank", "cma", "rp", "ev"):
                key = "bank" if k == "bank" else "co"
                # 금리는 상품(회사+상품명) 단위로: GitHub가 한 회사의 일부 상품만 받아도 맥미니가 받은 나머지 상품은 살린다. 이벤트도 해외에서는 목록 일부만 올 때가 있어(미래에셋 11개 중 4개) 주소 단위로 합친다
                kf = (lambda x: x.get("url")) if k == "ev" else (lambda x: (x.get(key), x.get("n")))
                have = {kf(x) for x in got.get(k, [])}
                kt = time.strftime("%Y-%m-%d", time.gmtime(now + 9 * 3600))
                add = [dict(x, at=kr["t"], kr=1) for x in kr.get(k, []) if kf(x) not in have and (k != "ev" or (x.get("end") or "9") >= kt)]
                if k == "ev":   # 주소만 다른 같은 이벤트(회사·제목이 같음)는 한 번만
                    tt = {(x.get("co"), re.sub(r"\s", "", x.get("title") or "")) for x in got.get(k, [])}
                    add = [x for x in add if (x.get("co"), re.sub(r"\s", "", x.get("title") or "")) not in tt]
                if add: got.setdefault(k, []).extend(add)
            # 저축은행 파킹통장: GitHub에서 못 받았으면 맥미니가 받은 것으로(한 번에 전체 목록이라 통째로)
            if not got.get("park") and kr.get("park"):
                if all(x.get("sbv") for x in kr["park"]):
                    sbv = {(x.get("bank"), x.get("n")): dict(x, kr=1) for x in kr["park"]}   # 은행 홈페이지로 다시 확인한 일부 상품
                else:
                    got["park"] = [dict(x, at=kr["t"], kr=1) for x in kr["park"]]
                    fails = {fk: fv for fk, fv in fails.items() if fk[0] != "park"}
            # 코인 이벤트: 업비트 공지 서버는 해외(GitHub) 접속을 403으로 막아서 맥미니가 읽은 것으로 채운다(같은 url이면 이번 값 우선)
            have = {x.get("url") for x in got.get("cx", [])}
            add = [dict(x, at=kr["t"], kr=1) for x in kr.get("cx", []) if x.get("url") not in have]
            if add: got.setdefault("cx", []).extend(add)
            # 해외에서 막힌 코인 거래소라도 맥미니가 오류 없이 읽었으면(진행 중 이벤트 0건 포함) 실패가 아니다
            kfail = {fail_line(l, "cx", KIND)[0] for l in kr.get("warn", []) if l.strip().startswith("[ev_coin]") and fail_line(l, "cx", KIND)}
            fails = {fk: fv for fk, fv in fails.items() if fk[0] != "cx" or fk[1] in kfail}
            # 해외에서도 국내(맥미니)에서도 못 받은 곳은 국내 쪽 이유가 진짜 이유다(예: 해외 410 = 국내에선 주말 점검)
            for line in kr.get("warn", []):
                mm = re.match(r"\[(rate_bank|rate_cma|rate_rp|rate\.py|ev_\w)\]", line.strip())
                if not mm: continue
                k = {"rate_bank": "bank", "rate_cma": "cma", "rate_rp": "rp", "rate.py": "park"}.get(mm.group(1), "ev")
                r = fail_line(line, k, KIND)
                if r and (k, r[0]) in fails: fails[(k, r[0])] = "국내에서도 실패: " + r[1]
    except Exception as e:
        print(f"kr.json 못 읽음: {e}", file=sys.stderr)
    # robots.txt가 수집을 금지한 곳은 새 값·지난 값 모두 싣지 않는다
    for D in (got, old):
        for k, nm in NOBOT:
            if D.get(k): D[k] = [x for x in D[k] if x.get("bank" if k == "bank" else "co") != nm]
    # 그 증권사들의 이벤트는 웹 검색으로 찾은 것(매일, ev_web_check.py가 검사)만 싣는다. 홈페이지는 읽지 않는다
    try: got.setdefault("ev", []).extend(x for x in json.load(open(os.path.join(os.environ["PRIV_DIR"], "ev_web.json"), encoding="utf-8")) if x["end"] >= time.strftime("%Y-%m-%d", time.gmtime(now + 9 * 3600)))
    except Exception as e: print(f"검색 이벤트 못 읽음: {e}", file=sys.stderr)
    # 증권사 이벤트 받는 방식: 수집기가 못 정한 것 중 '신청하면 누구나 받는' 형태(수수료·금리·한도 우대, 조건 충족 지원금 등)는 전원으로
    ALL = re.compile(r"수수료.{0,10}(우대|할인|무료|0원|0%|면제)|우대\s*(수수료|금리|수익률)|한도.{0,6}우대|특판|캐시백|투자\s*지원금|조건\s*충족\s*시|구간별|1인\s*1회")
    for x in got.get("ev", []):
        if not x.get("how") and ALL.search((x.get("title") or "") + " " + (x.get("ben") or "")):
            x["how"] = "전원"
    today = time.strftime("%Y-%m-%d", time.gmtime(time.time() + 9 * 3600))
    for k in ("park", "bank", "cma", "rp", "ev", "cx"):
        v = got.get(k, [])
        if k == "cx":
            # 빗썸 API는 최근 공지 20건만 주므로 지난번에 본 이벤트를 쌓아 둔다(끝난 것·게시 30일 지난 기간 미상 제외)
            have = {x.get("url") for x in v}
            lim = time.strftime("%Y-%m-%d", time.gmtime(time.time() + 9 * 3600 - 30 * 86400))
            v = v + [x for x in old.get("cx", []) if x.get("url") not in have and ((x.get("end") or "") >= today if x.get("end") else (x.get("pub") or "") >= lim)]
            # 빗썸은 공지 본문이 막혀 기간이 안 온다 → 기사·검색에서 찾은 기간을 채우고 끝난 것은 뺀다(cx_per.py)
            try:
                sp = importlib.util.spec_from_file_location("cx_per", os.path.join(here, "cx_per.py")); cp = importlib.util.module_from_spec(sp); sp.loader.exec_module(cp)
                v = cp.fill(v, os.environ["PRIV_DIR"], today)
            except Exception as e: print(f"코인 이벤트 기간 못 채움: {e}", file=sys.stderr)
            if v: res[k] = v
            continue
        # 이번에 빠진 회사(사이트 일시 오류·점검)는 지난 값을 남겨 둔다. 이벤트는 끝난 것 빼고
        if k != "park" and k in old:
            # 회사가 아니라 상품(회사+상품명, 이벤트는 url) 단위로 남긴다: 한 회사에서 일부 상품만 실패해도 빠지지 않게
            # 이벤트는 회사 목록이 통째로 오므로 회사 단위. 상품은 7일 넘게 못 받은 건 버린다(단종 상품이 계속 남지 않게)
            key = (lambda x: x.get("co")) if k == "ev" else (lambda x: (x.get("bank" if k == "bank" else "co"), x.get("n")))
            have = {key(x) for x in v}
            v = v + [x for x in old[k] if key(x) not in have and ((x.get("end") or "9") >= today if k == "ev" else (x.get("at") or now) > now - 7 * 86400)]
        elif k == "park" and not v:
            # 공시를 못 받으면 지난 목록을 두되, 맥미니가 은행 홈페이지에서 금리가 그대로임을 확인한 상품은 확인 시각으로 바꾼다
            v = [sbv.get((x.get("bank"), x.get("n")), x) for x in sb_names(old.get("park", []))]
        if v: res[k] = v
    # 이벤트 요약(sm): 맥미니가 새로 읽은 것(kr.json의 evs) → 없으면 지난번 것을 이어 쓴다. 한 번 읽은 이벤트는 다시 읽지 않는다
    sm = {x["url"]: x["sm"] for k in ("ev", "cx") for x in old.get(k, []) if x.get("url") and "sm" in x}
    try: sm.update({x["url"]: x["sm"] for x in json.load(open(os.path.join(os.environ["PRIV_DIR"], "kr.json"))).get("evs") or [] if x["sm"].get("v", 0) >= (sm.get(x["url"]) or {}).get("v", 0)})
    except Exception as e: print(f"이벤트 요약 못 읽음: {e}", file=sys.stderr)
    for k in ("ev", "cx"):
        for x in res.get(k, []):
            if x.get("url") in sm: x["sm"] = sm[x["url"]]
    if len(res) == 1: sys.exit(1)
    json.dump(res, open(path, "w"), ensure_ascii=False, separators=(",", ":"))
    sp = importlib.util.spec_from_file_location("st", os.path.join(here, "st.py")); st = importlib.util.module_from_spec(sp); sp.loader.exec_module(st)
    spath = os.path.join(os.path.dirname(os.path.abspath(path)), "status.json")
    with st.lock(spath):   # 빌드의 다른 단계와 동시에 돌므로 잠그고 쓴다
        record_sources(spath, got, fails, old, KIND)
        # 운영 탭: 맥미니 국내 수집이 살아 있는지
        d = st.load(spath); jobs = d.setdefault("jobs", {})
        ok = kr_age is not None and kr_age < 3 * 3600
        jobs["맥미니 국내 수집"] = st.mark(jobs.get("맥미니 국내 수집"), ok, "" if ok else ("kr.json 없음" if kr_age is None else f"{kr_age // 3600}시간째 안 올라옴(맥미니 꺼짐?)"))
        st.save(spath, d)
    p = res.get("park", [])
    print("금리 수집: 저축은행", len(p), "개(구간표", sum(1 for x in p if x["t"]), ") 은행", len(res.get("bank", [])), "CMA", len(res.get("cma", [])), "달러RP", len(res.get("rp", [])), "이벤트", len(res.get("ev", [])), "코인이벤트", len(res.get("cx", [])))

CO = {"kb": "KB증권", "kis": "한국투자증권", "samsung": "삼성증권", "daishin": "대신증권", "mirae": "미래에셋증권",
      "shinhan": "신한투자증권", "hanwha": "한화투자증권", "hana": "하나증권", "yuanta": "유안타증권", "woori": "우리투자증권",
      "meritz": "메리츠증권", "kiwoom": "키움증권", "nh": "NH투자증권"}
MAINT = re.compile(r"점검\s*(?:시간|중|페이지)|운영시간 외|영업시간 외|비영업일")

def fail_line(line, k, KIND):
    """수집기가 남긴 '[모듈] 회사 건너뜀: 이유' 한 줄 → (회사, 이유)"""
    m = re.match(r"\[([\w.]+)\]\s*(.+?)(?:\s+(?:건너뜀|skip))?\s*:\s*(.*)$", line.strip())
    if not m: return None
    nm = m.group(2).split()[0] if m.group(2) else m.group(1)
    nm = CO.get(nm.lower(), nm)
    if k == "park" or "전체 실패" in line: nm = KIND[k]
    return nm, m.group(3)

# 봇 차단이라 처음부터 우회하지 않기로 한 곳: 실패로 세지 않고 '수집 안 함'으로만 표시
BLOCKED = {"키움증권": "봇 차단(Eversafe) — 우회하지 않아 수집 안 함", "메리츠증권": "봇 챌린지 — 우회하지 않아 수집 안 함"}

# robots.txt가 수집을 금지한 곳(2026-12-22 주소별로 대조): 수집하지 않고 운영 탭에만 표시한다
NOBOT = [("bank", "토스뱅크"), ("bank", "카카오뱅크"), ("cma", "한국투자증권"), ("cma", "하나증권"), ("rp", "한국투자증권"),
         ("ev", "한국투자증권"), ("ev", "하나증권"), ("ev", "NH투자증권"), ("ev", "LS증권")]

def record_sources(spath, got, fails, old, KIND):
    """status.json의 src: 분야별·회사별 성공(받은 개수)·실패(이유)와 연속 실패 횟수"""
    import importlib.util, os
    sp = importlib.util.spec_from_file_location("st", os.path.join(os.path.dirname(os.path.abspath(__file__)), "st.py"))
    st = importlib.util.module_from_spec(sp); sp.loader.exec_module(st)
    d = st.load(spath); prev = d.get("src", {}); src = {}
    for k in KIND:
        key = "bank" if k == "bank" else "x" if k == "cx" else "co"
        cnt = {}
        for x in got.get(k, []):
            nm = KIND[k] if k == "park" else x.get(key, "?")
            cnt[nm] = cnt.get(nm, 0) + 1
        names = set(cnt) | {n for (kk, n) in fails if kk == k}
        # 지난번엔 받았는데 이번엔 아무 말 없이 빠진 곳(이벤트는 진행 중인 게 없을 수 있어 제외)
        if k not in ("ev", "cx"): names |= {n.split("|", 1)[1] for n in prev if n.startswith(k + "|")}
        names |= {n for kk, n in NOBOT if kk == k}
        for nm in names:
            id_ = k + "|" + nm
            if (k, nm) in NOBOT and nm in cnt:   # 검색으로 찾은 이벤트
                src[id_] = st.mark(prev.get(id_), True, n=cnt[nm]); src[id_]["kind"] = KIND[k]; src[id_]["name"] = nm + " (웹 검색)"
                continue
            if (k, nm) in NOBOT:
                src[id_] = st.mark(prev.get(id_), False, "robots.txt 수집 금지 — 수집 안 함", maint=True); src[id_]["blocked"] = True
                src[id_]["kind"] = KIND[k]; src[id_]["name"] = nm
                continue
            if nm in cnt: src[id_] = st.mark(prev.get(id_), True, n=cnt[nm])
            else:
                err = fails.get((k, nm), "이번 수집에서 빠짐")
                if nm in BLOCKED:
                    src[id_] = st.mark(prev.get(id_), False, BLOCKED[nm], maint=True); src[id_]["streak"] = 0; src[id_]["blocked"] = True
                else:
                    src[id_] = st.mark(prev.get(id_), False, err, maint=bool(MAINT.search(err)))
            src[id_]["kind"] = KIND[k]; src[id_]["name"] = nm
    d["src"] = src
    st.save(spath, d)

if __name__ == "__main__":
    main(sys.argv[1])
