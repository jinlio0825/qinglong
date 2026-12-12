# [2026-12-08 解包结论] 美孚臻享俱乐部基于 kaytune 平台（www.rewards.mobil.com.cn/web/index.php?_mall_id=1）：
#   传统 PHP 式接口（siteinfo.js），旧脚本「invalid token」对应会话失效。
#   登录端点在 /web/index.php 路由体系内，待定位具体 route。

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
name: 美孚臻享俱乐部
cron: 9 8 * * *
美孚臻享俱乐部 code 版

功能：
  1. 四端口本地服务获取微信 code
  2. api/passport/login 使用 code 换 X-Access-Token（含会话 cookie 保持）
  3. 会员信息只读预检（ulp 会员态/需完善信息判定）
  4. 每日签到（api/kc/user/sign-in）
  5. PushPlus 推送
  6. 品赞代理，业务请求优先代理，失败直连兜底

说明：
  - code==0 成功；-1 或 msg 含登录失效 = mall token 失效（自动重登重试一次）
  - -9 且 msg 含 "ulp:请先登录" = 尚未在美孚会员体系注册（需先在小程序内完善会员信息，不代注册）
  - -11 或 msg 含 风险识别/验证码 = 风控图形验证码（不绕过，如实报告）

环境变量：
  PLUSPLUS_TOKEN    PushPlus token，可选
  QYWX_TOKEN        企业微信机器人 Webhook key，可选（机器人地址 ?key= 后面的值）
  PROXY_API         品赞代理提取 API，可选
  PROXY_TYPE        http / socks5，默认 http

依赖：
  pip install requests
  socks5 代理需：
  pip install requests[socks]
