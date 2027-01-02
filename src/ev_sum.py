# -*- coding: utf-8 -*-
"""증권사·카드사·업비트 이벤트 요약: 상세 페이지 글과 안내 이미지(macOS Vision 글자 인식)에서 대상·혜택·방법·지급일·주의를 뽑는다.

- 맥미니(kr.py)에서만 돈다. 결과는 kr.json의 evs([{url, sm}])로 올라가고 rate.py·card.py가 이벤트에 붙인다.
- 이벤트당 한 번만 읽는다(사이트 자료에 sm이 있으면 건너뜀).
- robots.txt가 모든 로봇을 막은 사이트(한국투자·하나·LS·NH·DB 등)의 본문은 읽지 않는다.
- 대상·혜택·방법은 맥 내장 AI(Apple Foundation Models, 기기 안에서만 실행)가 줄이고, 원문에 없는 숫자가 든 줄은 버린다.
  지급일·주의는 원문 문장만 옮긴다. AI를 못 쓰면 전부 원문 문장.
sm = {who, get[], how[], pay[], note[], im:[공식 안내 이미지 주소], ai:1} · 못 읽었으면 {}
"""
import html as _html, json, os, re, subprocess, sys, tempfile, time, urllib.parse, urllib.request, urllib.robotparser


import http.client as _hc, urllib.request as _ur


class _KeepConn(_hc.HTTPSConnection):
    def request(self, method, url, body=None, headers={}, **kw):
        super().request(method, url, body, {k: v for k, v in headers.items() if k.lower() != "connection"}, **kw)


class _Keep(_ur.HTTPSHandler):
    """미래에셋 서버는 'Connection: close'로 부르면 페이지를 중간중간 빼먹고 절반만 보낸다 → 그 헤더 없이 부른다(다른 곳은 그대로)"""
    def https_open(self, req):
        return self.do_open(_KeepConn, req) if (req.host or "").split(":")[0].endswith("miraeasset.com") else super().https_open(req)


_ur.install_opener(_ur.build_opener(_Keep))

UA = "Mozilla/5.0"
OCR = os.path.expanduser("~/Library/Application Support/sunset-kr/evocr")
V = 4   # 요약 방식 버전. 올리면 전부 다시 읽는다(2: 표를 줄 단위로 읽고 조건·금액 짝을 확인)
# 같은 높이의 글자를 한 줄로 묶는다. 안 묶으면 '조건' 열과 '금액' 열이 따로 읽혀 짝이 어긋난다
_OCR_SRC = r"""
import Foundation
import Vision
import AppKit
for path in CommandLine.arguments.dropFirst() {
    guard let img = NSImage(contentsOfFile: path), let cg = img.cgImage(forProposedRect: nil, context: nil, hints: nil) else { continue }
    let req = VNRecognizeTextRequest()
    req.recognitionLevel = .accurate
    req.recognitionLanguages = ["ko-KR", "en-US"]
    req.usesLanguageCorrection = true
    try? VNImageRequestHandler(cgImage: cg, options: [:]).perform([req])
    var rows: [(y: CGFloat, h: CGFloat, c: [(CGFloat, String)])] = []
    for o in (req.results ?? []).sorted(by: { $0.boundingBox.midY > $1.boundingBox.midY }) {
        guard let t = o.topCandidates(1).first else { continue }
        let b = o.boundingBox
        if let l = rows.last, abs(l.y - b.midY) < 0.5 * min(l.h, b.height) { rows[rows.count - 1].c.append((b.minX, t.string)) }
        else { rows.append((b.midY, b.height, [(b.minX, t.string)])) }
    }
    for r in rows { print(r.c.sorted { $0.0 < $1.0 }.map { $0.1 }.joined(separator: " | ")) }
}
"""


def _build(exe, src, *opt):
    if os.path.exists(exe): return True
    p = os.path.join(tempfile.gettempdir(), os.path.basename(exe) + ".swift"); open(p, "w").write(src)
    return subprocess.run(["swiftc", *opt, "-O", "-o", exe, p], capture_output=True, timeout=300).returncode == 0

SKIP = {"메리츠증권", "키움증권", "현대차증권"}   # 봇 챌린지·본문이 스크립트로만 뜨는 곳

