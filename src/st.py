# 운영 탭용 수집 상태(status.json) 기록 도우미.
#   python3 -I st.py status.json job <이름> <종료코드> <오류로그파일>   : 빌드 단계 하나의 성공·실패
#   (rate.py는 같은 파일의 "src"에 금융사별 상태를 직접 쓴다: record_sources)
# 연속 실패 횟수(streak)와 마지막 성공 시각(last_ok)을 이어서 센다. 비밀값은 넣지 않는다.
import contextlib, fcntl, json, os, sys, time

@contextlib.contextmanager
def lock(path):
    """빌드 단계들이 동시에 돌 때 status.json을 서로 덮어쓰지 않게(읽기~쓰기 사이를 잠근다)"""
    with open(path + ".lock", "w") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        try: yield
        finally: fcntl.flock(f, fcntl.LOCK_UN)

def load(path):
    try: return json.load(open(path))
    except Exception: return {}

def save(path, d):
    d["t"] = int(time.time())
    tmp = path + ".tmp"
    json.dump(d, open(tmp, "w"), ensure_ascii=False, separators=(",", ":"))
    os.replace(tmp, path)

def mark(prev, ok, err="", n=None, maint=False):
    """이전 기록(prev)에 이번 결과를 이어 붙인 새 기록"""
    now = int(time.time())
    r = {"ok": ok, "at": now, "last_ok": now if ok else (prev or {}).get("last_ok", 0)}
    # 점검·영업시간 외·봇 차단처럼 예정된 실패는 연속 실패로 세지 않는다(알림 안 감).
    # 0으로 되돌리지도 않는다: 밤마다 0이 되면 낮에 진짜로 고장 난 곳이 24번을 못 채워 알림이 영영 안 간다(2027-01-02)
    old = (prev or {}).get("streak", 0)
    r["streak"] = 0 if ok else old if maint else old + 1
    if n is not None: r["n"] = n
    if err: r["err"] = err[:200]
    if maint: r["maint"] = True
    return r

def job(path, name, code, logf):
    with lock(path): _job(path, name, code, logf)

def _job(path, name, code, logf):
    d = load(path); jobs = d.setdefault("jobs", {})
    err = ""
    try:
        lines = [l.strip() for l in open(logf, encoding="utf-8", errors="ignore") if l.strip()]
        err = lines[-1] if lines else ""
    except Exception: pass
    ok = str(code) == "0"
    jobs[name] = mark(jobs.get(name), ok, "" if ok else err)
    save(path, d)

if __name__ == "__main__":
    if sys.argv[2] == "job": job(sys.argv[1], sys.argv[3], sys.argv[4], sys.argv[5])
