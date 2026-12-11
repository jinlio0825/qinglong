# [2026-12-08 解包结论] 绝味登录链路已还原（global.js + common.js）：
#   1. POST https://gate.juewei.cn/jw-online-app/online/auth/no-login-getopenId {code,appId}
#   2. POST .../auth/mini-program-login-signup —— 服务端要求「协议列表+会员手机号」，
#      即必须手机号授权（getPhoneNumber），纯 wx.login code 无法完成注册/登录。
#   与薇诺娜同属手机号门槛型。如需恢复，需抓包长期 token（refresh-token 接口存在：
#   /jw-online-app/online/auth/refresh-token）。
#   活动域名 BASE_URL 是小满活动页（xiaoman-activity），非 gate.juewei.cn 主域。


#!/usr/bin/env python3
# -*- coding: utf-8 -*-

# ========== 企业微信推送配置（可选） ==========
QYWX_TOKEN = __import__("os").getenv("QYWX_TOKEN", "")  # 企业微信机器人 Webhook key（机器人地址 ?key= 后面的值，留空不推送）

# ==========================================================
# 功能说明：code 换 token（含缓存与自动刷新）
# 机制：本地 code 服务获取微信 code → 换取 token → 缓存到本地 JSON；
#       下次运行先读取缓存 token，并调用用户信息接口验证是否仍有效；
#       有效则直接复用（无需再获取 code）；失效或过期则重新获取 code 自动刷新。
# ==========================================================


"""
name: 绝味鸭脖
cron: 33 6 * * *
绝味鸭脖小程序30天连续签到挑战动态 code 版

功能：
  1. 本地 code 服务获取微信 code
  2. 使用 code 换取活动身份 li（tokenSign）
  3. /xm/token/getUserToken 使用 li 换 xmToken（tokenSign + xmSign 双签名）
  4. 每日签到 /sign/action（xmSign 签名）
  5. PushPlus 推送
  6. 品赞代理，业务请求优先代理，失败直连兜底

⚠️ 登录接口为推断：源脚本为抓包 URL 型（activityMultiport.html?li=...），仓库内未找到
   code 换 li 的登录接口，默认尝试 GET /wx/auth?code= 换取 li，未经真机验证，
   失败请抓包核对；也可将抓包 URL 中 li 参数的值填入环境变量 JWYB_LIS 直接使用。

环境变量：
  code 服务列表：127.0.0.1:8088（CODE_SERVER 可覆盖为单个地址）
  JWYB_LIS         可选，抓包 activityMultiport.html 链接里 li 参数的值，
                   多账号用 & 或换行分隔（与 code 服务账号顺序一致）
  PLUSPLUS_TOKEN    PushPlus token，可选
  QYWX_TOKEN        企业微信机器人 Webhook key，可选（机器人地址 ?key= 后面的值）
  PROXY_API         品赞代理提取 API，可选
  PROXY_TYPE        http / socks5，默认 http

依赖：
  pip install requests
  socks5 代理需：
  pip install requests[socks]
"""

import base64
import hashlib
import json
import os
import random
import re
import time
import traceback
import uuid
from datetime import datetime
from typing import Any, Dict, List, Tuple
from urllib.parse import quote

import requests



# ============================================================
# token 双层缓存：文件(主) + 青龙环境变量(镜像)
#   文件最快优先；镜像兜底（容器重建后文件丢失时）；
#   只有 YYB 取码+登录成功后才写；任何失败都不动缓存。
# 依赖面板变量 QL_OPENAPI_ID / QL_OPENAPI_SECRET（缺省则镜像停用）
# ============================================================
_QLAPI = (os.getenv("QL_API_BASE") or "http://127.0.0.1:5700").rstrip("/")
_QLID = (os.getenv("QL_OPENAPI_ID") or "").strip()
_QLSEC = (os.getenv("QL_OPENAPI_SECRET") or "").strip()
_CACHE_ENV = os.getenv("QL_TOKEN_CACHE_ENV") or "QL_CODE_TOKENS"


def _ql_bearer():
    if not _QLID or not _QLSEC:
        return None
    try:
        r = requests.get("%s/open/auth/token?client_id=%s&client_secret=%s"
                         % (_QLAPI, _QLID, _QLSEC), timeout=8)
        d = r.json()
        if d.get("code") == 200:
            return d["data"]["token"]
    except Exception:
        pass
    return None