HEAD = [
    ("per", r"(?:이벤트|행사|신청|응모|참여|진행)?\s*기간|이벤트\s*일정"),
    ("who", r"(?:이벤트|행사|참여|참가|신청|지급)?\s*대상(?:\s*(?:고객|계좌|자))?|참여\s*자격"),
    ("pay", r"(?:혜택|경품|리워드|상품권|쿠폰|캐시백|투자지원금)?\s*(?:지급|제공|발송)\s*(?:일정|일자|일|시기|시점|안내|예정일)|당첨자?\s*발표(?:일)?"),
    ("how", r"(?:이벤트|행사)?\s*(?:참여|신청|응모|가입)\s*(?:방법|조건|절차|안내)|(?:지급|달성|충족|이벤트|혜택)\s*조건|(?:거래|입금|이벤트|대상)\s*(?:방법|조건)|미션"),
    ("get", r"(?:이벤트|행사|주요|참여|신규\s*고객|추가|기본|제공)?\s*(?:혜택|경품|내용|리워드)(?:\s*(?:안내|내용|금액|구성))?|지급\s*(?:혜택|금액|내용)"),
    ("note", r"(?:이벤트|투자|고객|참여)?\s*(?:유의|주의|확인|필수\s*확인|꼭\s*확인)\s*(?:사항|하세요)?|꼭\s*확인.{0,8}|투자\s*유의\s*(?:사항|문구)|안내\s*사항"),
]
_H = [(k, re.compile(r"^[\s\[<(【■●▶•·◆✓#\d.]*(?:" + p + r")[\s\])>】]*(?:[:：|]\s*(.*))?$")) for k, p in HEAD]
_BUL = re.compile(r"^\s*(?:[-–•·ㆍ※*✓✔▶■●◆①-⑳]|\d{1,2}[.)]\s|\(\d\)|[가-하]\.\s)")
_JUNK = re.compile(r"^(?:[\W\d_]{0,6}|.{0,3}|(?:NEW|EVENT|event|STEP|Step)\s*\d*|더\s*보기|자세히.{0,6}|바로\s*가기|신청하기|참여하기|목록|닫기|이전|다음|공유하기|TOP|이벤트\s*신청.{0,6})$")
_LEGAL = re.compile(r"준법감시|예금자보호|원금\s*손실|투자\s*손실|설명의무|개인정보|심사필|금융투자협회|투자자에게\s*귀속|투자\s*전|설명을\s*들|저작권|Copyright|고객센터|대표번호|사업자|과거의\s*(?:수익|운용)|투자권유|증권거래비용|수수료\s*및\s*비용", re.I)
_NOTE = re.compile(r"환수|해지|출금|중복|제외|불가|제세공과금|기타소득세|22%|유지|취소|조기\s*종료|소진|선착순|미신청|신청\s*(?:필수|고객|하지)|한\s*하|한정|1인")
_WON = re.compile(r"\d[\d,.]*\s*(?:억|천만|백만|만|천)?\s*원|\d+(?:\.\d+)?\s*%|상품권|쿠폰|커피|캐시백|주식|증정|지급|무료|우대|면제")


def _get(url, data=None, headers=None, raw=False):
    h = {"User-Agent": UA, "Accept": "*/*"}; h.update(headers or {})
    with urllib.request.urlopen(urllib.request.Request(url, data=data, headers=h), timeout=20) as r:
        b, ct = r.read(), r.headers.get("Content-Type", "")
    if raw: return b
    m = re.search(r"charset=([\w-]+)", ct) or re.search(r"charset=[\"']?([\w-]+)", b[:3000].decode("ascii", "ignore"))
    for c in ([m.group(1)] if m else []) + ["utf-8", "cp949"]:
        try: return b.decode("cp949" if c.lower() in ("euc-kr", "ks_c_5601-1987") else c)
        except Exception: pass
    return b.decode("utf-8", "replace")


_RB = {}
def allowed(url):
    """robots.txt가 이 주소를 막는지. 파일이 없거나 robots 형식이 아니면 허용"""
    p = urllib.parse.urlparse(url); k = p.scheme + "://" + p.netloc
    if k not in _RB:
        rp = urllib.robotparser.RobotFileParser(); t = ""
        try: t = _get(k + "/robots.txt")
        except Exception: pass
        rp.parse(re.sub(r"(?im)^\s*([a-z-]+)\s*:", r"\1:", t).splitlines() if re.search(r"(?im)^\s*user-agent\s*:", t) else []); _RB[k] = rp
    return _RB[k].can_fetch("*", url)