"""

import json
import os
import random
import re
import time
import traceback
from datetime import datetime
from typing import Any, Dict, List, Tuple
from urllib.parse import quote, urlencode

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



APP_NAME = "美孚臻享俱乐部"
APPID = "wx46f9572cac706c22"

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

BASE_URL = "https://www.rewards.mobil.com.cn"
MALL_ID = "1"
APP_VERSION = "4.8.9"
PAGE_VERSION = "120"

LOGIN_ROUTE = "api/passport/login"
USER_INFO_ROUTE = "api/kc/user/user-info"
USER_TASK_ROUTE = "api/kc/user/user-task"
SIGN_INFO_ROUTE = "api/kc/user/user-sign-info"
SIGN_IN_ROUTE = "api/kc/user/sign-in"
CACHE_DIR = os.environ.get("CODE_CACHE_DIR", os.path.join(os.path.expanduser("~"), "Documents", "写代码"))

os.makedirs(CACHE_DIR, exist_ok=True)

COOKIE_FILE = os.path.join(CACHE_DIR, "mobilcookie.json")
UNREG_MSG = (
    "该微信号已完成商城登录，但尚未在美孚臻享俱乐部注册会员（ulp_user_id=0 / need_improve_user_info=1，"
    "服务端返回 -9 ulp:请先登录）。签到需先在小程序内完善会员信息/绑定手机号注册后再跑。"
)

USER_AGENT = (
    "Mozilla/5.0 (Linux; Android 10; MI 8 Build/QKQ1.190828.002; wv) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Version/4.0 Chrome/126.0.6478.122 "
    "Mobile Safari/537.36 XWEB/1260059 MMWEBSDK/20240501 MMWEBID/3628 "
    "MicroMessenger/8.0.50.2701(0x28003252) WeChat/arm64 Weixin NetType/WIFI "
    "Language/zh_CN ABI/arm64 MiniProgramEnv/android"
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
    print("║ ⛽ 美孚臻享俱乐部 code 版                     ║")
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


def mobil_url(route: str) -> str:
    return f"{BASE_URL}/web/index.php?_mall_id={MALL_ID}&r={route}"


def common_headers(token: str | None = None) -> Dict[str, str]:
    headers = {
        "Accept": "application/json, text/plain, */*",
        "charset": "utf-8",
        "User-Agent": USER_AGENT,
        "X-Form-Id-List": "[]",
        "X-App-Platform": "wxapp",
        "X-Requested-With": "XMLHttpRequest",
        "X-channel": "WXapp",
        "X-App-Version": APP_VERSION,
        "Referer": f"https://servicewechat.com/{APPID}/{PAGE_VERSION}/page-frame.html",
    }
    if token:
        headers["X-Access-Token"] = token
    return headers


def update_cookies(cookie_jar: Dict[str, str] | None, response: requests.Response) -> None:
    """任务期间保持会话 cookie（照源脚本 cookieJar 逻辑）"""
    if cookie_jar is None:
        return
    try:
        for key, value in response.cookies.get_dict().items():
            cookie_jar[key] = value
    except Exception:
        pass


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


def msg_of(resp: Any) -> str:
    if not isinstance(resp, dict):
        return ""
    return str(resp.get("msg") or resp.get("message") or resp.get("error") or resp.get("errmsg") or "")


def is_ulp_unregistered(resp: Any) -> bool:
    """-9 ulp:请先登录 = 会员积分平台(ulp/mefoto)未登录/未注册，不是 mall token 失效"""
    msg = msg_of(resp)
    code = resp.get("code") if isinstance(resp, dict) else None
    if to_float(code) == -9 and re.search(r"ulp", msg, re.I):
        return True
    return bool(re.search(r"ulp[:：]\s*请先登录", msg, re.I))


def is_login_expired(resp: Any) -> bool:
    """mall 层 token 失效（排除 ulp 会员态误伤）"""
    if not isinstance(resp, dict):
        return False
    msg = msg_of(resp)
    if re.search(r"ulp", msg, re.I):
        return False
    if to_float(resp.get("code")) == -1:
        return True
    return bool(re.search(r"登录失效|未登录|token\s*(失效|过期|无效)|invalid.*token|请重新登录", msg, re.I))


def needs_captcha(resp: Any) -> bool:
    if not isinstance(resp, dict):
        return False
    if to_float(resp.get("code")) == -11:
        return True
    return bool(re.search(r"风险识别|验证码|校验码|滑块", msg_of(resp)))


def has_ulp_member(resp: Dict[str, Any]) -> bool:
    """user-info(data.ulp_user_id / ulp_user_info) 判定会员是否已建立"""
    data = safe_data(resp)
    if to_float(data.get("ulp_user_id")) > 0:
        return True
    info = data.get("ulp_user_info")
    if isinstance(info, list):
        return len(info) > 0
    return bool(info)


def login_by_code(server: str, code: str, proxies: Dict[str, str] | None) -> Tuple[str | None, Dict[str, Any] | None]:
    try:
        print("🔐 [登录] 使用 code 换 token")
        response = request_with_proxy(
            "POST",
            mobil_url(LOGIN_ROUTE),
            headers={**common_headers(), "Content-Type": "application/x-www-form-urlencoded"},
            data=urlencode({"code": code}),
            proxies=proxies,
            server=server,
        )

        try:
            data = response.json()
        except Exception:
            data = {"raw": response.text[:800]}

        token = extract_token(data)
        if token:
            print(f"✅ [登录] token 获取成功: {mask(token)}")
            return token, data

        print(f"❌ [登录] 未识别 token 字段: {json_preview(data)}")
        return None, data
    except Exception as exc:
        print(f"❌ [登录] 请求异常: {exc}")
        return None, None


def api_get(server: str, url: str, token: str, proxies: Dict[str, str] | None, cookie_jar: Dict[str, str] | None = None) -> Dict[str, Any]:
    response = request_with_proxy(
        "GET",
        url,
        headers=common_headers(token),
        proxies=proxies,
        server=server,
        cookies=cookie_jar,
    )
    update_cookies(cookie_jar, response)
    try:
        return response.json()
    except Exception:
        return {
            "code": -1,
            "msg": f"JSON解析失败: {response.text[:300]}",
        }


def api_post(server: str, url: str, token: str, proxies: Dict[str, str] | None, payload: Dict[str, Any], cookie_jar: Dict[str, str] | None = None) -> Dict[str, Any]:
    response = request_with_proxy(
        "POST",
        url,
        headers=common_headers(token),
        json=payload,
        proxies=proxies,
        server=server,
        cookies=cookie_jar,
    )
    update_cookies(cookie_jar, response)
    try:
        return response.json()
    except Exception:
        return {
            "code": -1,
            "msg": f"JSON解析失败: {response.text[:300]}",
        }


def api_post_form(server: str, url: str, token: str, proxies: Dict[str, str] | None, payload: Dict[str, Any] | None, cookie_jar: Dict[str, str] | None = None) -> Dict[str, Any]:
    """SHOPWIND/Yii2 接口用 form 提交（登录/签到），空体传 None"""
    body = urlencode(payload) if payload else ""
    response = request_with_proxy(
        "POST",
        url,
        headers=common_headers(token),
        data=body,
        proxies=proxies,
        server=server,
        cookies=cookie_jar,
    )
    update_cookies(cookie_jar, response)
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
    """优先使用缓存 token（会员信息接口验证），失效自动 code 刷新"""
    cache_token = get_cached_token(server)
    if cache_token:
        print("🔍 [缓存] 验证 token")
        try:
            info = api_get(server, mobil_url(USER_INFO_ROUTE), cache_token, proxies)
            # code==0 正常；-9 ulp 说明 mall token 仍有效只是未注册会员
            if info.get("code") == 0 or is_ulp_unregistered(info):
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


def precheck(server: str, token: str, proxies: Dict[str, str] | None, cookie_jar: Dict[str, str]) -> Tuple[str, str]:
    """只读预检：返回 unregistered / signed / unsigned / expired / unknown 与会员名"""
    member_name = ""

    info = api_get(server, mobil_url(USER_INFO_ROUTE), token, proxies, cookie_jar)
    if is_login_expired(info):
        return "expired", member_name
    if is_ulp_unregistered(info):
        return "unregistered", member_name
    if info.get("code") == 0:
        data = safe_data(info)
        member = has_ulp_member(info)
        member_name = str(data.get("nickname") or data.get("nick_name") or data.get("mobile") or "")
        if member:
            if member_name:
                print(f"✅ [会员] 会员校验通过（{member_name}）")
            else:
                print("✅ [会员] 会员校验通过")

        task = api_get(server, mobil_url(USER_TASK_ROUTE), token, proxies, cookie_jar)
        task_data = task.get("data") if isinstance(task.get("data"), dict) else {}
        inner = task_data.get("data") if isinstance(task_data.get("data"), dict) else {}
        need_improve = to_float(inner.get("need_improve_user_info")) == 1
        if not member or need_improve:
            return "unregistered", member_name
    else:
        print(f"⚠️ [会员] 会员信息异常：{msg_of(info) or json_preview(info, 200)}")

    sign_info = api_get(server, mobil_url(SIGN_INFO_ROUTE), token, proxies, cookie_jar)
    if is_login_expired(sign_info):
        return "expired", member_name
    if is_ulp_unregistered(sign_info):
        return "unregistered", member_name
    if sign_info.get("code") == 0:
        signed = bool(safe_data(sign_info).get("now_date_is_sign"))
        return ("signed" if signed else "unsigned"), member_name
    return "unknown", member_name


def report_sign(resp: Dict[str, Any]) -> Tuple[str, str]:
    if resp.get("code") == 0:
        data = safe_data(resp)
        days = data.get("sign_continue_text") or data.get("sign_continue_day") or data.get("sign_continue") or ""
        points = data.get("sign_once_point") or data.get("point") or ""
        if data.get("now_date_is_sign"):
            msg = "签到成功"
            if days:
                msg += f"，已累计签到 {days} 天"
            if points:
                msg += f"，本次 +{points} 积分"
            print(f"✅ [签到] {msg}")
            return "ok", msg
        msg = f"签到已处理：{json_preview(resp, 200)}"
        print(f"✅ [签到] {msg}")
        return "ok", msg

    msg = msg_of(resp)
    if is_ulp_unregistered(resp):
        print(f"⚠️ [签到] {UNREG_MSG}")
        return "unregistered", "未注册会员，需先在小程序完善会员信息"
    if re.search(r"已签|已经签|签到过|重复|already", msg, re.I):
        text = f"今日已签到（{msg}）"
        print(f"✅ [签到] {text}")
        return "ok", text
    if needs_captcha(resp):
        text = f"触发风控图形验证码（{msg or '风险识别'}），不自动绕过，请稍后手动在小程序内签到或降低频率"
        print(f"⚠️ [签到] {text}")
        return "captcha", text
    text = f"签到失败：{msg or json_preview(resp, 200)}"
    print(f"❌ [签到] {text}")
    return "fail", text


def run_account(index: int, total: int, server: str) -> Dict[str, Any]:
    result = {
        "server": server,
        "success": False,
        "proxyStatus": "未使用代理",
        "proxyIp": "-",
        "token": "-",
        "memberMsg": "-",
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

    token, raw_login = login_with_cache(server, proxies)
    if not token:
        result["error"] = f"登录失败: {json_preview(raw_login)}"
        return result

    result["token"] = mask(token)

    try:
        cookie_jar: Dict[str, str] = {}

        state, member_name = precheck(server, token, proxies, cookie_jar)
        if state == "expired":
            print("🔁 [登录] token 失效，重新登录后重试")
            token, raw_login = login_with_cache(server, proxies)
            if not token:
                result["error"] = f"重新登录失败: {json_preview(raw_login)}"
                return result
            result["token"] = mask(token)
            cookie_jar = {}
            state, member_name = precheck(server, token, proxies, cookie_jar)

        result["memberMsg"] = member_name or "会员态已校验"

        if state == "unregistered":
            result["signMsg"] = f"⚠️ {UNREG_MSG}"
            print(f"⚠️ [会员] {UNREG_MSG}")
            return result

        if state == "signed":
            result["signMsg"] = "今日已签到"
            print("✅ [签到] 今日已签到")
            result["success"] = True
            return result

        wait_time = random.uniform(1.5, 3.5)
        print(f"⏳ [延迟] 签到前等待 {wait_time:.1f}s")
        sleep(wait_time)

        sign_resp = api_post_form(server, mobil_url(SIGN_IN_ROUTE), token, proxies, None, cookie_jar)

        if is_login_expired(sign_resp):
            print("🔁 [登录] 签到时 token 失效，重新登录后重试")
            token, raw_login = login_with_cache(server, proxies)
            if token:
                result["token"] = mask(token)
                cookie_jar = {}
                sleep(random.uniform(1.5, 3.0))
                sign_resp = api_post_form(server, mobil_url(SIGN_IN_ROUTE), token, proxies, None, cookie_jar)

        status, sign_msg = report_sign(sign_resp)
        result["signMsg"] = sign_msg
        result["success"] = status == "ok"
        return result

    except Exception as exc:
        result["error"] = traceback.format_exc().strip()
        print(f"❌ [账号] 执行失败: {exc}")
        return result


def build_notify(results: List[Dict[str, Any]]) -> str:
    success_count = sum(1 for item in results if item["success"])
    fail_count = len(results) - success_count

    content = f"""⛽ 美孚臻享俱乐部任务结果

━━━━━━━━━━━━━━━━━━━━
🏁 总结：{success_count} 成功 / {fail_count} 失败
🕒 时间：{now_text()}
━━━━━━━━━━━━━━━━━━━━
"""

    for idx, res in enumerate(results, 1):
        icon = "✅" if res["success"] else "❌"

        content += f"""
🧩 账号 {idx}
👤 会员：{res["memberMsg"]}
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
                "memberMsg": "-",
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
    print("║ 🏁 美孚臻享俱乐部任务执行完成                ║")
    print(f"║ ✅ 成功: {success_count:<39}║")
    print(f"║ ❌ 失败: {fail_count:<39}║")
    print(f"║ 🕒 结束时间: {now_text():<32}║")
    print("╚" + "═" * 50 + "╝")

    send_pushplus("⛽ 美孚臻享俱乐部任务完成", build_notify(results))


if __name__ == "__main__":
    main()
