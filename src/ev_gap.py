# 증권사 이벤트에서 빠진 것 찾기: 비교 사이트(파킹픽, robots.txt가 허용) 목록 한 쪽을 하루 한 번 읽어 우리 목록과 제목을 맞춰 본다.
# 결과는 사이트에 바로 싣지 않는다. PRIV_DIR/ev_gap.json에 두고, 매일 아침 검색 작업이 읽어서 내 말로 요약해 넣는다.
import difflib, html, json, os, re, sys, time, urllib.request
P = os.environ["PRIV_DIR"]; OUT = os.path.join(P, "ev_gap.json")
WEB = {"NH투자증권", "한국투자증권", "하나증권", "LS증권", "키움증권", "SK증권"}
NM = {"엘에스증권": "LS증권", "아이엠증권": "iM증권"}
def tx(x): return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", x))).strip()
def key(t): return re.sub(r"[\W_]|이벤트|20?26년?|안내", "", t)
def main():
    if os.path.exists(OUT) and time.time() - os.path.getmtime(OUT) < 20 * 3600: return
    r = urllib.request.Request("https://www.parkingpick.kr/broker-events", headers={"User-Agent": "Mozilla/5.0 (compatible; personal-notes)"})
    s = urllib.request.urlopen(r, timeout=30).read().decode("utf-8", "replace")
    ours = json.load(open(os.path.join(os.environ["SITE_DIR"], "rate.json"), encoding="utf-8"))["ev"]
    out, n = [], 0
    for a in re.split(r'<article class="broker-event-card', s)[1:]:
        g = lambda p: (lambda m: tx(m.group(1)) if m else "")(re.search(p, a, re.S))
        co, t = g(r"</span></span><div><strong>(.*?)</strong>"), g(r"<h3>(.*?)</h3>")
        co = NM.get(co, co); n += bool(co and t)
        L = [y for y in ours if y["co"] == co]; f = lambda y: difflib.SequenceMatcher(None, key(t), key(y["title"])).ratio()
        b = max(L, key=f, default=None)
        same = b and (f(b) >= .72 or key(t) in key(b["title"]) or key(b["title"]) in key(t))
        if same and not (co in WEB and not b.get("ben")): continue
        u = re.search(r'broker-event-foot.*?<a href="([^"]+)"', a, re.S)
        out.append({"co": co, "title": t, "per": g(r"이벤트 기간</dt><dd>(.*?)</dd>"), "ben": g(r'받는 혜택</span>(.*?)<div class="broker-steps')[:700],
                    "steps": g(r"<ol>(.*?)</ol>")[:500], "url": html.unescape(u.group(1)) if u else "", "near": b["title"] if b else "", "web": co in WEB})
    if n < 50: sys.exit(f"읽은 이벤트가 {n}건뿐이라 저장하지 않음(화면이 바뀌었을 수 있음)")
    json.dump(out, open(OUT, "w", encoding="utf-8"), ensure_ascii=False, indent=1); print(f"대조 {n}건, 빠졌거나 빈 것 {len(out)}건")
if __name__ == "__main__": main()