def _env_cache_load():
    tk = _ql_bearer()
    if not tk:
        return None
    try:
        r = requests.get("%s/open/envs?searchValue=%s" % (_QLAPI, _CACHE_ENV),
                         headers={"Authorization": "Bearer " + tk}, timeout=8)
        for e in r.json().get("data") or []:
            if e.get("name") == _CACHE_ENV:
                raw = (e.get("value") or "").strip()
                if raw:
                    d = json.loads(raw)
                    if isinstance(d, dict):
                        return d
                break
    except Exception:
        pass
    return None


def _env_cache_save(cache: dict) -> bool:
    tk = _ql_bearer()
    if not tk:
        return False
    try:
        r = requests.get("%s/open/envs?searchValue=%s" % (_QLAPI, _CACHE_ENV),
                         headers={"Authorization": "Bearer " + tk}, timeout=8)
        eid = None
        for e in r.json().get("data") or []:
            if e.get("name") == _CACHE_ENV:
                eid = e.get("id"); break
        body = json.dumps(cache, ensure_ascii=False)
        if eid:
            req = requests.put(_QLAPI + "/open/envs", timeout=10,
                               json=[{"id": eid, "name": _CACHE_ENV, "value": body}],
                               headers={"Authorization": "Bearer " + tk})
        else:
            req = requests.post(_QLAPI + "/open/envs", timeout=10,
                                json=[{"name": _CACHE_ENV, "value": body}],
                                headers={"Authorization": "Bearer " + tk})
        return req.json().get("code") == 200
    except Exception:
        return False



APP_NAME = "绝味鸭脖小程序"
APPID = "wxf6ec04edb4802bec"

SERVERS = [
    (os.getenv("YYB_BASE") or "").strip().rstrip("/"),
]

# --- 适配补丁：原脚本硬编码作者内网地址 127.0.0.1:8088，改为读 YYB_BASE ---
# 保留 CODE_SERVER 作为显式覆盖（一般不用设）
if os.getenv("CODE_SERVER"):
    SERVERS = [os.getenv("CODE_SERVER")]

PLUSPLUS_TOKEN = os.getenv("PLUSPLUS_TOKEN", "")
PROXY_API = os.getenv("PROXY_API", "")
PROXY_TYPE = os.getenv("PROXY_TYPE", "http").lower()

PROXY_RETRY_TIMES = 3
PROXY_VALIDATE_URL = "http://httpbin.org/ip"
PROXY_FETCH_INTERVAL = 3
ENABLE_DIRECT_FALLBACK = True
REQUEST_TIMEOUT = 30

BASE_URL = "https://p3720226302625sh3s-saas.xiaoman-activity.meta-xuantan.com"
LOGIN_URL = f"{BASE_URL}/wx/auth"  # ⚠️ 推断的 code 换 li 接口
USER_TOKEN_URL = f"{BASE_URL}/xm/token/getUserToken"
SIGN_URL = f"{BASE_URL}/sign/action"
REFERER_URL = f"{BASE_URL}/activityMultiport.html"

# 源脚本内置的两组签名密钥（base64 原样保留）
BASE_KEY = base64.b64decode("dWgzJEhnJl5ISzg3NiVnYnhWRzdmJCVwPTBNfj5zMXg=").decode("utf-8")
TOKEN_KEY = base64.b64decode("SjdoOCZeQmdzNSNibio3aG4lIT1raDMwOCpidjIhc14=").decode("utf-8")
CACHE_DIR = os.environ.get("CODE_CACHE_DIR", os.path.join(os.path.expanduser("~"), "Documents", "写代码"))

os.makedirs(CACHE_DIR, exist_ok=True)

COOKIE_FILE = os.path.join(CACHE_DIR, "jwybcookie.json")
USER_AGENT = (
    "Mozilla/5.0 (iPhone; CPU iPhone OS 18_3_1 like Mac OS X) AppleWebKit/605.1.15 "
    "(KHTML, like Gecko) Mobile/15E148 MicroMessenger/8.0.56(0x1800383b) NetType/WIFI "
    "Language/zh_CN miniProgram/wxf6ec04edb4802bec"
)


def now_text() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def sleep(seconds: float) -> None:
    time.sleep(seconds)


def mask(value: Any) -> str:
    value = str(value or "")
    if len(value) <= 12:
        return value
    return f"{value[:6]}...{value[-6:]}"


def json_preview(data: Any, limit: int = 800) -> str:
    try:
        return json.dumps(data, ensure_ascii=False)[:limit]
    except Exception:
        return str(data)[:limit]