def lines(h):
    h = re.sub(r"(?is)<(script|style|noscript|header|footer|nav|select)\b.*?</\1>", " ", h); h = re.sub(r"(?s)<!--.*?-->", " ", h)
    h = re.sub(r"(?i)<br\s*/?>|</(?:p|div|li|tr|dt|dd|h\d|th|table|ul|ol|section|strong(?=>\s*<(?:p|ul|div)))>", "\n", h)
    t = _html.unescape(re.sub(r"<[^>]+>", " ", h)).replace("\xa0", " ")
    return [x for x in (re.sub(r"[ \t\r]+", " ", l).strip() for l in t.split("\n")) if x]


def images(h, base):
    out = []
    for m in re.finditer(r"<img\b[^>]*?\bsrc\s*=\s*[\"']?([^\"'> ]+)", re.sub(r"(?s)<!--.*?-->", " ", h), re.I):
        u = _html.unescape(m.group(1))
        if re.search(r"btn|icon|ico_|logo|banner|footer|header|gnb|blank|spacer|loading|arrow|qr|kakao|facebook|google|_pop|event_end|signature|floating|nav_|mascot|tooltip|_menu|transition|event_view\.png|top\.png|quick|\.svg|\.gif", u, re.I): continue
        if not re.search(r"\.(?:png|jpe?g|webp)(?:\?|$)|fileName=.+\.(?:png|jpe?g)", u, re.I): continue
        u = urllib.parse.quote(urllib.parse.urljoin(base, u), safe=":/?&=%#+,;@!$'()*~")
        if u not in out: out.append(u)
    return out


def ocr(urls, cap=14):
    if sys.platform != "darwin" or not urls or not _build(OCR, _OCR_SRC): return []
    with tempfile.TemporaryDirectory() as td:
        ps = []
        for i, u in enumerate(urls[:cap]):
            try:
                b = _get(u, raw=True)
                if len(b) < 6000: continue   # 장식용 작은 그림
                p = os.path.join(td, "%02d.png" % i); open(p, "wb").write(b); ps += _split(p, td, i)
            except Exception: pass
        if not ps: return []
        r = subprocess.run([OCR] + ps, capture_output=True, text=True, timeout=240)
    return [l.strip() for l in r.stdout.split("\n") if l.strip()]


def _split(p, td, i):
    """세로로 아주 긴 안내 이미지는 작은 글씨가 뭉개지므로 잘라서 읽는다(sips)"""
    r = subprocess.run(["sips", "-g", "pixelWidth", "-g", "pixelHeight", p], capture_output=True, text=True).stdout
    w, h = [int(x) for x in re.findall(r"pixel(?:Width|Height): (\d+)", r)] or (0, 0)
    if not w or h <= 2600: return [p]
    out, y, j = [], 0, 0
    while y < h and j < 14:
        n = min(2200, h - y); q = os.path.join(td, "%02d_%02d.png" % (i, j))
        subprocess.run(["sips", "-s", "format", "png", "-c", str(n), str(w), "--cropOffset", str(y), "0", p, "--out", q], capture_output=True)
        if os.path.exists(q): out.append(q)
        y += 2100; j += 1
    return out or [p]


def body(x):
    """(글 줄, 이미지 주소)"""
    u, co = x["url"], x["co"]
    if co == "대신증권":
        cid = re.search(r"cid=(\d+)", u).group(1)
        d = json.loads(_get("https://www.daishin.com/content/w/customer/event/eventDetail.ds?m=1109&p=12933&v=12835&proc=query&cid=" + cid, data=b"", headers={"X-Requested-With": "XMLHttpRequest"}))
        c = d.get("contents") or ""
        return lines(c), images(c, "https://www.daishin.com/")
    h = _get(u)
    if co == "한화투자증권":
        m = re.search(r'id="event_frame"[^>]*src="([^"]+)"', h) or re.search(r'<iframe[^>]*src="(/event/[^"]+)"', h)
        if m: u = urllib.parse.urljoin(u, _html.unescape(m.group(1))); h = _get(u)
        else:
            m = re.search(r'id="bbsNoticeCont"[^>]*>(.*?)<div class="bbs_view_util', h, re.S); h = m.group(1) if m else ""
    return lines(h), images(h, u)


