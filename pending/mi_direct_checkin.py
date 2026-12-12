#!/usr/bin/env python3
import os, json, urllib.request, urllib.parse
from http.cookies import SimpleCookie

BASE_URL = "https://api.vip.miui.com"
try:
    with open("/tmp/mi_cookie.txt") as fh:
        cookie_str = fh.read().strip()
except OSError:
    cookie_str = os.getenv("MI_COOKIE", "").strip()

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

# 社区会话票据来自当前账号，不使用源码内置票据。
session_ticket = os.getenv("MI_WX_VIP_PH", "").strip()
if not session_ticket:
    try:
        parsed_cookie = SimpleCookie()
        parsed_cookie.load(cookie_str)
        if "wx_vip_ph" in parsed_cookie:
            session_ticket = parsed_cookie["wx_vip_ph"].value
    except Exception:
        session_ticket = ""
if not session_ticket:
    raise SystemExit("请设置 MI_WX_VIP_PH，或在 MI_COOKIE 中提供 wx_vip_ph；未发送请求")

# 查签到页
req = urllib.request.Request(BASE_URL + ("/mtop/planet/wechat/checkin/mypagedata?" + urllib.parse.urlencode({"wx_vip_ph": session_ticket})), headers=headers)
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