def to_float(value: Any) -> float:
    try:
        return float(value or 0)
    except (TypeError, ValueError):
        return 0.0


def safe_data(resp: Dict[str, Any]) -> Dict[str, Any]:
    """Safely extract 'data' from an API response, handling null/missing."""
    return resp.get("data") or {}


def md5_hex(text: Any) -> str:
    return hashlib.md5(str(text).encode("utf-8")).hexdigest()


def log_title() -> None:
    print()
    print("╔" + "═" * 50 + "╗")
    print("║ 🦆 绝味鸭脖连续签到动态 code 版               ║")
    print(f"║ 🕒 启动时间: {now_text():<32}║")
    print(f"║ 🔢 账号数量: {len(SERVERS):<34}║")
    print("╚" + "═" * 50 + "╝")


def log_account_header(index: int, total: int, server: str) -> None:
    print()
    print("┌" + "─" * 50 + "┐")
    print(f"│ 🧩 账号 {index} / {total:<37}│")
    print(f"│ 🌍 来源 {server:<40}│")
    print("└" + "─" * 50 + "┘")


def direct_session() -> requests.Session:
    session = requests.Session()
    session.trust_env = False
    return session


def parse_proxy_response(text: Any) -> Dict[str, Any] | None:
    if not isinstance(text, str):
        text = json.dumps(text, ensure_ascii=False)

    text = text.strip()
    if not text:
        return None

    try:
        data = json.loads(text)
        proxy_obj = None

        if isinstance(data.get("data"), list) and data["data"]:
            proxy_obj = data["data"][0]
        elif isinstance(data.get("data"), dict):
            proxy_obj = data["data"]
        elif data.get("ip") and data.get("port"):
            proxy_obj = data
        elif isinstance(data.get("result"), dict):
            proxy_obj = data["result"]

        if proxy_obj:
            host = proxy_obj.get("ip") or proxy_obj.get("host")
            port = proxy_obj.get("port")
            if host and port:
                return {
                    "host": str(host),
                    "port": int(port),
                    "username": proxy_obj.get("user") or proxy_obj.get("username") or "",
                    "password": proxy_obj.get("pass") or proxy_obj.get("password") or "",
                }
    except Exception:
        pass

    if ":" in text:
        parts = text.split(":")
        if len(parts) >= 2:
            return {
                "host": parts[0],
                "port": int(parts[1]),
                "username": parts[2] if len(parts) > 2 else "",
                "password": parts[3] if len(parts) > 3 else "",
            }

    return None


def build_proxy_dict(proxy_info: Dict[str, Any] | None) -> Dict[str, str] | None:
    if not proxy_info:
        return None

    host = proxy_info["host"]
    port = proxy_info["port"]
    username = proxy_info.get("username", "")
    password = proxy_info.get("password", "")

    auth = ""
    if username and password:
        auth = f"{quote(username)}:{quote(password)}@"

    scheme = "socks5" if PROXY_TYPE == "socks5" else "http"
    proxy_url = f"{scheme}://{auth}{host}:{port}"

    print(f"🛠️ [代理] 生成 {scheme.upper()} 代理 {host}:{port}")

    return {
        "http": proxy_url,
        "https": proxy_url,
    }


def validate_proxy(proxies: Dict[str, str] | None) -> Tuple[bool, str]:
    if not proxies:
        return False, ""

    try:
        response = requests.get(PROXY_VALIDATE_URL, proxies=proxies, timeout=15)
        if response.status_code == 200:
            try:
                ip = response.json().get("origin", "未知")
            except Exception:
                ip = "未知"
            print(f"✅ [代理] 验证通过，出口 IP: {ip}")
            return True, ip
    except Exception as exc:
        print(f"⚠️ [代理] 验证失败: {exc}")

    return False, ""


def get_valid_proxy(account_name: str) -> Tuple[Dict[str, str] | None, str]:
    if not PROXY_API:
        print(f"⚠️ [代理] {account_name} 未配置 PROXY_API，使用直连")
        return None, ""

    print(f"🌐 [代理] {account_name} 正在获取品赞代理...")

    for index in range(1, PROXY_RETRY_TIMES + 1):
        try:
            response = direct_session().get(PROXY_API, timeout=15)
            proxy_info = parse_proxy_response(response.text)

            if not proxy_info:
                print(f"⚠️ [代理] 第 {index} 次代理解析失败")
                continue

            print(f"✅ [代理] 提取到 {proxy_info['host']}:{proxy_info['port']}")
            proxies = build_proxy_dict(proxy_info)

            ok, ip = validate_proxy(proxies)
            if ok:
                return proxies, ip

            print(f"⚠️ [代理] 第 {index} 次代理不可用")
        except Exception as exc:
            print(f"⚠️ [代理] 第 {index} 次获取代理异常: {exc}")

        if index < PROXY_RETRY_TIMES:
            sleep(2)

    print("⚠️ [代理] 获取失败，使用直连")
    return None, ""