def _join(L):
    """이미지에서 줄바꿈으로 끊긴 문장을 잇는다"""
    out = []
    for l in L:
        if out and not _BUL.match(l) and len(out[-1]) >= 24 and not re.search(r"(?:다|요|니다|함|음|됨|불가|가능|제외)[.)!]?$|[:：]$", out[-1]) and len(out[-1]) + len(l) < 150: out[-1] += " " + l
        else: out.append(l)
    return out


def _clean(l):
    return re.sub(r"\s+", " ", re.sub(r"^[\s\-–•·ㆍ※*✓✔▶■●◆|:：]+", "", l)).strip()


def summarize(L):
    """원문 줄 목록 → sm. 제목 줄(대상·혜택·기간…)을 기준으로 나누고 문장은 그대로 옮긴다"""
    S = {k: [] for k, _ in HEAD}; cur = None
    for l in L:
        hit = None
        if len(l) <= 160:
            for k, rx in _H:
                m = rx.match(l)
                if m: hit = (k, m.group(1) or ""); break
        if hit:
            cur = hit[0]
            if hit[1]: S[cur].append(hit[1])
            continue
        if cur: S[cur].append(l)
    out = {}
    for k, n, mx in (("who", 2, 110), ("get", 4, 110), ("how", 4, 110), ("pay", 2, 90), ("note", 4, 120)):
        r = []
        for l in _join(S[k]):
            l = _clean(l)
            if _JUNK.match(l) or _LEGAL.search(l) or len(l) > 170 or l in r: continue
            if k == "note" and not _NOTE.search(l): continue
            if k == "get" and not _WON.search(l): continue
            if k == "pay" and not re.search(r"\d|이내|익월|다음|말|즉시|영업일", l): continue
            if k == "how" and len(l) < 7: continue
            r.append(l if len(l) <= mx else l[:mx - 1].rstrip() + "…")
            if len(r) >= n: break
        if r: out[k] = r
    return out


_FM_SRC = r"""
import Foundation
import FoundationModels
@main struct M { static func main() async {
  let m = SystemLanguageModel(guardrails: .permissiveContentTransformations)
  guard case .available = m.availability else { print("UNAVAILABLE"); return }
  let t = String(data: FileHandle.standardInput.readDataToEndOfFile(), encoding: .utf8)!
  func p(_ n: String, _ d: String) -> DynamicGenerationSchema.Property { .init(name: n, description: d, schema: DynamicGenerationSchema(type: String.self)) }
  func a(_ n: String, _ d: String, _ k: Int) -> DynamicGenerationSchema.Property { .init(name: n, description: d, schema: DynamicGenerationSchema(arrayOf: DynamicGenerationSchema(type: String.self), minimumElements: 0, maximumElements: k)) }
  let root = DynamicGenerationSchema(name: "Summary", properties: [
    p("who", "참여 대상 한 줄, 40자 이내"),
    a("get", "받는 혜택. '조건 → 보상' 형태로 한 줄에 하나. 예: 1천만원 입금 → 상품권 3만원", 5),
    a("how", "참여하려면 할 일을 순서대로, 짧은 명령형", 4)])
  let s = LanguageModelSession(model: m, instructions: "너는 금융 이벤트 안내문을 요약한다. 원문에 적힌 사실과 숫자만 쓰고, 없는 내용은 절대 만들지 않는다. 한국어로 짧게 쓴다.")
  do { let sc = try GenerationSchema(root: root, dependencies: [])
    let r = try await s.respond(to: "다음 안내문을 요약해.\n\n" + t, schema: sc, options: GenerationOptions(temperature: 0))
    print(r.content.jsonString) } catch { print("ERR", error) }
}}
"""
FM = os.path.expanduser("~/Library/Application Support/sunset-kr/evsum")


