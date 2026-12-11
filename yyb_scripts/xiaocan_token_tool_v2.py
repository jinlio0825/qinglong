#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
小蚕 Token 一体机 v2（自建 mmtls 栈，不依赖 yyb-go）
====================================================
扫码 → OAuth cookie → login_buffer → mmtls ManualAuth → 0-RTT shortlink
→ wx.login code → 小蚕 MiniLogin → 长效 JWT

依赖: cryptography
"""
import io, sys
if sys.stdout and hasattr(sys.stdout, "buffer"):
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")
    sys.stderr = io.TextIOWrapper(sys.stderr.buffer, encoding="utf-8", errors="replace")

import argparse
import base64
import hashlib
import json
import os
import time
import urllib.request
import urllib.error
import uuid

from xiaocan_yyb_core import (
    qr_create_session,
    qr_fetch_image,
    qr_poll,
    qr_get_login_buffer,
    manual_auth_v2,
    js_login_get_code_v2,
    connect_mmtls,
    Credentials,
)

# ---- 小蚕 MiniLogin 常量（Sunny 抓包 + 真机验证） ----
XC_APPID_DEFAULT = "wx52ae177248081591"
XC_BODY_APPID = 20
XC_SERVER = "WechatOpenapi"
XC_METHOD_FULL = "WechatOpenapiService.MiniLogin"
XC_VERSION = "3.23.2.1"
XC_UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
         "(KHTML, like Gecko) Chrome/144.0.0.0 Safari/537.36 "
         "MicroMessenger/7.0.20.1781(0x6700143B) NetType/WIFI "
         "MiniProgramEnv/Windows WindowsWechat/WMPF "
         "WindowsWechat(0x63090a13) UnifiedPCWindowsWechat(0xf254210b) XWEB/26318")


def md5h(s):
    return hashlib.md5(s.encode("utf-8")).hexdigest()


def mini_login(code: str, app_id: str) -> dict:
    ts = int(time.time() * 1000)
    nami = uuid.uuid4().hex[:16]
    x = md5h(f"{XC_SERVER}.{XC_METHOD_FULL}".lower())
    ashe = md5h(f"{x}{ts}{nami}")
    headers = {
        "Content-Type": "application/json",
        "Accept": "*/*",
        "Referer": f"https://servicewechat.com/{app_id}/828/page-frame.html",
        "User-Agent": XC_UA,
        "X-App-Sr": "20",
        "X-Ashe": ashe,
        "X-Garen": str(ts),
        "X-Nami": nami,
        "X-Platform": "mini",
        "X-Session-Id": str(uuid.uuid4()),
        "X-Version": XC_VERSION,
        "x-Annie": "XC",
        "x-City": "0",
        "x-Teemo": "0",
        "x-Vayne": "0",
        "xweb_xhr": "1",
        "methodName": XC_METHOD_FULL,
        "serverName": XC_SERVER,
        "version": XC_VERSION,
        "appid": "20",
    }
    body = json.dumps({"code": code, "app_id": 20}).encode()
    req = urllib.request.Request("https://gw.xiaocantech.com/rpc",
                                 data=body, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            status, text = r.status, r.read().decode()
    except urllib.error.HTTPError as e:
        status, text = e.code, e.read().decode(errors="replace")
    try:
        d = json.loads(text)
    except Exception:
        raise RuntimeError(f"MiniLogin non-JSON HTTP {status}: {text[:300]}")
    if status != 200 or (d.get("status") or {}).get("code") != 0:
        raise RuntimeError(f"MiniLogin failed HTTP {status}: {text[:400]}")
    return d


def jwt_payload(token: str) -> dict:
    p = token.split(".")[1]
    p += "=" * ((4 - len(p) % 4) % 4)
    return json.loads(base64.urlsafe_b64decode(p))


def fmt_ts(ts) -> str:
    return time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(ts)) if ts else "-"


def main():
    ap = argparse.ArgumentParser(description="小蚕 Token 一体机 v2（自建协议栈）")
    ap.add_argument("--app", default=XC_APPID_DEFAULT, help="目标小程序 AppID")
    ap.add_argument("--save-qr", default="", help="二维码保存路径")
    ap.add_argument("--out", default="", help="token JSON 保存路径")
    ap.add_argument("--timeout", type=int, default=240, help="扫码超时秒")
    args = ap.parse_args()

    print("=" * 56)
    print(" 小蚕 Token 一体机 v2 · 微信扫码即得（自建协议栈）")
    print("=" * 56)

    print("[1/6] 创建扫码会话 ...")
    sess = qr_create_session()
    print(f"      ✓ uuid={sess.wxuuid[:16]}...")

    print("[2/6] 拉取二维码 ...")
    img = qr_fetch_image(sess)
    qr_path = args.save_qr or os.path.join(os.environ.get("TEMP", "."),
                                           f"xc_qr_{sess.id[:8]}.png")
    with open(qr_path, "wb") as f:
        f.write(img)
    print(f"      ✓ 已保存: {qr_path}  （请打开图片，手机微信扫码）")

    print("[3/6] 等待扫码确认 ...")
    start = time.time()
    scanned = False
    while time.time() - start < args.timeout:
        res = qr_poll(sess)
        st = res.get("status")
        if st == "scanned" and not scanned:
            scanned = True
            print("      ✓ 已扫码，请在手机上确认")
            continue
        if st == "authorized":
            print(f"      ✓ 已授权")
            break
        if st in ("cancelled", "expired"):
            print(f"❌ 会话 {st}")
            sys.exit(2)
        time.sleep(1.2)
    else:
        print("❌ 超时")
        sys.exit(3)

    print("[4/6] login_buffer ...")
    try:
        lb, creds = qr_get_login_buffer(sess)
        print(f"      ✓ {len(lb)} chars, openid={creds.openid[:12]}...")
    except Exception as e:
        print(f"❌ {e}")
        sys.exit(4)

    print("[5/6] mmtls ManualAuth + 0-RTT 取 code ...")
    try:
        session, psk, ticket = manual_auth_v2(lb)
        print(f"      ✓ AppSession uin={session.uin} (PSK 同源)")
    except Exception as e:
        print(f"❌ ManualAuth: {e}")
        sys.exit(5)
    try:
        code = js_login_get_code_v2(session, psk, ticket, args.app)
        print(f"      ✓ code={code[:8]}... ({len(code)} 字符)")
    except Exception as e:
        print(f"❌ js-login: {e}")
        sys.exit(6)

    print("[6/6] MiniLogin ...")
    try:
        resp = mini_login(code, args.app)
    except Exception as e:
        print(f"❌ {e}")
        sys.exit(7)

    ui = resp.get("user_info") or {}
    tok = ui.get("token") or {}
    at = tok.get("access_token") or ""
    rt = tok.get("refresh_token") or ""
    if not at:
        print("❌ 缺少 access_token")
        sys.exit(8)

    atp = jwt_payload(at)
    out = {
        "user_id": ui.get("user_id"),
        "nickname": ui.get("nick_name"),
        "open_id": ui.get("open_id"),
        "union_id": ui.get("union_id"),
        "access_token": at,
        "refresh_token": rt,
        "access_token_exp": fmt_ts(atp.get("exp")),
        "refresh_token_exp": fmt_ts(jwt_payload(rt).get("exp")) if rt else "-",
        "created_at": fmt_ts(int(time.time())),
    }
    print()
    print("✅ 全链路成功（自建协议栈，未用 yyb）！")
    print(f"   小蚕账号: {out['nickname']} (uid={out['user_id']})")
    print(f"   access_token  有效期至 {out['access_token_exp']}")
    print(f"   refresh_token 有效期至 {out['refresh_token_exp']}")
    print()
    print("=== access_token ===")
    print(at)
    if args.out:
        with open(args.out, "w", encoding="utf-8") as f:
            json.dump(out, f, ensure_ascii=False, indent=2)
        print(f"\n已保存: {args.out}")


if __name__ == "__main__":
    main()