def request_with_proxy(
    method: str,
    url: str,
    *,
    proxies: Dict[str, str] | None = None,
    server: str = "",
    **kwargs,
) -> requests.Response:
    kwargs.setdefault("timeout", REQUEST_TIMEOUT)

    if proxies:
        try:
            return requests.request(method, url, proxies=proxies, **kwargs)
        except Exception as exc:
            print(f"⚠️ [代理] {server} 代理请求失败: {exc}")
            if not ENABLE_DIRECT_FALLBACK:
                raise
            print("🔁 [兜底] 切换直连重试")

    session = direct_session()
    return session.request(method, url, **kwargs)



def send_qywx(title, content):
    """企业微信机器人推送（Webhook）。未配置 QYWX_TOKEN 时自动跳过。"""
    if not QYWX_TOKEN:
        print("[企业微信] 未配置 QYWX_TOKEN，跳过推送")
        return False
    key = QYWX_TOKEN.split("key=")[-1].strip()
    import json as _qywx_json, urllib.request as _qywx_urllib
    try:
        text = "%s\n%s" % (title, content)
        if len(text.encode("utf-8")) > 2000:
            text = text.encode("utf-8")[:2000].decode("utf-8", "ignore")
        payload = _qywx_json.dumps({"msgtype": "text", "text": {"content": text}}).encode("utf-8")
        req = _qywx_urllib.Request("https://qyapi.weixin.qq.com/cgi-bin/webhook/send?key=" + key,
                                   data=payload, headers={"Content-Type": "application/json"})
        res = _qywx_json.loads(_qywx_urllib.urlopen(req, timeout=10).read().decode("utf-8"))
        ok = res.get("errcode") == 0
        print("[企业微信] 推送%s errcode=%s errmsg=%s" % ("成功 ✓" if ok else "失败 ✗", res.get("errcode"), res.get("errmsg", "")))
        return ok
    except Exception as _exc:
        print("[企业微信] 推送异常:", _exc)
        return False
def send_pushplus(title: str, content: str) -> None:
    send_qywx(title, content)  # 企业微信推送（QYWX_TOKEN 未配置时自动跳过）
    if not PLUSPLUS_TOKEN:
        print("⚠️ [PushPlus] 未配置 PLUSPLUS_TOKEN，跳过推送")
        return

    try:
        requests.post(
            "https://www.pushplus.plus/send",
            json={
                "token": PLUSPLUS_TOKEN,
                "title": title,
                "content": content,
                "template": "txt",
            },
            timeout=10,
        )
        print("✅ [PushPlus] 推送成功")
    except Exception as exc:
        print(f"❌ [PushPlus] 推送失败: {exc}")


def get_code(server: str) -> str | None:
    """从 YYB Go 取微信 code

    必需环境变量：
      YYB_BASE  YYB 服务地址，例如 http://192.168.31.102:6712
      YYB_REF   YYB 账号 ID
    可选：
      YYB_TOKEN  YYB 协议令牌（服务端开启鉴权时填写）
    """
    import urllib.request as _u

    base = (os.getenv("YYB_BASE") or "").strip().rstrip("/")
    ref = (os.getenv("YYB_REF") or "").strip()
    if not base or not ref:
        print("❌ [授权] 未配置 YYB_BASE 或 YYB_REF 环境变量")
        return None

    url = base + "/wxapp/getCode"
    print(f"🔐 [授权] 请求 YYB: {url} (ref={ref})")

    try:
        body = json.dumps({"ref": ref, "app_id": APPID}).encode("utf-8")
        req = _u.Request(url, data=body, method="POST",
                         headers={"Content-Type": "application/json"})
        token = (os.getenv("YYB_TOKEN") or "").strip()
        if token:
            req.add_header("Authorization", "Bearer " + token)

        with _u.urlopen(req, timeout=20) as resp:
            data = json.loads(resp.read().decode("utf-8", "replace"))

        if str(data.get("code")) not in ("0", "None"):
            print(f"❌ [授权] YYB 返回失败: {json_preview(data)}")
            return None
        code = ((data.get("data") or {}).get("result") or {}).get("code")
        if not code:
            code = (data.get("data") or {}).get("code")
        if not code:
            print(f"❌ [授权] YYB 未返回 code: {json_preview(data)}")
            return None

        print("✅ [授权] code 获取成功")
        return code
    except Exception as exc:
        print(f"❌ [授权] YYB 取码异常: {exc}")
        return None
