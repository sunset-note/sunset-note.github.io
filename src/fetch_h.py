import json, time, urllib.request, sys, calendar
OUT=sys.argv[1]
def get(url):
    for i in range(6):
        try:
            r=urllib.request.Request(url,headers={"User-Agent":"Mozilla/5.0"})
            return json.load(urllib.request.urlopen(r,timeout=30))
        except Exception as e:
            print("retry",url,e); time.sleep(2+i)
    raise SystemExit("fail "+url)
def ts(s): return calendar.timegm(time.strptime(s,"%Y-%m-%dT%H:%M:%S"))
OHL={}   # 거래소 → {봉 시작: [시가, 고가, 저가]} (일봉 시고저 김프를 그 시각 환율로 계산할 때 쓴다)
def hourly(ex, base, market, stop, z):
    res={}; to=""; ohl=OHL.setdefault(ex,{})
    while True:
        d=get(f"{base}/v1/candles/minutes/60?market={market}&count=200"+(f"&to={to}" if to else ""))
        if not isinstance(d,list) or not d: break
        for c in d:   # 키 = 봉 시작 UTC epoch
            k=ts(c["candle_date_time_utc"]); res[k]=c["trade_price"]; ohl[k]=[c["opening_price"],c["high_price"],c["low_price"]]
        last=d[-1]["candle_date_time_utc"]
        if len(d)<200 or last<stop: break
        to=last+z if z else d[-1]["candle_date_time_kst"]
        time.sleep(0.12)
    return res
def fx():
    d=get("https://query1.finance.yahoo.com/v8/finance/chart/KRW=X?range=730d&interval=60m")
    r=d["chart"]["result"][0]; res={}
    for t,c in zip(r["timestamp"],r["indicators"]["quote"][0]["close"]):
        if c: res[t - t%3600]=c
    return res
data={"upbit":hourly("upbit","https://api.upbit.com","KRW-USDT","2024-01-01","Z"),
      "bithumb":hourly("bithumb","https://api.bithumb.com","KRW-USDT","2024-01-01",""),
      "fx":fx()}
for k,v in data.items(): print(k,len(v),time.strftime("%Y-%m-%d %H",time.gmtime(min(v))),time.strftime("%Y-%m-%d %H",time.gmtime(max(v))))
data.update({k+"_ohl":v for k,v in OHL.items()})
json.dump({k:{str(a):b for a,b in v.items()} for k,v in data.items()},open(OUT,"w"))
