import hashlib, json, os, time, uuid, urllib.request, urllib.error
YYB="http://192.168.31.102:6712"; TOK="3z1w6KMtRnkhiZRbYUXMfJlKYDqmqTYyQV1IlkxQ"
def md5h(s): return hashlib.md5(s.encode()).hexdigest()
req = urllib.request.Request(YYB+"/wxapp/getCode", data=json.dumps({"ref":"6","app_id":"wx52ae177248081591"}).encode(),
    headers={"Content-Type":"application/json","Authorization":"Bearer "+TOK}, method="POST")
with urllib.request.urlopen(req, timeout=60) as r:
    d = json.loads(r.read())
code = d["data"]["result"]["code"]
print("code:", code[:8])
ts = int(time.time()*1000); nami = uuid.uuid4().hex[:16]
ashe = md5h(md5h("wechatopenapi.minilogin") + str(ts) + nami)
headers = {
 "Content-Type":"application/json","Accept":"*/*",
 "Referer":"https://servicewechat.com/wx52ae177248081591/828/page-frame.html",
 "User-Agent":"Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/144.0.0.0 Safari/537.36 MicroMessenger/7.0.20.1781(0x6700143B) NetType/WIFI MiniProgramEnv/Windows WindowsWechat/WMPF WindowsWechat(0x63090a13) UnifiedPCWindowsWechat(0xf254210b) XWEB/26318",
 "X-App-Sr":"20","X-Ashe":ashe,"X-Garen":str(ts),"X-Nami":nami,
 "X-Platform":"mini","X-Session-Id":str(uuid.uuid4()),"X-Version":"3.23.2.1",
 "x-Annie":"XC","x-City":"0","x-Teemo":"0","x-Vayne":"0","xweb_xhr":"1",
 "methodName":"WechatOpenapiService.MiniLogin","serverName":"WechatOpenapi","version":"3.23.2.1","appid":"20",
}
body = json.dumps({"code":code,"app_id":20}).encode()
req2 = urllib.request.Request("https://gw.xiaocantech.com/rpc", data=body, headers=headers, method="POST")
try:
    with urllib.request.urlopen(req2, timeout=30) as r:
        print("OK", r.read().decode()[:300])
except urllib.error.HTTPError as e:
    print("HTTP", e.code)
    print("headers:", dict(e.headers))
    print("body:", e.read().decode()[:500])