# ============================================================
# YYB 取码重试（本脚本自带，不依赖共享模块）
# 青龙按文件路径执行脚本，import 同目录模块不可靠，故内联。
# ============================================================
YYB_RETRY_TIMES = int(os.getenv("YYB_RETRY_TIMES", "3") or 3)
YYB_RETRY_BASE = float(os.getenv("YYB_RETRY_BASE", "3") or 3)


def _yyb_pending_file() -> str:
    """记录"今天没取到码"的站位，下一轮优先重试。"""
    d = os.getenv("YYB_PENDING_DIR", "").strip()
    if not d:
        d = os.path.join(os.path.expanduser("~"), ".yyb_pending")
    try:
        os.makedirs(d, exist_ok=True)
    except Exception:
        return ""
    return os.path.join(d, "code_pending.txt")


def _yyb_mark_pending(name: str, reason: str) -> None:
    p = _yyb_pending_file()
    if not p:
        return
    try:
        with open(p, "a", encoding="utf-8") as f:
            f.write("%s\t%s\t%s\n" % (name, datetime.now().isoformat(), reason[:120]))
        print(f"📝 [重试] 已记入待重试队列: {p}")
    except Exception:
        pass


def _yyb_clear_pending(name: str) -> None:
    p = _yyb_pending_file()
    if not p or not os.path.exists(p):
        return
    try:
        keep = []
        with open(p, encoding="utf-8") as f:
            for line in f:
                if not line.startswith(name + "\t"):
                    keep.append(line)
        with open(p, "w", encoding="utf-8") as f:
            f.writelines(keep)
    except Exception:
        pass


def get_code_with_retry(server: str) -> str | None:
    """带指数退避的取码。

    取码失败（429 频控 / 502 / 超时）时不再直接放弃：
      - 按 YYB_RETRY_BASE 递增等待后重试 YYB_RETRY_TIMES 次
      - 仍失败则记入 pending，下次运行优先重试
    注意：不对 429 做激进重试（会加重频控），等待时间随次数放大。
    """
    wait = YYB_RETRY_BASE
    for attempt in range(1, YYB_RETRY_TIMES + 1):
        code = get_code(server)
        if code:
            _yyb_clear_pending(APP_NAME)
            return code
        if attempt >= YYB_RETRY_TIMES:
            break
        print(f"⏳ [重试] 取码失败，{wait:.0f}s 后第 {attempt}/{YYB_RETRY_TIMES - 1} 次重试")
        time.sleep(wait)
        wait *= 3

    print(f"❌ [重试] {YYB_RETRY_TIMES} 次仍未取到 code")
    _yyb_mark_pending(APP_NAME, "get_code exhausted")
    return None


def gen_uuid() -> str:
    return uuid.uuid4().hex.lower()


def obj_key_sort(params: Dict[str, Any]) -> Dict[str, Any]:
    ordered: Dict[str, Any] = {}
    for key in sorted(params.keys(), key=str):
        if key is None or key == "null":
            continue
        ordered[key] = params[key]
    return ordered


def js_value(value: Any) -> str:
    """模拟 JS 的值拼接规则：对象 JSON.stringify，null -> null，布尔小写。"""
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (dict, list)):
        return json.dumps(value, ensure_ascii=False, separators=(",", ":"))
    return str(value)


def gen_token_sign(li: str) -> Dict[str, Any]:
    nonce = gen_uuid()
    timestamp = int(time.time() * 1000)
    token_sign = f"{li}{nonce}{timestamp}{TOKEN_KEY}"
    return {
        "nonceStr": nonce,
        "timestamp": timestamp,
        "tokenSign": md5_hex(token_sign),
    }


def gen_xm_sign(params: Dict[str, Any], xm_token: str = "") -> Dict[str, Any]:
    merged = dict(params or {})
    merged["nonceStr"] = gen_uuid()
    merged["xmTimestamp"] = int(time.time() * 1000)
    merged["xmToken"] = xm_token

    ordered = obj_key_sort(merged)
    joined = "".join(js_value(value) for value in ordered.values())
    sign = md5_hex(joined + BASE_KEY)

    return {
        "xmSign": sign,
        "nonceStr": merged["nonceStr"],
        "xmTimestamp": merged["xmTimestamp"],
        "xmToken": xm_token,
    }


