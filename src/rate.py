# 금리 비교 탭 자료(rate.json)를 만든다. 은행·증권사별 수집 파일(rate_bank·rate_cma·rate_rp·ev_*)을 불러 합친다.
# 저축은행 파킹통장은 사용자가 쓰지 않아 2027-01-02에 뺐다(중앙회 공시도 자동 접속이 막혀 있음. 예전 코드는 git 기록에).
# 실패하면 기존 파일을 그대로 둔다(빈 값으로 덮지 않음).
import json, os, re, sys, time

def main(path):
    try: old = json.load(open(path))
    except Exception: old = {}
    res = {"t": int(time.time())}
    srcs = []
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
    got, fails = {}, {}
    import io, threading
    from concurrent.futures import ThreadPoolExecutor
    KIND = {"bank": "은행 파킹통장", "cma": "CMA", "rp": "달러 RP", "ev": "증권사 이벤트", "cx": "코인 거래소 이벤트"}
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
            # 코인 이벤트: 업비트 공지 서버는 해외(GitHub) 접속을 403으로 막아서 맥미니가 읽은 것으로 채운다(같은 url이면 이번 값 우선)
            have = {x.get("url") for x in got.get("cx", [])}
            add = [dict(x, at=kr["t"], kr=1) for x in kr.get("cx", []) if x.get("url") not in have]
            if add: got.setdefault("cx", []).extend(add)
            # 해외에서 막힌 코인 거래소라도 맥미니가 오류 없이 읽었으면(진행 중 이벤트 0건 포함) 실패가 아니다
            kfail = {fail_line(l, "cx", KIND)[0] for l in kr.get("warn", []) if l.strip().startswith("[ev_coin]") and fail_line(l, "cx", KIND)}
            fails = {fk: fv for fk, fv in fails.items() if fk[0] != "cx" or fk[1] in kfail}
            # 해외에서도 국내(맥미니)에서도 못 받은 곳은 국내 쪽 이유가 진짜 이유다(예: 해외 410 = 국내에선 주말 점검)
            for line in kr.get("warn", []):
                mm = re.match(r"\[(rate_bank|rate_cma|rate_rp|ev_\w)\]", line.strip())
                if not mm: continue
                k = {"rate_bank": "bank", "rate_cma": "cma", "rate_rp": "rp"}.get(mm.group(1), "ev")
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
    for k in ("bank", "cma", "rp", "ev", "cx"):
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
        if k in old:
            # 회사가 아니라 상품(회사+상품명, 이벤트는 url) 단위로 남긴다: 한 회사에서 일부 상품만 실패해도 빠지지 않게
            # 이벤트는 회사 목록이 통째로 오므로 회사 단위. 상품은 7일 넘게 못 받은 건 버린다(단종 상품이 계속 남지 않게)
            key = (lambda x: x.get("co")) if k == "ev" else (lambda x: (x.get("bank" if k == "bank" else "co"), x.get("n")))
            have = {key(x) for x in v}
            v = v + [x for x in old[k] if key(x) not in have and ((x.get("end") or "9") >= today if k == "ev" else (x.get("at") or now) > now - 7 * 86400)]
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
    print("금리 수집: 은행", len(res.get("bank", [])), "CMA", len(res.get("cma", [])), "달러RP", len(res.get("rp", [])), "이벤트", len(res.get("ev", [])), "코인이벤트", len(res.get("cx", [])))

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
    if "전체 실패" in line: nm = KIND[k]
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
            nm = x.get(key, "?")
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
