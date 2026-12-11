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
name: 海底捞
cron: 31 6 * * *
海底捞火锅小程序动态 code 版

功能：
  1. 四端口本地服务获取微信 code
  2. /api/gateway/login/center/login/wechatLogin 使用 code 换 token（源接口用 openId+uid，code 版按
     codeType 静默登录语义改为传 code，源脚本的 openId/uid 抓包兜底保留）
  3. 每日签到（签到奖励：碎片/成长值/菜品）
  4. 查询碎片余额与过期时间
  5. 查询会员信息（捞币/捞龄/成长值）
  6. PushPlus 推送
  7. 品赞代理，业务请求优先代理，失败直连兜底

环境变量：
  PLUSPLUS_TOKEN    PushPlus token，可选
  QYWX_TOKEN        企业微信机器人 Webhook key，可选（机器人地址 ?key= 后面的值）
  PROXY_API         品赞代理提取 API，可选
  PROXY_TYPE        http / socks5，默认 http
  HDL               可选抓包兜底，格式 openId&uid 或 wx#openId&uid 或 app#TOKEN_APP_xxx（按账号序号对齐）

⚠️ 登录接口为推断（源脚本登录用 openId+uid 抓包，无 code 参数位），失败请抓包核对

依赖：
  pip install requests
  socks5 代理需：
  pip install requests[socks]
"""

import json
import os
import random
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



APP_NAME = "海底捞火锅小程序"
APPID = "wx1ddeb67115f30d1a"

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

BASE_URL = "https://superapp-public.kiwa-tech.com"
LOGIN_URL = f"{BASE_URL}/api/gateway/login/center/login/v2/wechatLogin"
GET_OPENID_URL = f"{BASE_URL}/CaterWeixin/ws/external/getId.json"
SIGN_URL = f"{BASE_URL}/activity/wxapp/signin/signin"
FRAGMENT_URL = f"{BASE_URL}/activity/wxapp/signin/queryFragment"
MEMBER_INFO_URL = f"{BASE_URL}/activity/wxapp/applet/queryMemberCacheInfo"
GROWTH_INFO_URL = f"{BASE_URL}/activity/wxapp/applet/queryGrowthInfo"
CACHE_DIR = os.environ.get("CODE_CACHE_DIR", os.path.join(os.path.expanduser("~"), "Documents", "写代码"))

os.makedirs(CACHE_DIR, exist_ok=True)

COOKIE_FILE = os.path.join(CACHE_DIR, "hdlcookie.json")
USER_AGENT = (
    "MicroMessenger/7.0.20.1781(0x6700143B) NetType/WIFI MiniProgramEnv/Windows "
    "WindowsWechat/WMPF WindowsWechat(0x63090a13) UnifiedPCWindowsWechat(0xf254032b) XWEB/13655"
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
    print("║ 🍲 海底捞火锅小程序动态 code 版             ║")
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
    if ref == "1":
        ref = "6"  # 海底捞需要 Annonen 号（ref=6），ref=1 的 code 无效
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


def common_headers(token: str | None = None, referer: str = "") -> Dict[str, str]:
    headers = {
        "User-Agent": USER_AGENT,
        "Content-Type": "application/json",
        "Accept": "*/*",
        "accept-language": "zh-CN,zh;q=0.9",
        "platformname": "wechat",
        "appid": "15",
        "appname": "HDLMember",
        "appversion": "3.257.0",
        "xweb_xhr": "1",
        "Referer": referer or f"https://servicewechat.com/{APPID}/236/page-frame.html",
    }
    if token:
        headers["_haidilao_app_token"] = token
    return headers


def extract_token(data: Any) -> str | None:
    if not isinstance(data, dict):
        return None

    candidates = [
        data.get("token"),
        data.get("accessToken"),
        data.get("access_token"),
    ]

    inner = data.get("data")
    if isinstance(inner, dict):
        candidates.extend([
            inner.get("token"),
            inner.get("accessToken"),
            inner.get("access_token"),
        ])

    for item in candidates:
        if item and item != "null":
            return str(item)

    return None


def login_by_code(server: str, code: str, proxies: Dict[str, str] | None) -> Tuple[str | None, Dict[str, Any] | None]:
    """两步登录（2026-12 反编译还原）：
    1. getId.json: wx.login code → openId + unionid
    2. wechatLogin v2: openId + unionid → token
    """
    try:
        # 步骤1: code 换 openId/unionid
        print("🔐 [登录] 步骤1: getId.json (code → openId/unionid)")
        resp1 = request_with_proxy(
            "POST",
            GET_OPENID_URL,
            headers=common_headers(),
            json={"code": code},
            proxies=proxies,
            server=server,
        )
        try:
            d1 = resp1.json()
        except Exception:
            print(f"❌ [登录] getId 响应非 JSON: {resp1.text[:200]}")
            return None, None
        open_id = d1.get("openid") or d1.get("openId") or ""
        union_id = d1.get("unionid") or d1.get("unionId") or ""
        if not open_id:
            print(f"❌ [登录] getId 未返回 openid: {json_preview(d1)}")
            return None, d1
        print(f"✅ [登录] openid 获取成功: {mask(open_id)}")

        # 步骤2: openId + unionid → token
        print("🔐 [登录] 步骤2: wechatLogin v2 (openId+unionid → token)")
        response = request_with_proxy(
            "POST",
            LOGIN_URL,
            headers=common_headers(),
            json={
                "type": 1,
                "country": "CN",
                "codeType": 1,
                "business": "登录",
                "terminal": "会员小程序",
                "openId": open_id,
                "uid": union_id,
            },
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


def parse_hdl_env() -> List[Dict[str, str]]:
    """解析 HDL 抓包兜底变量：wx#openId&uid / openId&uid / app#TOKEN_APP_xxx / TOKEN_APP_xxx"""
    accounts: List[Dict[str, str]] = []
    raw = os.getenv("HDL", "")
    for item in [p for p in raw.replace("\n", "&").split("&") if p.strip()]:
        parts = item.split("#")
        if parts[0].strip() == "wx" and len(parts) >= 3:
            sub = parts[1].split("&")
            accounts.append({"type": "wx", "openId": sub[0].strip(), "uid": sub[1].strip() if len(sub) > 1 else ""})
        elif parts[0].strip() == "app" and len(parts) >= 2:
            accounts.append({"type": "app", "token": parts[1].strip()})
        elif "&" in item:
            sub = item.split("&")
            accounts.append({"type": "wx", "openId": sub[0].strip(), "uid": sub[1].strip() if len(sub) > 1 else ""})
        else:
            accounts.append({"type": "app", "token": item.strip()})
    return accounts