def common_headers(state: Dict[str, Any] | None = None) -> Dict[str, str]:
    state = state or {}
    headers = {
        "User-Agent": USER_AGENT,
        "Referer": REFERER_URL,
        "Content-Type": "application/json",
        "ri": "",
        "bdrk": "",
    }
    if state.get("xmToken"):
        headers["xmToken"] = state["xmToken"]
    return headers


def extract_token(data: Any) -> str | None:
    """从（推断的）登录响应中提取 li。"""
    if not isinstance(data, dict):
        return None

    candidates = [
        data.get("li"),
        data.get("tokenSign"),
        data.get("token"),
    ]

    inner = data.get("data")
    if isinstance(inner, dict):
        candidates.extend([
            inner.get("li"),
            inner.get("tokenSign"),
            inner.get("token"),
        ])

    for item in candidates:
        if item and item != "null":
            return str(item)

    return None


def login_by_code(server: str, code: str, proxies: Dict[str, str] | None) -> str | None:
    """⚠️ 推断接口：使用 code 换活动身份 li"""
    try:
        print("🔐 [登录] 使用 code 换 li（推断接口）")
        response = request_with_proxy(
            "GET",
            LOGIN_URL,
            headers=common_headers(),
            params={"code": code},
            proxies=proxies,
            server=server,
        )
        try:
            data = response.json()
        except Exception:
            data = {"raw": response.text[:800]}

        li = extract_token(data)
        if li:
            print(f"✅ [登录] li 获取成功: {mask(li)}")
            return li

        print(f"❌ [登录] 未识别 li 字段: {json_preview(data)}")
        return None
    except Exception as exc:
        print(f"❌ [登录] 请求异常: {exc}")
        return None


def api_get(
    server: str,
    url: str,
    state: Dict[str, Any],
    proxies: Dict[str, str] | None,
    params: Dict[str, Any] | None = None,
    sign_params: Dict[str, Any] | None = None,
) -> Dict[str, Any]:
    headers = common_headers(state)
    headers.update(gen_xm_sign(sign_params if sign_params is not None else (params or {}), state.get("xmToken", "")))
    response = request_with_proxy(
        "GET",
        url,
        headers=headers,
        params=params,
        proxies=proxies,
        server=server,
    )
    try:
        return response.json()
    except Exception:
        return {
            "code": -1,
            "desc": f"JSON解析失败: {response.text[:300]}",
        }


def api_post(
    server: str,
    url: str,
    state: Dict[str, Any],
    proxies: Dict[str, str] | None,
    payload: Dict[str, Any],
    sign_params: Dict[str, Any] | None = None,
    extra_headers: Dict[str, str] | None = None,
) -> Dict[str, Any]:
    headers = common_headers(state)
    if extra_headers:
        headers.update(extra_headers)
    headers.update(gen_xm_sign(sign_params if sign_params is not None else dict(payload), state.get("xmToken", "")))
    response = request_with_proxy(
        "POST",
        url,
        headers=headers,
        json=payload,
        proxies=proxies,
        server=server,
    )
    try:
        return response.json()
    except Exception:
        return {
            "code": -1,
            "desc": f"JSON解析失败: {response.text[:300]}",
        }


# ====================== Token缓存管理 ======================
def load_token_cache() -> Dict[str, Any]:
    """双层读取：文件缓存(主) + 环境变量镜像(兜底)。镜像有而文件缺的条目回补。"""
    file_cache: Dict[str, Any] = {}
    try:
        if os.path.exists(COOKIE_FILE):
            with open(COOKIE_FILE, "r", encoding="utf-8") as f:
                d = json.load(f)
                if isinstance(d, dict):
                    file_cache = d
    except Exception as exc:
        print(f"⚠️ [缓存] 文件读取失败: {exc}")
    mirror = _env_cache_load()
    merged = dict(file_cache)
    if mirror:
        back = {k: v for k, v in mirror.items() if k not in merged}
        if back:
            merged.update(back)
            print(f"✅ [缓存] 从环境变量镜像回补 {len(back)} 条")
            try:
                os.makedirs(os.path.dirname(COOKIE_FILE), exist_ok=True)
                with open(COOKIE_FILE, "w", encoding="utf-8") as f:
                    json.dump(merged, f, ensure_ascii=False, indent=2)
            except Exception:
                pass
    return merged