def _fm(title, L):
    """맥 내장 AI 요약 → {who, get, how} 또는 None(못 쓰는 환경). 잠깐 바쁠 때는 예외 → 다음 시간에 다시"""
    if not _build(FM, _FM_SRC, "-parse-as-library"): return None
    keep = [l for l in L if not _LEGAL.search(l)]
    for n in (3200, 1800, 1000):
        t = ("제목: " + title + "\n" + "\n".join(keep))[:n]
        try: o = subprocess.run([FM], input=t, capture_output=True, text=True, timeout=60).stdout.strip()
        except subprocess.TimeoutExpired: continue   # 긴 글에서 멈추면 더 짧게 다시
        if o.startswith("{"): break
        if re.search(r"rateLimited|concurrentRequests|assetsUnavailable", o): raise RuntimeError("내장 AI 바쁨")
        if "xceededContextWindow" not in o and "context" not in o: return None
    else: return None
    try: d = json.loads(o)
    except ValueError: return None
    nums = set(re.findall(r"\d+(?:\.\d+)?", re.sub(r"(?<=\d),(?=\d)", "", title + "\n" + "\n".join(L))))
    nums |= {str(int(n)) for n in nums if n.isdigit()}
    flat = re.sub(r"[\s,()~]", "", title + "\n" + "\n".join(L))
    MONEY = re.compile(r"(?<![\d.])\d[\d.]*(?:조|억|천만|백만|십만|만|천|백)*원(?:이상|미만|이하|초과|당)?")
    cash = set(MONEY.findall(flat))
    cash |= {re.sub(r"(?:이상|미만|이하|초과|당)$", "", c) for c in cash}
    def money_ok(l):   # 금액은 단위와 '이상·미만'까지 원문과 같아야 한다(3천만원 이상 → 3만원 이상 같은 실수 막기)
        return all(c in cash for c in MONEY.findall(re.sub(r"[\s,()~]", "", l)))
    FL = [re.sub(r"[\s,()]", "", l) for l in L]
    TIER = re.compile(r"이상|미만|이하|초과|~")
    def multi(x):   # 보상 칸이 둘 이상인 줄: 어느 칸이 내 조건인지 알 수 없다
        c = [tuple(MONEY.findall(v)) for v in x.split("|") if MONEY.search(v) and not TIER.search(v)]
        return len(set(c)) > 1
    def has(x, b, top):   # 그 줄에 보상 금액이 있는지. '최대 3만원'은 요약도 '최대'라고 할 때만 인정
        return any(top or not x[:m.start()].endswith("최대") for m in re.finditer(r"(?<![\d.])" + re.escape(b), x))
    def near(a, b, top):   # 두 금액이 원문의 같은 줄이나 바로 아랫줄에 있는지
        for i, x in enumerate(FL):
            if not re.search(r"(?<![\d.])" + re.escape(a), x): continue
            for y in FL[i:i + 2]:
                if y is not x and TIER.search(y) and MONEY.search(y) and not re.match(r"~", y): break   # 아랫줄이 다른 구간이면 그만
                if has(y, b, top) and not multi(y): return True
        return False
    def pair_ok(l):   # 'A 이상 → B' 짝: 앞쪽 조건 금액과 뒤쪽 보상 금액이 원문에서 붙어 있어야 한다
        c = re.sub(r"[\s,()]", "", l); th = [m for m in re.finditer(r"(?<![\d.])\d[\d.]*(?:조|억|천만|백만|십만|만|천|백)*원?(?=이상|~|초과)", c)]
        for m in MONEY.finditer(c):
            if re.search(r"(?:이상|미만|이하|초과)$", m.group()) or c[m.end():m.end() + 1] == "~": continue
            pre = [t for t in th if t.end() <= m.start()]
            ar = c.find("→")
            if not pre and 0 <= ar < m.start(): pre = [t for t in MONEY.finditer(c) if t.end() <= ar]
            if pre and not near(pre[-1].group(), m.group(), c[:m.start()].endswith("최대")): return False
            q = re.match(r"(\d+)원$", m.group())
            if q and q.group(1) + "%" in flat: return False   # '300%'를 '300원'으로 잘못 읽은 경우
        return True
    def ok(l):   # 원문에 없는 숫자가 하나라도 있으면 버린다
        if not money_ok(l) or not pair_ok(l): return False
        v = re.findall(r"\d+(?:\.\d+)?", re.sub(r"(?<=\d),(?=\d)", "", l))
        return len(l) >= 4 and all(n in nums or (n.isdigit() and str(int(n)) in nums) for n in v) and not re.search(r"원문에|없습니다|명시되지|예시|없음$", l)
    out = {}
    w = _clean(str(d.get("who") or ""))
    if w and ok(w): out["who"] = [w[:90]]
    for k, mx in (("get", 14), ("how", 4)):
        r = []
        for l in d.get(k) or []:
            l = _clean(str(l))[:500 if k == "get" else 110]   # 혜택은 금액 중간에서 잘리지 않게 넉넉히
            if l and not ok(l):
                if k == "get": out["cut"] = 1   # 버린 줄이 있으면 '일부만 요약'으로 표시
                continue
            if l and l not in r and (k != "get" or _WON.search(l)): r.append(l)
        if r: out[k] = r[:mx]
    return out


