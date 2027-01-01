#!/usr/bin/env python3
"""김프 자료를 둘로 나눈다: 거의 안 바뀌는 과거 부분은 kimp.js(브라우저가 저장해 두고 다시 씀), 최근 며칠은 index.html에.
사용: split.py all.json kimp.js tail.json  → 마지막 줄에 kimp.js 내용 지문(주소 뒤 ?v=)을 찍는다.
자르는 곳은 END(어제) 사흘 전으로 고정이라 같은 날에는 과거 부분이 그대로다. 합치는 코드는 template.html의 RAW."""
import datetime as dt, hashlib, json, sys
H = 3600; KEEP = 3
def split(d):
    cut = dt.date.fromisoformat(d["end"]) - dt.timedelta(KEEP)
    ct = int(dt.datetime(cut.year, cut.month, cut.day, tzinfo=dt.timezone.utc).timestamp())
    old = {"ex": {}, "h": {}}; new = {k: v for k, v in d.items() if k not in old}; new["ex"] = {}; new["h"] = {}
    for g, ids in (("ex", d["ex"]), ("h", d["h"])):
        for x, r in ids.items():
            i = (cut - dt.date.fromisoformat(r["d0"])).days if g == "ex" else (ct - r["t0"]) // H
            n = len(r["fx"])
            if not 0 <= i <= n or any(len(v) != n for v in r.values() if isinstance(v, list)): raise SystemExit(f"김프 자료 길이가 이상함: {g} {x} {i}/{n}")
            old[g][x] = {k: v[:i] if isinstance(v, list) else v for k, v in r.items()}
            new[g][x] = {k: v[i:] if isinstance(v, list) else v for k, v in r.items()}
            new[g][x]["d0" if g == "ex" else "t0"] = cut.isoformat() if g == "ex" else r["t0"] + i * H
    return old, new
if __name__ == "__main__":
    old, new = split(json.load(open(sys.argv[1])))
    js = "window.KRAW=" + json.dumps(old, separators=(",", ":")) + ";\n"
    open(sys.argv[2], "w").write(js); json.dump(new, open(sys.argv[3], "w"), separators=(",", ":"))
    print(hashlib.sha1(js.encode()).hexdigest()[:10])
