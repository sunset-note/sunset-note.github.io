# 코인 거래소 이벤트: 업비트·빗썸 공식 공지 API만 읽는다(로그인·우회 없음).
#   업비트: api-manager.upbit.com 공지 목록(category=event) + 공지 본문(이벤트 기간·방식)
#   빗썸: api.bithumb.com/v1/notices (공식 Open API, 최근 20건뿐) 중 '이벤트' 분류. 본문 페이지는 봇 차단이라 읽지 않는다
# 결과 한 건: {x 거래소, title, start, end, url, hw[방식들], pub 게시일}
import json, re, sys, time, html, urllib.request, datetime

UA = {"User-Agent": "Mozilla/5.0 (sunset-note rate collector)", "Accept": "application/json"}

def _get(url):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=20) as r:
        return json.loads(r.read().decode("utf-8"))

def _today():
    return (datetime.datetime.utcnow() + datetime.timedelta(hours=9)).strftime("%Y-%m-%d")

def _how(s):
    s = s or ""
    out = []
    if re.search(r"선착순", s): out.append("선착순")
    if re.search(r"추첨|럭키|랜덤\s*추첨|당첨자\s*발표", s): out.append("추첨")
    if re.search(r"TOP\s*\d*|랭킹|순위", s, re.I): out.append("랭킹")
    if re.search(r"전원|100%\s*(지급|증정)|모든\s*참여자|N분의\s*1|n분의\s*1|1/N|1/n|나눠\s*드", s): out.append("전원")
    if re.search(r"에어드랍|에어드롭", s) and not out: out.append("에어드랍")
    return out

_D = r"(20\d\d)[-.\s]+(\d{1,2})[-.\s]+(\d{1,2})"
def _period(t):
    for lab in (r"이벤트\s*기간",):   # 공지 전체 기간으로 확실한 것만. 나머지는 본문 날짜 범위로
        m = re.search(lab + r"\s*[:：]?\s*" + _D + r".{0,40}?~\s*" + r"(?:(20\d\d)[-.\s]+)?(\d{1,2})[-.\s]+(\d{1,2})", t)
        if m:
            y, mo, d = m.group(1), int(m.group(2)), int(m.group(3))
            y2 = m.group(4) or y
            return "%s-%02d-%02d" % (y, mo, d), "%s-%02d-%02d" % (y2, int(m.group(5)), int(m.group(6)))
    return "", ""

def _txt(b):
    t = re.sub(r"<[^>]+>", " ", b or "")
    t = re.sub(r"!\[[^\]]*\]\([^)]*\)", " ", html.unescape(t))
    return re.sub(r"\s+", " ", t)

def upbit():
    out, today = [], _today()
    for page in (1, 2):
        j = _get("https://api-manager.upbit.com/api/v1/announcements?os=web&page=%d&per_page=20&category=event" % page)
        for n in j["data"]["notices"]:
            if "이벤트 종료" in n.get("title", ""):
                continue
            pub = (n.get("first_listed_at") or n.get("listed_at") or "")[:10]
            if pub and pub < (datetime.date.fromisoformat(today) - datetime.timedelta(days=45)).isoformat():
                continue
            st, en, body = "", "", ""
            try:
                d = _get("https://api-manager.upbit.com/api/v1/announcements/%d" % n["id"])["data"]
                raw = d.get("body", "") or ""
                body = _txt(raw)
                st, en = _period(body)
                # 공지마다 일정 쓰는 법이 달라, 지급일 줄을 뺀 본문 날짜 중 가장 이른/늦은 날을 기간으로 본다
                ds = sorted({"%s-%02d-%02d" % (m.group(1), int(m.group(2)), int(m.group(3)))
                             for ln in raw.splitlines() if not re.search(r"지급|발표|안내\s*예정", ln)
                             for m in re.finditer(r"(20\d\d)-(\d{1,2})-(\d{1,2})", ln)})
                if ds:
                    st = st or ds[0]
                    en = en or ds[-1]   # 본문에 "이벤트 기간"이 있으면 그 끝날을 쓴다
                time.sleep(0.3)
            except Exception as e:
                print("[ev_coin] 업비트 %s 본문 건너뜀: %s" % (n["id"], str(e)[:120]), file=sys.stderr)
            if en and en < today:
                continue
            out.append({"x": "업비트", "title": n["title"].strip(), "start": st, "end": en, "pub": pub,
                        "url": "https://upbit.com/service_center/notice?id=%d" % n["id"],
                        "hw": _how(n["title"] + " " + body[:4000]),
                        "apply": bool(re.search(r"참여\s*(신청|하기)|신청\s*(필수|해\s*주)", body))})
    return out

def bithumb():
    out = []
    for n in _get("https://api.bithumb.com/v1/notices?count=20"):
        if "이벤트" not in (n.get("categories") or []):
            continue
        pub = (n.get("published_at") or "")[:10]
        out.append({"x": "빗썸", "title": n["title"].strip(), "start": pub, "end": "", "pub": pub,
                    "url": n.get("pc_url", ""), "hw": _how(n["title"]), "apply": None})
    return out

def collect():
    res = []
    for nm, f in (("업비트", upbit), ("빗썸", bithumb)):
        try:
            res += f()
        except Exception as e:
            print("[ev_coin] %s 건너뜀: %s" % (nm, str(e)[:200]), file=sys.stderr)
    return res

if __name__ == "__main__":
    L = collect()
    for x in L: print(x["x"], x["pub"], x["start"], "~", x["end"], x["hw"], x["title"][:60])
    print(len(L))