_U = {"조": 1e12, "억": 1e8, "천만": 1e7, "백만": 1e6, "십만": 1e5, "만": 1e4, "천": 1e3, "백": 100, "": 1}
_AMT = re.compile(r"(?<![\d.])(\d[\d.]*)(조|억|천만|백만|십만|만|천|백)?(?:(\d+)(천만|백만|만))?원?(?=(이상|~|초과|미만|이하)?)")


def _won_norm(t):
    """'1천5백만원'·'1억 5천만원'·'1만 5천원'처럼 단위가 겹친 금액을 숫자 하나로 바꾼다(1500만원·15000만원·15000원).
    '1억 40만원'(1억 넣으면 40만원)처럼 두 금액을 나란히 쓴 표는 합치지 않는다. 수집 파일은 하나씩 따로 받아 쓰므로 ev_a·ev_b·ev_c·ev_coin·ev_sum에 같은 함수를 둔다"""
    f = lambda v: float((v or "0").replace(",", ""))
    t = re.sub(r"(\d[\d,]*(?:\.\d+)?)\s*억\s*(?:(\d)\s*천\s*(?:(\d)\s*백)?\s*(?:(\d)\s*십)?|(\d{1,2},?\d{3}|\d{3}))\s*만(?=\s*원)",
               lambda m: "%d만" % round(f(m[1]) * 10000 + f(m[2]) * 1000 + f(m[3]) * 100 + f(m[4]) * 10 + f(m[5])), t or "")
    t = re.sub(r"(?<![\d.,])(?:(\d)\s*천\s*(\d)\s*백\s*(?:(\d)\s*십\s*)?|(\d)\s*백\s*(\d)\s*십\s*)만(?=\s*원)",
               lambda m: "%d만" % (f(m[1]) * 1000 + (f(m[2]) + f(m[4])) * 100 + (f(m[3]) + f(m[5])) * 10), t)
    return re.sub(r"(?<![\d.,])(\d[\d,]*)\s*만\s*(\d)\s*천(?:\s*(\d)\s*백)?(?=\s*원)", lambda m: "%d" % (f(m[1]) * 10000 + f(m[2]) * 1000 + f(m[3]) * 100), t)


def _row(c):
    """공백 뺀 한 줄 → (이 구간의 시작 금액, [보상 금액])"""
    st, rw, up = None, [], False; c = _won_norm(c)
    for m in _AMT.finditer(c):
        u = m.group(2) or ""
        if not u and not m.group().endswith("원"): continue
        try: v = float(m.group(1).rstrip(".")) * _U[u] + (float(m.group(3)) * _U[m.group(4)] if m.group(3) else 0)
        except ValueError: continue
        if m.group(5) in ("이상", "초과", "~") and st is None: st = v
        elif m.group(5) in ("미만", "이하", "이상", "초과", "~"): up = True
        elif c[:m.start()].endswith("~"): up = True
        else: rw.append(v)
    return st, rw, up