def login_wx_by_openid(server: str, open_id: str, uid: str, proxies: Dict[str, str] | None) -> Tuple[str | None, Dict[str, Any] | None]:
    """源脚本原版 openId+uid 登录（抓包兜底路径）"""
    try:
        print("🔐 [登录] 使用 openId+uid 登录（抓包兜底）")
        response = request_with_proxy(
            "POST",
            LOGIN_URL,
            headers=common_headers(),
            json={
                "type": 1,
                "country": "CN",
                "codeType": 1,
                "business": "登录",
                "terminal": "会员小程序",
                "openId": open_id,
                "uid": uid,
            },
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

        print(f"❌ [登录] 登录失败: {json_preview(data, 200)}")
        return None, data
    except Exception as exc:
        print(f"❌ [登录] 请求异常: {exc}")
        return None, None


def api_post(server: str, url: str, token: str, proxies: Dict[str, str] | None, payload: Dict[str, Any] | None = None, referer: str = "") -> Dict[str, Any]:
    response = request_with_proxy(
        "POST",
        url,
        headers=common_headers(token, referer),
        json=payload if payload is not None else {},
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


def set_cached_token(server: str, token: str) -> None:
    cache = load_token_cache()
    cache[server] = {
        "token": token,
        "expireTime": datetime.fromtimestamp(time.time() + 24 * 3600).isoformat(),
        "updateTime": datetime.now().isoformat(),
    }
    save_token_cache(cache)


def verify_token(server: str, token: str, proxies: Dict[str, str] | None) -> bool:
    resp = api_post(server, MEMBER_INFO_URL, token, proxies, {"type": 1})
    return bool(resp.get("success"))


def login_with_cache(server: str, proxies: Dict[str, str] | None) -> Tuple[str | None, str]:
    """优先使用缓存 token（会员信息接口验证），失效自动 code 刷新；支持 HDL 抓包兜底"""
    cache_token = get_cached_token(server)
    if cache_token:
        print("🔍 [缓存] 验证 token")
        try:
            if verify_token(server, cache_token, proxies):
                print("✅ [缓存] token 有效")
                return cache_token, ""
        except Exception as exc:
            print(f"⚠️ [缓存] 验证异常: {exc}")
        print("⚠️ [缓存] token 已失效，重新登录")

    accounts = parse_hdl_env()
    account_index = SERVERS.index(server) if server in SERVERS else 0
    if account_index < len(accounts):
        account = accounts[account_index]
        if account["type"] == "wx":
            token, _ = login_wx_by_openid(server, account["openId"], account["uid"], proxies)
            if token:
                set_cached_token(server, token)
                return token, ""
        else:
            print(f"🔑 [登录] 使用 HDL 抓包 token: {mask(account['token'])}")
            set_cached_token(server, account["token"])
            return account["token"], ""

    code = get_code_with_retry(server)
    if not code:
        return None, ""

    token, raw_login = login_by_code(server, code, proxies)
    if not token:
        return None, ""

    set_cached_token(server, token)
    return token, ""


def run_account(index: int, total: int, server: str) -> Dict[str, Any]:
    result = {
        "server": server,
        "success": False,
        "proxyStatus": "未使用代理",
        "proxyIp": "-",
        "token": "-",
        "signMsg": "-",
        "fragmentMsg": "-",
        "memberMsg": "-",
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

    token, nick_name = login_with_cache(server, proxies)
    if not token:
        result["error"] = "登录失败: 未获取到 token"
        return result

    result["token"] = mask(token)

    try:
        # 每日签到
        sign_resp = api_post(server, SIGN_URL, token, proxies, {"signinSource": "MiniApp"})
        if sign_resp.get("success"):
            detail_list = safe_data(sign_resp).get("signinQueryDetailList") or []
            today = detail_list[0] if len(detail_list) >= 1 else {}
            tomorrow = detail_list[1] if len(detail_list) >= 2 else {}
            reward_parts = []
            if today.get("fragment"):
                reward_parts.append(f"碎片{today['fragment']}")
            if today.get("growthSeries"):
                reward_parts.append(f"成长值{today['growthSeries']}")
            if today.get("dishes"):
                reward_parts.append(f"菜品{today['dishes']}")
            result["signMsg"] = "签到成功，获得 " + ("、".join(reward_parts) or "奖励")
            print(f"✅ [签到] {nick_name or '账号'} {result['signMsg']}")
            if tomorrow:
                tomorrow_parts = []
                if tomorrow.get("fragment"):
                    tomorrow_parts.append(f"碎片{tomorrow['fragment']}")
                if tomorrow.get("growthSeries"):
                    tomorrow_parts.append(f"成长值{tomorrow['growthSeries']}")
                if tomorrow.get("dishes"):
                    tomorrow_parts.append(f"菜品{tomorrow['dishes']}")
                if tomorrow_parts:
                    print(f"📅 [签到] 明日签到奖励: {'、'.join(tomorrow_parts)}")
        else:
            result["signMsg"] = sign_resp.get("msg") or sign_resp.get("error") or json_preview(sign_resp, 200)
            print(f"❌ [签到] {nick_name or '账号'} 签到失败，原因：{result['signMsg']}")

        # 查询碎片余额
        fragment_resp = api_post(server, FRAGMENT_URL, token, proxies)
        if fragment_resp.get("success"):
            total = safe_data(fragment_resp).get("total", "-")
            expire_date = safe_data(fragment_resp).get("expireDate", "-")
            result["fragmentMsg"] = f"碎片 {total}（{expire_date} 过期）"
            print(f"💰 [碎片] {result['fragmentMsg']}")
        else:
            print(f"⚠️ [碎片] 查询失败: {json_preview(fragment_resp, 200)}")

        # 会员信息
        member_resp = api_post(server, MEMBER_INFO_URL, token, proxies, {"type": 1})
        if member_resp.get("success"):
            member_data = safe_data(member_resp)
            coin_num = member_data.get("coinNum", "-")
            member_age = member_data.get("memberAge", "-")
            growth_value = member_data.get("growthValue", "-")
            customer_name = member_data.get("customerName", "")
            result["memberMsg"] = f"捞币 {coin_num}，捞龄 {member_age} 年，成长值 {growth_value}"
            print(f"👤 [会员] {customer_name or nick_name or '账号'} {result['memberMsg']}")
        else:
            print(f"⚠️ [会员] 信息获取失败: {json_preview(member_resp, 200)}")

        result["success"] = True
        return result

    except Exception as exc:
        result["error"] = traceback.format_exc().strip()
        print(f"❌ [账号] 执行失败: {exc}")
        return result


def build_notify(results: List[Dict[str, Any]]) -> str:
    success_count = sum(1 for item in results if item["success"])
    fail_count = len(results) - success_count

    content = f"""🍲 海底捞火锅任务结果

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
🧧 碎片：{res["fragmentMsg"]}
👤 会员：{res["memberMsg"]}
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
                "fragmentMsg": "-",
                "memberMsg": "-",
                "error": traceback.format_exc().strip(),
            })

        if index < len(SERVERS):
            print("⏳ [间隔] 等待 2s 后处理下一个账号")
            sleep(2)

    success_count = sum(1 for item in results if item["success"])
    fail_count = len(results) - success_count

    print()
    print("╔" + "═" * 50 + "╗")
    print("║ 🏁 海底捞任务执行完成                      ║")
    print(f"║ ✅ 成功: {success_count:<39}║")
    print(f"║ ❌ 失败: {fail_count:<39}║")
    print(f"║ 🕒 结束时间: {now_text():<32}║")
    print("╚" + "═" * 50 + "╝")

    send_pushplus("🍲 海底捞任务完成", build_notify(results))


if __name__ == "__main__":
    main()
