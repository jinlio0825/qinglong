import json, urllib.request, urllib.error
# 用一个只读轻请求试 (SilkwormService.GetGlobalConfig 不需要 token?)
req = urllib.request.Request("https://gw.xiaocantech.com/rpc", data=b'{}', headers={
    "Content-Type":"application/json",
    "methodName":"SilkwormService.GetGlobalConfig","serverName":"Silkworm",
    "version":"3.23.2.1","X-Version":"3.23.2.1","appid":"20","X-Platform":"mini",
    "x-Annie":"XC","xweb_xhr":"1",
    "User-Agent":"Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/144 Safari/537.36",
}, method="POST")
try:
    with urllib.request.urlopen(req, timeout=15) as r:
        print("OK", r.status, r.read().decode()[:200])
except urllib.error.HTTPError as e:
    print("HTTP", e.code, e.read().decode()[:100])
