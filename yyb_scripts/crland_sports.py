# [2026-12-08 解包结论] 华润文体荟：
#   vendor.js 只有 /api/client/user/course/idCardAuth/check 一个业务端点线索。
#   旧脚本报「403 需 Wechat token」—— 登录 token 签发接口待定位，材料已解包可续查。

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
name: 华润通文体未来荟
cron: 46 7 * * *
华润通文体未来荟小程序签到动态 code 版

功能：
  1. 本地 code 服务获取微信 code
  2. 使用 code 换 JWT token（登录接口为推断，多个候选端点逐个尝试）
  3. 查询签到记录，今日未签则自动签到
  4. 从 JWT 载荷解析 openid，查询会员积分
  5. PushPlus / 企业微信推送
  6. 品赞代理，业务请求优先代理，失败直连兜底

环境变量：
  PLUSPLUS_TOKEN    PushPlus token，可选
  QYWX_TOKEN        企业微信机器人 Webhook key，可选（机器人地址 ?key= 后面的值）
  PROXY_API         品赞代理提取 API，可选
  PROXY_TYPE        http / socks5，默认 http

依赖：
  pip install requests
  socks5 代理需：
  pip install requests[socks]

⚠️ 源脚本为抓包 JWT 型（Authorization: Wechat <token>，无登录调用），登录接口为推断
   （POST /marketing/client/wx/login 等候选端点，body 带 code + projectUuid），
   未经真机验证，失败请抓包核对真实登录接口。