def audit(sm, L):
    """원문 구간표(얼마 이상 → 얼마)와 요약을 맞춰 본다. 같은 조건에 보상이 여럿인데 요약이 일부만 적었으면 그 줄을 빼고, 빠진 구간이 있으면 part 표시"""
    if not sm.get("get"): return sm
    T = {}; R = [_row(re.sub(r"[\s,()]", "", l)) if len(l) <= 90 else (None, [], False) for l in L]
    for i, (st, rw, up) in enumerate(R):
        if st is None or st < 1e5: continue
        if not rw and i + 1 < len(R) and R[i + 1][0] is None: rw = R[i + 1][1]
        rw = {v for v in rw if v <= st}
        if rw: T.setdefault(st, set()).update(rw)
    if not T: return sm
    G = [(l, _row(re.sub(r"[\s,()]", "", l))) for l in sm["get"]]; H = {}
    for l, (st, rw, _) in G:
        if st in T: H.setdefault(st, set()).update(rw)
    bad = {st for st in H if len(T[st]) > 1 and not T[st] <= H[st]}
    keep = [l for l, (st, rw, _) in G if st not in bad and not (st in T and rw and not set(rw) & T[st])]
    sm = dict(sm)
    if len(keep) < len(G) or len(T) >= 2 and set(T) - set(H): sm["part"] = 1
    if keep: sm["get"] = keep
    else: sm.pop("get")
    return sm


def one(x, common=frozenset()):
    t, im = body(x)
    t = [l for l in t if l not in common]
    im = [u for u in im if u not in common and allowed(u)][:14]
    o = ocr(im)
    L = o + t if len("".join(t)) < 2500 or len(o) > 12 else t + o
    if len("".join(L)) < 60: return {"im": im[:10]} if im else {}
    sm = summarize(L); sm = {k: sm[k] for k in ("pay", "note", "who", "get", "how") if k in sm}
    f = _fm(x["title"], L)
    if f and (f.get("get") or f.get("how")):
        if f.pop("cut", 0): f["part"] = 1
        sm = {**{k: v for k, v in sm.items() if k in ("pay", "note")}, **f, "ai": 1}
        sm = audit(sm, L)
    if im: sm["im"] = im[:10]
    return sm


def _cards():
    """카드사 공식 이벤트 중 돈이 걸린 것(card.json의 cev)"""
    try: L = json.load(open(os.path.join(os.environ["SITE_DIR"], "card.json"), encoding="utf-8")).get("cev") or []
    except Exception: return []
    return sorted([x for x in L if (x.get("amt") or 0) > 0 and not x.get("web") and x.get("cat") not in ("무이자 할부", "금융·보험")], key=lambda x: -x["amt"])


def _card_text(x):
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import ev_card
    ev_card.BUDGET[0] = time.time() + 400
    return [l.strip() for l in ev_card.detail(x).split("\n") if l.strip()]


def _coin_text(x):
    n = re.search(r"id=(\d+)", x["url"]).group(1)
    b = (json.loads(_get("https://api-manager.upbit.com/api/v1/announcements/" + n))["data"].get("body") or "")
    return lines(re.sub(r"!\[[^\]]*\]\([^)]*\)", " ", b))


def text_only(x, L):
    if len("".join(L)) < 60: return {}
    sm = summarize(L); f = _fm(x["title"], L)
    if f and f.pop("cut", 0): f["part"] = 1
    if f and (f.get("get") or f.get("how")): sm = {**{k: v for k, v in sm.items() if k in ("pay", "note")}, **f, "ai": 1}
    return audit(sm, L)


