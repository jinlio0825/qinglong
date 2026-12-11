#!/usr/bin/env python3
import os, json, urllib.request

BASE_URL = "https://api.vip.miui.com"
try:\n    cookie_str = open("/tmp/mi_cookie.txt").read().strip()\nexcept:\n    cookie_str = os.getenv("MI_COOKIE", "").strip()

if not cookie_str:
    print("MI_COOKIE not set")
    exit(1)

headers = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/144.0.0.0 Safari/537.36 MicroMessenger/7.0.20.1781(0x6700143B) NetType/WIFI MiniProgramEnv/Windows WindowsWechat/WMPF",
    "Cookie": cookie_str,
    "Referer": "https://servicewechat.com/wx240a4a764023c444/80/page-frame.html",
    "Accept": "application/json, text/plain, */*",
    "Content-Type": "application/x-www-form-urlencoded",
    "xweb_xhr": "1",
}

# 查签到页
req = urllib.request.Request(BASE_URL + "/mtop/planet/wechat/checkin/mypagedata?wx_vip_ph=62wvXHJvtNchuYIiwKeI0w", headers=headers)
resp = urllib.request.urlopen(req, timeout=15)
page = json.loads(resp.read().decode("utf-8", "replace"))
print("mypagedata:", json.dumps(page, ensure_ascii=False)[:200])

# 提交签到
sign_url = BASE_URL + "/mtop/planet/wechat/member/addCommunityGrowUpPointByActionV2"
data = ("action=WECHAT_CHECKIN_TASK").encode()
req2 = urllib.request.Request(sign_url, data=data, method="POST", headers=headers)
resp2 = urllib.request.urlopen(req2, timeout=15)
result = json.loads(resp2.read().decode("utf-8", "replace"))
if result.get("message") == "success":
    print("Direct checkin SUCCESS")
else:
    print("Direct checkin result:", json.dumps(result, ensure_ascii=False)[:200])