"""

import base64
import json
import os
import random
import ssl
import time
import traceback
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

from requests.adapters import HTTPAdapter


class _LegacyTlsAdapter(HTTPAdapter):
    """仅为目标服务启用旧式 TLS 服务端连接兼容（源脚本原样移植）。"""

    def init_poolmanager(self, *args, **kwargs):
        """创建保留证书校验、允许旧式重协商的连接池。

        ssl.OP_LEGACY_SERVER_CONNECT 在 Python 3.10+ 被移除（青龙容器是 3.11），
        直接引用会 AttributeError 让整个模块起不来。该选项的数值是 OpenSSL 的
        0x4，用 getattr 做兼容：新版本没有属性时退回数值。
        """
        ssl_context = ssl.create_default_context()
        legacy = getattr(ssl, "OP_LEGACY_SERVER_CONNECT", 0x4)
        ssl_context.options |= legacy
        kwargs["ssl_context"] = ssl_context
        return super().init_poolmanager(*args, **kwargs)


APP_NAME = "文体未来荟小程序"
APPID = "wx020209beec4251e0"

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
REQUEST_TIMEOUT = (3, 10)  # 源脚本连接/读取超时

BASE_URL = "https://wlhmobile.crland.com.cn"
PROJECT_UUID = "3a59e62a07f811f1bec0aeefcf2e061a"
AUTH_SCHEME = "Wechat "

SIGN_RECORD_URL = f"{BASE_URL}/marketing/client/task/sign-in/record"
SIGN_IN_URL = f"{BASE_URL}/marketing/client/task/daily/sign-in"
MEMBER_DETAIL_URL = f"{BASE_URL}/member/client/detail"
# 登录接口为推断：按源服务常见路径构造候选端点，逐个尝试，谁返回 token 用谁
LOGIN_URLS = [
    f"{BASE_URL}/marketing/client/wx/login",
    f"{BASE_URL}/member/client/wx/login",
    f"{BASE_URL}/marketing/client/auth/login",
]
CACHE_DIR = os.environ.get("CODE_CACHE_DIR", os.path.join(os.path.expanduser("~"), "Documents", "写代码"))

os.makedirs(CACHE_DIR, exist_ok=True)

COOKIE_FILE = os.path.join(CACHE_DIR, "wtwlhcookie.json")
USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/132.0.0.0 "
    "Safari/537.36 MicroMessenger/7.0.20.1781(0x6700143B) "
    "NetType/WIFI MiniProgramEnv/Mac MacWechat/WMPF "
    "MacWechat/3.8.7(0x13080712) UnifiedPCMacWechat(0xf264171e) "
    "XWEB/18788"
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


def log_title() -> None:
    print()
    print("╔" + "═" * 50 + "╗")
    print("║ 🏟️ 文体未来荟签到动态 code 版                 ║")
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
    # 目标服务器需旧式 TLS 重协商兼容（源脚本 _LegacyTlsAdapter），品赞代理逻辑不变
    session.mount(f"https://{BASE_URL.split('//')[-1]}", _LegacyTlsAdapter())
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
      YYB_BASE  YYB 服务地址，例如 http://HOST:PORT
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


def normalize_token(token: str) -> str:
    """将裸 JWT 或完整 Wechat Authorization 值统一为裸 JWT。"""
    normalized = (token or "").strip()
    if normalized.lower().startswith(AUTH_SCHEME.lower()):
        return normalized[len(AUTH_SCHEME):].strip()
    return normalized


def common_headers(token: str | None = None) -> Dict[str, str]:
    headers = {
        "User-Agent": USER_AGENT,
        "Accept": "*/*",
        "Content-Type": "application/json",
        "appId": APPID,
        "projectUuid": PROJECT_UUID,
        "xweb_xhr": "1",
        "Sec-Fetch-Site": "cross-site",
        "Sec-Fetch-Mode": "cors",
        "Sec-Fetch-Dest": "empty",
        "Referer": f"https://servicewechat.com/{APPID}/64/page-frame.html",
        "Accept-Language": "zh-CN,zh;q=0.9",
    }
    if token:
        headers["Authorization"] = f"{AUTH_SCHEME}{normalize_token(token)}"
    return headers


def extract_token(data: Any) -> str | None:
    if not isinstance(data, dict):
        return None

    candidates = [
        data.get("token"),
        data.get("accessToken"),
        data.get("access_token"),
        data.get("jwt"),
    ]

    inner = data.get("data")
    if isinstance(inner, dict):
        candidates.extend([
            inner.get("token"),
            inner.get("accessToken"),
            inner.get("access_token"),
            inner.get("jwt"),
        ])

        user = inner.get("user")
        if isinstance(user, dict):
            candidates.extend([
                user.get("token"),
                user.get("accessToken"),
                user.get("access_token"),
                user.get("jwt"),
            ])

    for item in candidates:
        if item and item != "null":
            return str(item)

    return None


def extract_openid(token: str) -> str:
    """从 JWT 载荷读取 openid，不记录 Token 原文。"""
    token_parts = normalize_token(token).split(".")
    if len(token_parts) != 3:
        return ""

    encoded_payload = token_parts[1]
    encoded_payload += "=" * (-len(encoded_payload) % 4)
    try:
        payload_bytes = base64.urlsafe_b64decode(encoded_payload)
        payload = json.loads(payload_bytes.decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        return ""

    openid = payload.get("openid") if isinstance(payload, dict) else None
    if isinstance(openid, str) and openid.strip():
        return openid.strip()
    return ""


def login_by_code(server: str, code: str, proxies: Dict[str, str] | None) -> Tuple[str | None, Dict[str, Any] | None]:
    """visitor/check (2026-12-09 Sunny 抓包确认):
    POST https://wlhmobile.crland.com.cn/member/client/wechat/visitor/check
    body: {"code": <wx.login code>, "projectUuid": "5be2093b63b011f180e87a84af5db6ae"}
    -> {"code": 200, "result": {"token": "..."}}
    """
    try:
        print("登录: visitor/check")
        response = request_with_proxy(
            "POST",
            "https://wlhmobile.crland.com.cn/member/client/wechat/visitor/check",
            headers={
                "Content-Type": "application/json",
                "User-Agent": USER_AGENT,
                "Referer": f"https://servicewechat.com/{APPID}/493/page-frame.html",
            },
            json={"code": code, "projectUuid": "5be2093b63b011f180e87a84af5db6ae"},
            proxies=proxies,
            server=server,
        )
        data = response.json()
        result = data.get("result") or {}
        token = result.get("token")
        if token:
            print(f"[OK] token: {mask(token)}")
            return token, data
        print(f"[FAIL] no token: {json_preview(data)}")
        return None, data
    except Exception as exc:
        print(f"[ERR] request: {exc}")
        return None, None


def response_message(data: Dict[str, Any]) -> str:
    """从远端响应中提取适合展示的消息（源脚本 _response_message 移植）。"""
    result = data.get("result")
    if isinstance(result, str) and result:
        return result

    for key in ("text", "message", "msg"):
        value = data.get(key)
        if isinstance(value, str) and value:
            return value
    return "请求成功" if data.get("success") else "接口返回失败"


def api_get(server: str, url: str, token: str, proxies: Dict[str, str] | None) -> Dict[str, Any]:
    response = request_with_proxy(
        "GET",
        url,
        headers=common_headers(token),
        proxies=proxies,
        server=server,
    )
    try:
        return response.json()
    except Exception:
        return {
            "code": -1,
            "msg": f"JSON解析失败: {response.text[:300]}",
        }


def api_post(server: str, url: str, token: str | None, proxies: Dict[str, str] | None, payload: Dict[str, Any]) -> Dict[str, Any]:
    response = request_with_proxy(
        "POST",
        url,
        headers=common_headers(token),
        json=payload,
        proxies=proxies,
        server=server,
    )
    try:
        return response.json()
    except Exception:
        return {
            "code": -1,
            "msg": f"JSON解析失败: {response.text[:300]}",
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


def login_with_cache(server: str, proxies: Dict[str, str] | None) -> Tuple[str | None, Dict[str, Any] | None]:
    """优先使用缓存 token（签到记录接口验证），失效自动 code 刷新"""
    cache_token = get_cached_token(server)
    if cache_token:
        print("🔍 [缓存] 验证 token")
        try:
            record_resp = api_post(server, SIGN_RECORD_URL, cache_token, proxies, {"projectUuid": PROJECT_UUID})
            if record_resp.get("code") == 200:
                print("✅ [缓存] token 有效")
                return cache_token, None
        except Exception as exc:
            print(f"⚠️ [缓存] 验证异常: {exc}")
        print("⚠️ [缓存] token 已失效，重新登录")

    code = get_code_with_retry(server)
    if not code:
        return None, None

    token, raw_login = login_by_code(server, code, proxies)
    if not token:
        return None, raw_login

    expire_time = None
    if raw_login and isinstance(raw_login, dict):
        inner = raw_login.get("data")
        if isinstance(inner, dict):
            expire_time = inner.get("expireTime") or inner.get("expire_time")
            expires_in = inner.get("expiresIn")
            if not expire_time and isinstance(expires_in, (int, float)) and expires_in > 0:
                expire_time = datetime.fromtimestamp(time.time() + expires_in).isoformat()
    if not expire_time:
        expire_time = datetime.fromtimestamp(time.time() + 24 * 3600).isoformat()
    elif not isinstance(expire_time, str):
        expire_time = datetime.fromtimestamp(expire_time / 1000).isoformat()
    set_cached_token(server, token, expire_time)
    return token, raw_login


def run_account(index: int, total: int, server: str) -> Dict[str, Any]:
    result = {
        "server": server,
        "success": False,
        "proxyStatus": "未使用代理",
        "proxyIp": "-",
        "token": "-",
        "signMsg": "-",
        "points": "-",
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

    token, raw_login = login_with_cache(server, proxies)
    if not token:
        result["error"] = f"登录失败: {json_preview(raw_login)}"
        return result

    result["token"] = mask(token)

    try:
        # 1. 查询签到记录，今日未签则自动签到
        print("📋 [签到] 查询签到记录...")
        record_resp = api_post(server, SIGN_RECORD_URL, token, proxies, {"projectUuid": PROJECT_UUID})
        if record_resp.get("code") != 200:
            result["signMsg"] = f"查询签到记录失败: {response_message(record_resp)}"
            print(f"❌ [签到] {result['signMsg']}")
        else:
            record_result = record_resp.get("result")
            signed_today = isinstance(record_result, dict) and record_result.get("isSignedToday") is True
            if signed_today:
                result["signMsg"] = "今日已签到"
                print(f"✅ [签到] {result['signMsg']}")
            else:
                sleep(random.uniform(1.0, 2.0))
                print("✍️ [签到] 今日未签到，执行签到...")
                sign_resp = api_post(server, SIGN_IN_URL, token, proxies, {"projectUuid": PROJECT_UUID})
                if sign_resp.get("code") == 200:
                    extra = response_message(sign_resp)
                    result["signMsg"] = "签到成功" if extra in ("", "请求成功") else f"签到成功: {extra}"
                    print(f"✅ [签到] {result['signMsg']}")
                else:
                    result["signMsg"] = f"签到失败: {response_message(sign_resp)}"
                    print(f"❌ [签到] {result['signMsg']}")

        # 2. 查询会员积分（从 JWT 载荷解析 openid）
        sleep(random.uniform(1.0, 2.0))
        print("💰 [积分] 查询会员积分...")
        openid = extract_openid(token)
        if not openid:
            result["points"] = "Token 缺少 openid，无法查询积分"
            print(f"⚠️ [积分] {result['points']}")
        else:
            member_resp = api_post(server, MEMBER_DETAIL_URL, token, proxies, {
                "projectUuid": PROJECT_UUID,
                "openId": openid,
            })
            if member_resp.get("code") == 200:
                member_result = member_resp.get("result")
                points = member_result.get("points") if isinstance(member_result, dict) else None
                if points is not None:
                    result["points"] = str(points)
                    print(f"✅ [积分] 当前积分: {points}")
                else:
                    result["points"] = "会员详情缺少积分字段"
                    print(f"⚠️ [积分] {result['points']}")
            else:
                result["points"] = f"查询失败: {response_message(member_resp)}"
                print(f"⚠️ [积分] {result['points']}")

        result["success"] = True
        return result

    except Exception as exc:
        result["error"] = traceback.format_exc().strip()
        print(f"❌ [账号] 执行失败: {exc}")
        return result


def build_notify(results: List[Dict[str, Any]]) -> str:
    success_count = sum(1 for item in results if item["success"])
    fail_count = len(results) - success_count

    content = f"""🏟️ 文体未来荟任务结果

━━━━━━━━━━━━━━━━━━━━
🏁 总结：{success_count} 成功 / {fail_count} 失败
🕒 时间：{now_text()}
━━━━━━━━━━━━━━━━━━━━
"""

    for idx, res in enumerate(results, 1):
        icon = "✅" if res["success"] else "❌"

        content += f"""
🧩 账号 {idx}
📝 签到：{res["signMsg"]}
💰 积分：{res["points"]}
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
                "signMsg": "-",
                "points": "-",
                "error": traceback.format_exc().strip(),
            })

        if index < len(SERVERS):
            print("⏳ [间隔] 等待 2s 后处理下一个账号")
            sleep(2)

    success_count = sum(1 for item in results if item["success"])
    fail_count = len(results) - success_count

    print()
    print("╔" + "═" * 50 + "╗")
    print("║ 🏁 文体未来荟任务执行完成                    ║")
    print(f"║ ✅ 成功: {success_count:<39}║")
    print(f"║ ❌ 失败: {fail_count:<39}║")
    print(f"║ 🕒 结束时间: {now_text():<32}║")
    print("╚" + "═" * 50 + "╝")

    send_pushplus("🏟️ 文体未来荟任务完成", build_notify(results))


if __name__ == "__main__":
    main()