def save_token_cache(cache: Dict[str, Any]) -> None:
    """双层写入：文件先写，镜像后写；镜像失败不影响文件层。"""
    try:
        with open(COOKIE_FILE, "w", encoding="utf-8") as f:
            json.dump(cache, f, ensure_ascii=False, indent=2)
        print("✅ [缓存] Token保存成功（文件）")
    except Exception as exc:
        print(f"❌ [缓存] 文件保存失败: {exc}")
        return
    if _env_cache_save(cache):
        print("✅ [缓存] Token镜像到环境变量")
    else:
        print("⚠️ [缓存] 环境变量镜像跳过（未配置 QL_OPENAPI_* 或失败）")



def get_cached_token(server: str) -> str | None:
    cache = load_token_cache()
    data = cache.get(server)
    if data and data.get("token") and data.get("expireTime"):
        try:
            expire = datetime.fromisoformat(data["expireTime"]).timestamp() * 1000
            if time.time() * 1000 < expire - 3600 * 1000:
                print(f"✅ [缓存] 使用 {server} token")
                return data["token"]
        except Exception as exc:
            print(f"⚠️ [缓存] 过期时间解析异常: {exc}")
    return None


def set_cached_token(server: str, token: str, expire_time: str) -> None:
    cache = load_token_cache()
    cache[server] = {"token": token, "expireTime": expire_time, "updateTime": datetime.now().isoformat()}
    save_token_cache(cache)


def env_account_values(env_name: str) -> List[str]:
    """读取按 & 或换行分隔的多账号环境变量值列表。"""
    raw = os.getenv(env_name, "")
    if not raw:
        return []
    return [item.strip() for item in re.split(r"[&\n]", raw) if item.strip()]


def default_expire_time() -> str:
    return datetime.fromtimestamp(time.time() + 24 * 3600).isoformat()


def get_user_token(server: str, state: Dict[str, Any], proxies: Dict[str, str] | None) -> bool:
    """getUserToken：使用 li（tokenSign 签名）换 xmToken，成功后写入 state。"""
    li = state.get("li", "")
    if not li:
        print("❌ [token] 缺少 li，无法获取用户 token")
        return False

    query = gen_token_sign(li)
    resp = api_get(server, USER_TOKEN_URL, state, proxies, params=query, sign_params=query)
    if resp.get("code") != 0:
        print(f"❌ [token] 获取用户token失败: {resp.get('desc') or json_preview(resp, 300)}")
        return False

    xm_token = str(resp.get("data") or "")
    if not xm_token:
        print(f"❌ [token] 未返回 xmToken: {json_preview(resp, 300)}")
        return False

    state["xmToken"] = xm_token
    print(f"✅ [token] xmToken 获取成功: {mask(xm_token)}")
    return True


def login_with_cache(
    server: str,
    state: Dict[str, Any],
    proxies: Dict[str, str] | None,
    account_index: int = 1,
) -> Tuple[str | None, Dict[str, Any] | None]:
    """优先使用缓存 li（getUserToken 验证），失效自动 code 刷新"""
    cache_token = get_cached_token(server)
    if cache_token:
        state["li"] = cache_token
        print("🔍 [缓存] 验证 li")
        if get_user_token(server, state, proxies):
            print("✅ [缓存] li 有效")
            return cache_token, None
        print("⚠️ [缓存] li 已失效，重新获取")

    env_lis = env_account_values("JWYB_LIS")
    if 0 <= account_index - 1 < len(env_lis):
        env_li = env_lis[account_index - 1]
        print(f"🔑 [登录] 使用环境变量 JWYB_LIS 第 {account_index} 个 li")
        state["li"] = env_li
        if get_user_token(server, state, proxies):
            set_cached_token(server, env_li, default_expire_time())
            return env_li, None
        print("⚠️ [登录] 环境 li 校验失败")

    code = get_code_with_retry(server)
    if not code:
        return None, None

    li = login_by_code(server, code, proxies)
    if not li:
        return None, None

    state["li"] = li
    if not get_user_token(server, state, proxies):
        return None, None

    set_cached_token(server, li, default_expire_time())
    return li, None