def tidy(sm):
    """군더더기 줄을 걸러낸다: 인증·조회수·'당사 사정으로 변경' 같은 상투구, 거의 같은 주의 문장, 한 줄에 몰린 1. 2. 3."""
    o = {k: v for k, v in sm.items() if k in ("ai", "im", "part")}; o["v"] = V
    bad = re.compile(r"인증\s*범위|마이데이터|유효기간\s*:|조회\s*(?:수)?\s*:?\s*\d|목록\s*보기|^\(?단,|문의$|\d{4}-\d{4}|재산상\s*이익|사정(?:에|으로|상).{0,40}(?:변경|중단|종료)|금융당국|아래\s*조건을|불공정\s*거래|허수성")
    for k, n in (("who", 2), ("get", 14), ("how", 5), ("pay", 1), ("note", 3)):
        r = []
        for l in sm.get(k) or []:
            for q in (re.split(r"\s+(?=\d\.\s)", l) if k == "how" else re.split(r",\s+(?=[^,→]{2,40}(?:이상|~|초과)[^,→]{0,30}→)", l) if k == "get" else [l]):
                q = re.sub(r"^(?:\d\.\s+|조건\s*→\s*|혜택\s*\d\s*→\s*)", "", q).strip(" ,·")
                if len(q) < 4 or bad.search(q): continue
                if k == "get" and re.search(r"제세공과금|자격\s*상실|원금\s*손실|손실\s*\(|^미적용|^\d[\d,]*\s*(?:억|천만|백만|만)?\s*원$", q): continue
                if k == "get" and (q.endswith("→") or re.match(r"(?:전원|모두|누구나)\s*→", q) and any(q.split("→")[1].strip() in e for e in sm["get"] if e != l)): continue   # 표의 최고 금액을 '전원'으로 잘못 읽은 줄
                if k == "pay" and not re.search(r"지급|발송|입금|제공|발표", q): continue
                if k == "note" and (len(q) < 12 or not _NOTE.search(q)): continue
                z = re.sub(r"\W", "", q)
                if any(z[:22] == re.sub(r"\W", "", e)[:22] for e in r): continue
                r.append(q)
        if k == "get":   # 왼쪽 조건이 똑같은데 보상만 다른 줄은 구간을 잃어버린 것 → 빼고 '더 있음' 표시
            lf = [re.sub(r"\s", "", q.split("→")[0]) if "→" in q and re.search(r"\d|배", q.split("→")[0]) else None for q in r]
            b = {x for x in lf if x and lf.count(x) > 1}
            if b: r = [q for q, x in zip(r, lf) if x not in b]; o["part"] = 1
        if r: o[k] = r[:n]
    return o


def collect(ev=None, cards=None, cx=None, cap=40, sec=420):
    if sys.platform != "darwin": return []
    if ev is None:
        d = json.load(open(os.path.join(os.environ["SITE_DIR"], "rate.json"), encoding="utf-8"))
        ev, cx, cards = [x for x in d.get("ev") or [] if not x.get("web")], d.get("cx") or [], _cards()
    t0, out, com = time.time(), [], {}
    today = time.strftime("%Y-%m-%d", time.gmtime(time.time() + 9 * 3600))
    new = lambda x: (x.get("sm") or {}).get("v") != V and x.get("url") and (x.get("end") or "9") >= today
    todo = [("cx", x) for x in cx or [] if x.get("x") == "업비트" and new(x)] + [("ev", x) for x in ev if x["co"] not in SKIP and new(x)] + [("cd", x) for x in cards or [] if new(x)]
    for k, x in todo:
        if len(out) >= cap or time.time() - t0 > sec: break
        nm = x.get("co") or x.get("x")
        try:
            if k != "cx" and not allowed(x["url"]): out.append({"url": x["url"], "sm": {"v": V}}); continue
            if k == "cx": sm = text_only(x, _coin_text(x))
            elif k == "cd": sm = text_only(x, _card_text(x))
            else:
                if nm not in com:   # 같은 회사 다른 이벤트에도 똑같이 나오는 줄·그림은 메뉴·광고라 뺀다
                    sib = next((y for y in ev if y["co"] == nm and y["url"] != x["url"]), None); com[nm] = frozenset()
                    if sib:
                        a, b = body(x), body(sib); com[nm] = frozenset((set(a[0]) & set(b[0]) - {l for l in a[0] if any(r.match(l) for _, r in _H)}) | (set(a[1]) & set(b[1])))
                sm = one(x, com[nm])
            out.append({"url": x["url"], "sm": tidy(sm)}); time.sleep(0.3)
        except Exception as e:
            print(f"[ev_sum] {nm} {x['url'][-40:]} 건너뜀: {type(e).__name__}: {str(e)[:80]}", file=sys.stderr)
    return out


if __name__ == "__main__":   # 처음 한 번 채우기: ev_sum.py rate.json card.json 결과.json
    d = json.load(open(sys.argv[1])); c = json.load(open(sys.argv[2]))
    cs = [x for x in c.get("cev") or [] if (x.get("amt") or 0) > 0 and not x.get("web") and x.get("cat") not in ("무이자 할부", "금융·보험")]
    r = collect(d["ev"], sorted(cs, key=lambda x: -x["amt"]), d.get("cx"), cap=999, sec=5400)
    json.dump(r, open(sys.argv[3], "w"), ensure_ascii=False, indent=0)
    print(len(r), "요약 있음", sum(1 for x in r if x["sm"].get("get") or x["sm"].get("how")), "이미지", sum(1 for x in r if x["sm"].get("im")))
