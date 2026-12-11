#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
小蚕霸王餐 Token 取码工具（单文件，零第三方依赖）
================================================
通过 YYB 取 wx.login code → 小蚕网关 MiniLogin → 输出长效 JWT。

用法:
  # 方式一：环境变量
  export YYB_BASE=http://192.168.31.102:6712
  export YYB_REF=6
  export YYB_TOKEN=你的协议令牌
  python xiaocan_token.py

  # 方式二：命令行参数
  python xiaocan_token.py --base http://192.168.31.102:6712 --ref 6 --token XXX

  # 方式三：指定保存文件
  python xiaocan_token.py --out xiaocan_token.json

  # 试运行（不发任何请求，打印将发送的头）
  python xiaocan_token.py --dry

输出: JSON 文件 / stdout，包含 access_token / refresh_token / user_id / 过期时间。
access_token 有效期约 37 天，refresh_token 约 180 天。

风控说明: 每次运行只发 2 个请求（yyb 本地 1 个 + 小蚕网关 1 个），无重试。
"""
import argparse
import base64
import hashlib
import io
import json
import os
import sys
import time
import urllib.request
import uuid

# Windows GBK 控制台兼容：强制 UTF-8 输出
if sys.stdout and hasattr(sys.stdout, "buffer"):
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")
    sys.stderr = io.TextIOWrapper(sys.stderr.buffer, encoding="utf-8", errors="replace")

# ---- 常量（Sunny 抓包 + 实测验证，勿随意改） ----
XC_APPID = "wx52ae177248081591"          # 小蚕小程序 AppID（yyb 取码用）
XC_BODY_APPID = 20                        # MiniLogin body 的 app_id
XC_SERVER = "WechatOpenapi"               # RPC serverName
XC_METHOD_FULL = "WechatOpenapiService.MiniLogin"  # 完整 methodName（含服务前缀！）
XC_METHOD_SHORT = "MiniLogin"
XC_REFERER = f"https://servicewechat.com/{XC_APPID}/828/page-frame.html"
XC_VERSION = "3.23.2.1"
XC_UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
         "(KHTML, like Gecko) Chrome/144.0.0.0 Safari/537.36 "
         "MicroMessenger/7.0.20.1781(0x6700143B) NetType/WIFI "
         "MiniProgramEnv/Windows WindowsWechat/WMPF "
         "WindowsWechat(0x63090a13) UnifiedPCWindowsWechat(0xf254210b) XWEB/26318")


def md5h(s: str) -> str:
    return hashlib.md5(s.encode("utf-8")).hexdigest()


def calc_ashe(ts_ms: int, server: str, method_full: str, nami: str) -> str:
    """X-Ashe 签名 = md5( md5(server.method小写) + 时间戳ms + nami )"""
    x = md5h(f"{server}.{method_full}".lower())
    return md5h(f"{x}{ts_ms}{nami}")


def build_mini_headers() -> dict:
    ts = int(time.time() * 1000)
    nami = uuid.uuid4().hex[:16]
    return {
        "Content-Type": "application/json",
        "Accept": "*/*",
        "Referer": XC_REFERER,
        "User-Agent": XC_UA,
        "X-App-Sr": "20",
        "X-Ashe": calc_ashe(ts, XC_SERVER, XC_METHOD_FULL, nami),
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


def http_post(url: str, body: bytes, headers: dict, timeout: int = 30) -> tuple:
    req = urllib.request.Request(url, data=body, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, r.read().decode("utf-8")
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode("utf-8", errors="replace")


def yyb_get_code(base: str, ref: str, token: str) -> str:
    url = base.rstrip("/") + "/wxapp/getCode"
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    status, text = http_post(url, json.dumps({"ref": ref, "app_id": XC_APPID}).encode(), headers, 60)
    try:
        d = json.loads(text)
    except Exception:
        raise RuntimeError(f"yyb 返回非 JSON (HTTP {status}): {text[:200]}")
    # code 可能在 data.result.code 或 data.code
    code = ((d.get("data") or {}).get("result") or {}).get("code") \
        or (d.get("data") or {}).get("code")
    if not code:
        raise RuntimeError(f"yyb getCode 失败 (HTTP {status}): {text[:300]}")
    return code


def mini_login(code: str) -> dict:
    body = json.dumps({"code": code, "app_id": XC_BODY_APPID}).encode()
    status, text = http_post("https://gw.xiaocantech.com/rpc", body, build_mini_headers())
    try:
        d = json.loads(text)
    except Exception:
        raise RuntimeError(f"MiniLogin 返回非 JSON (HTTP {status}): {text[:200]}")
    if status != 200 or (d.get("status") or {}).get("code") != 0:
        raise RuntimeError(f"MiniLogin 失败 (HTTP {status}): {text[:300]}")
    return d


def jwt_payload(token: str) -> dict:
    p = token.split(".")[1]
    p += "=" * ((4 - len(p) % 4) % 4)
    return json.loads(base64.urlsafe_b64decode(p))


def fmt_ts(ts) -> str:
    return time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(ts)) if ts else "-"


def main():
    ap = argparse.ArgumentParser(description="小蚕 Token 取码工具")
    ap.add_argument("--base", default=os.getenv("YYB_BASE", ""), help="YYB 服务地址")
    ap.add_argument("--ref", default=os.getenv("YYB_REF", ""), help="YYB 账号 ID")
    ap.add_argument("--token", default=os.getenv("YYB_TOKEN", ""), help="YYB 协议令牌（未开鉴权可空）")
    ap.add_argument("--out", default="", help="保存 JSON 到文件（默认仅打印）")
    ap.add_argument("--dry", action="store_true", help="试运行：只打印请求头，不发请求")
    args = ap.parse_args()

    if args.dry:
        print(json.dumps(build_mini_headers(), indent=2, ensure_ascii=False))
        print('\nbody: {"code":"<yyb code>","app_id":20}')
        return

    if not args.base or not args.ref:
        print("❌ 缺少 --base / --ref（或环境变量 YYB_BASE / YYB_REF）")
        sys.exit(1)

    print(f"[1/2] yyb getCode (ref={args.ref}, appid={XC_APPID}) ...")
    code = yyb_get_code(args.base, args.ref, args.token)
    print(f"      ✓ code={code[:8]}... ({len(code)} 字符)")

    print("[2/2] 小蚕 MiniLogin ...")
    resp = mini_login(code)
    ui = resp.get("user_info") or {}
    tok = ui.get("token") or {}
    at = tok.get("access_token") or ""
    rt = tok.get("refresh_token") or ""

    if not at:
        print(f"❌ 响应缺少 access_token: {json.dumps(resp, ensure_ascii=False)[:300]}")
        sys.exit(2)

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

    print(f"✅ 登录成功: {out['nickname']} (uid={out['user_id']})")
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
