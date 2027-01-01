#!/bin/bash
# 페이지 빌드(맥미니 sunset-site/build_site.sh가 매시간 실행): 시세·공모주 데이터를 새로 받아 index.html과 cal.json(캘린더 후보)을 만든다.
# 상태 파일(src/ipo_track.json, src/float_cache.json)도 갱신되므로 함께 커밋한다.
set -e
S="$(cd "$(dirname "$0")" && pwd)"; R="$(dirname "$S")"; T=$(mktemp -d); trap 'rm -rf "$T"' EXIT
cd "$T"
# 운영 탭용: 단계 하나를 돌리고 성공·실패를 status.json에 남긴다(실패해도 빌드는 계속)
run(){ n="$1"; shift; c=0; "$@" 2> "$T/err.txt" || c=$?; cat "$T/err.txt" >&2; python3 -I "$S/st.py" "$R/status.json" job "$n" "$c" "$T/err.txt" || true; return 0; }
# 국내 회선에서만 돌린다(38커뮤니케이션은 해외 서버를 막아 두었고, 우회하지 않는다)
[ -n "$GITHUB_ACTIONS" ] && { echo "이 빌드는 맥미니에서만 돌립니다"; exit 1; }
export SITE_DIR="$R"
# 카드 안내문 원문이 든 자료는 저장소에 올리지 않고 맥미니에만 둔다. 공개용 card.json은 card_pub.mjs가 원문을 빼고 만든다
export PRIV_DIR="${PRIV_DIR:-$HOME/Library/Application Support/sunset-site/private}"; mkdir -p "$PRIV_DIR"
END=$(TZ=Asia/Seoul python3 -c "import datetime;print(datetime.date.today()-datetime.timedelta(1))")
# 김프 시세·공모주(38)가 실패해도 아래 금리·예치·카드 수집은 계속 돈다. 둘 다 성공했을 때만 페이지를 다시 그린다(아니면 기존 index.html 유지)
runc(){ n="$1"; shift; c=0; "$@" 2> "$T/err.txt" || c=$?; cat "$T/err.txt" >&2; python3 -I "$S/st.py" "$R/status.json" job "$n" "$c" "$T/err.txt" || true; return $c; }
# 김프·공모주와 상관없는 수집(시총·거래소 예치·금리·카드)은 처음부터 함께 돌린다(차례로 돌리면 30분 가까이 걸림).
# 단계마다 출력·오류를 따로 모았다가 끝에서 순서대로 찍는다. status.json은 st.py가 잠그고 쓴다
bg(){ id="$1"; n="$2"; shift 2; ( c=0; "$@" > "$T/out.$id" 2> "$T/err.$id" || c=$?; python3 -I "$S/st.py" "$R/status.json" job "$n" "$c" "$T/err.$id" || true ) & }
# 시가총액 Top10(미국·한국). 실패하면 기존 mcap.json을 그대로 둔다
bg mcap "시총 Top10" python3 -I "$S/mcap.py" "$R/mcap.json"
# 거래소 예치 상품. 실패해도 페이지 빌드는 막지 않는다
bg earn "거래소 예치" python3 -I "$S/earn.py" "$R/earn.json"
# 금리 비교(저축은행 파킹통장 공시)·증권사 이벤트. 실패하면 기존 rate.json을 둔다
bg rate "금리·이벤트" python3 -I "$S/rate.py" "$R/rate.json"
bg card "카드 이벤트" python3 -I "$S/card.py" "$PRIV_DIR/card.json"
ok=1
runc "김프 시세" sh -c 'python3 -I "$1/fetch.py" raw.json && python3 -I "$1/build.py" raw.json kimp.json "$2" && python3 -I "$1/fetch_h.py" rawh.json && python3 -I "$1/build_h.py" rawh.json kimp.json all.json' _ "$S" "$END" || ok=0
run "DART 수요예측" python3 -I "$S/dart_fc.py"
iok=1; runc "공모주(38)" python3 -I "$S/ipo.py" ipo.json || { ok=0; iok=0; }
# 미국 ETF 백테스터용 2004년 이전 원/달러(FRED DEXKOUS). 실패하면 빈 배열
curl -s -m 60 "https://fred.stlouisfed.org/graph/fredgraph.csv?id=DEXKOUS" > fred.csv || true
python3 -I -c "
import json
try: r=[[d,round(float(v),2)] for d,v in (l.split(',') for l in open('fred.csv').read().splitlines()[1:]) if d<'2004-01-01' and v not in ('','.')]
except Exception: r=[]
open('fxold.json','w').write(json.dumps(r,separators=(',',':')))"
if [ "$ok" = 1 ]; then
# 김프 과거 자료는 kimp.js로 따로 둔다(하루 한 번쯤만 바뀌어 매시간 다시 받지 않음). 나누기에 실패하면 기존 페이지를 그대로 둔다
if runc "김프 자료 나누기" sh -c 'python3 -I "$1/split.py" all.json kimp.js tail.json > kv.txt' _ "$S"; then KV=$(cat kv.txt)
python3 -I -c "import sys;t=open(sys.argv[1]).read();d=open(sys.argv[2]).read();i=open(sys.argv[3]).read().replace('</','<\\/');f=open(sys.argv[5]).read();open(sys.argv[4],'w').write(t.replace('__DATA__',d).replace('__KV__',sys.argv[6]).replace('__IPO__',i).replace('__FXOLD__',f))" "$S/template.html" tail.json ipo.json page.html fxold.json "$KV"
{ printf '<!doctype html>\n<html lang="ko">\n<head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover"><link rel="icon" href="favicon.svg" type="image/svg+xml"><link rel="icon" href="favicon-32.png" sizes="32x32" type="image/png"><link rel="apple-touch-icon" href="apple-touch-icon.png"><meta name="theme-color" content="#7f6bb8"></head>\n<body style="margin:0">\n'; cat page.html; printf '\n</body>\n</html>\n'; } > "$R/index.html"
cp kimp.js "$R/kimp.js"; git -C "$R" add kimp.js   # build_site.sh가 함께 커밋한다
fi
fi
if [ "$iok" = 1 ]; then
python3 -I "$S/cal.py" ipo.json > "$T/cal.json" && cp "$T/cal.json" "$R/cal.json"
# 새 수요예측 결과를 바로 반영해 예상 시초·균등을 다시 계산(DART 실적 수집 없이 모델만)
DART_KEY= run "공모주 예측 모델" python3 -I "$S/dart_eq.py"
fi
# 함께 돌린 수집이 끝나길 기다렸다가 로그를 단계 순서대로 남긴다
wait
run "카드 공개 자료" node "$S/card_pub.mjs" "$PRIV_DIR/card.json" "$R/card.json"
for id in mcap earn rate card; do cat "$T/out.$id" 2>/dev/null; cat "$T/err.$id" >&2 2>/dev/null; done
echo "빌드 완료: $END까지"