def do_sign(server: str, state: Dict[str, Any], proxies: Dict[str, str] | None) -> Tuple[str, bool]:
    body = {"patchDate": datetime.now().strftime("%Y-%m-%d")}
    resp = api_post(
        server,
        SIGN_URL,
        state,
        proxies,
        payload=body,
        sign_params={**body, "xmToken": state.get("xmToken", "")},
        extra_headers={"functionid": "0"},
    )
    if resp.get("code") == 0:
        desc = str(resp.get("desc") or "成功")
        print(f"✅ [签到] {desc}")
        return f"签到成功: {desc}", True

    desc = str(resp.get("desc") or json_preview(resp, 300))
    print(f"❌ [签到] {desc}")
    return f"签到失败: {desc}", False


def run_account(index: int, total: int, server: str) -> Dict[str, Any]:
    result = {
        "server": server,
        "success": False,
        "proxyStatus": "未使用代理",
        "proxyIp": "-",
        "token": "-",
        "xmToken": "-",
        "signMsg": "-",
        "error": "",
    }

    log_account_header(index, total, server)

    proxies, proxy_ip = get_valid_proxy(server)
    result["proxyStatus"] = "使用专属代理" if proxies else "使用直连"
    result["proxyIp"] = proxy_ip or "-"

    sleep(PROXY_FETCH_INTERVAL)

    delay = random.randint(2, 6)
    print(f"⏳ [延迟] 启动延迟 {delay}s")
    sleep(delay)

    state: Dict[str, Any] = {"li": "", "xmToken": ""}

    li, raw_login = login_with_cache(server, state, proxies, index)
    if not li or not state.get("xmToken"):
        result["error"] = f"登录失败: {json_preview(raw_login) if raw_login else '获取 li/xmToken 失败'}"
        return result

    result["token"] = mask(li)
    result["xmToken"] = mask(state["xmToken"])

    try:
        # 源脚本在 getUserToken 与签到之间随机等待 30-60s
        wait_time = random.randint(30, 60)
        print(f"⏳ [延迟] 签到前等待 {wait_time}s")
        sleep(wait_time)

        sign_msg, sign_ok = do_sign(server, state, proxies)
        result["signMsg"] = sign_msg
        result["success"] = sign_ok
        return result

    except Exception as exc:
        result["error"] = traceback.format_exc().strip()
        print(f"❌ [账号] 执行失败: {exc}")
        return result


def build_notify(results: List[Dict[str, Any]]) -> str:
    success_count = sum(1 for item in results if item["success"])
    fail_count = len(results) - success_count

    content = f"""🦆 绝味鸭脖连续签到动态 code 任务结果

━━━━━━━━━━━━━━━━━━━━
🏁 总结：{success_count} 成功 / {fail_count} 失败
🕒 时间：{now_text()}
━━━━━━━━━━━━━━━━━━━━
"""

    for idx, res in enumerate(results, 1):
        icon = "✅" if res["success"] else "❌"

        content += f"""
🧩 账号 {idx}
🔑 身份：{res["token"]}
🎟️ 凭证：{res["xmToken"]}
📝 签到：{res["signMsg"]}
{icon} 结果：{"成功" if res["success"] else "失败"}
"""

        if not res["success"]:
            content += f"❌ 原因：{res['error']}\n"

        content += "━━━━━━━━━━━━━━━━━━━━\n"

    return content


def main() -> None:
    log_title()

    results: List[Dict[str, Any]] = []

    for index, server in enumerate(SERVERS, 1):
        try:
            result = run_account(index, len(SERVERS), server)
            results.append(result)
        except Exception as exc:
            print(f"❌ [主程序] {server} 执行异常: {exc}")
            results.append({
                "server": server,
                "success": False,
                "proxyStatus": "-",
                "proxyIp": "-",
                "token": "-",
                "xmToken": "-",
                "signMsg": "-",
                "error": traceback.format_exc().strip(),
            })

        if index < len(SERVERS):
            print("⏳ [间隔] 等待 2s 后处理下一个账号")
            sleep(2)

    success_count = sum(1 for item in results if item["success"])
    fail_count = len(results) - success_count

    print()
    print("╔" + "═" * 50 + "╗")
    print("║ 🏁 绝味鸭脖任务执行完成                      ║")
    print(f"║ ✅ 成功: {success_count:<39}║")
    print(f"║ ❌ 失败: {fail_count:<39}║")
    print(f"║ 🕒 结束时间: {now_text():<32}║")
    print("╚" + "═" * 50 + "╝")

    send_pushplus("🦆 绝味鸭脖任务完成", build_notify(results))


if __name__ == "__main__":
    main()
