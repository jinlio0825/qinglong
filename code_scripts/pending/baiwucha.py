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
name: 白雾茶
cron: 3 9 * * *
白雾茶（霸王茶姬 qmai 平台）动态 code 版

功能：
  1. 本地 code 服务获取微信 code
  2. /account-center/oauth/mini-app-login 使用 code 换 qm-user-token
     —— 企迈 AES-GCM 加密登录（实证，同平台 qmai 脚本验证通过）；
     企迈全站接口（含签到/积分/用户信息等业务接口）统一走 AES-GCM 加密请求
  3. 查询用户信息
  4. 查询新版签到状态（userSignStatistics）
  5. 每日签到（takePartInSign，含 md5 签名）
  6. 查询积分（含即将过期积分）
  7. Token 本地缓存与自动刷新
  8. PushPlus 推送
  9. 品赞代理，业务请求优先代理，失败直连兜底

⚠️ 登录已改为企迈 AES-GCM 加密登录（实证）；业务端点路径沿用原值，未经真机验证，
   失败请抓包核对。

环境变量：
  PLUSPLUS_TOKEN    PushPlus token，可选
  QYWX_TOKEN        企业微信机器人 Webhook key，可选（机器人地址 ?key= 后面的值）
  PROXY_API         品赞代理提取 API，可选
  PROXY_TYPE        http / socks5，默认 http

依赖：
  pip install requests pycryptodome
  socks5 代理需：
  pip install requests[socks]
"""

import base64
import hashlib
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


try:
    from Crypto.Cipher import AES
except ImportError:
    AES = None


APP_NAME = "白雾茶小程序"
APPID = "wxafec6f8422cb357b"

SERVERS = ["127.0.0.1:8088"]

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

BASE_URL = "https://webapi2.qmai.cn"
LOGIN_URL = f"{BASE_URL}/web/account-center/oauth/mini-app-login"
CHECK_LOGIN_URL = f"{BASE_URL}/web/catering2-apiserver/crm/customer-center"
USER_INFO_URL = f"{BASE_URL}/web/catering/crm/personal-info"
SIGN_STATS_URL = f"{BASE_URL}/web/cmk-center/sign/userSignStatistics"
SIGN_TAKE_URL = f"{BASE_URL}/web/cmk-center/sign/takePartInSign"
POINTS_URL = f"{BASE_URL}/web/catering/crm/points-info"

NEW_ACTIVITY_ID = "1080523113114726401"
SELLER_ID = "49006"

# —— 企迈全站 AES-GCM 加密固定参数（源自解包 requestEncryptSdk，同平台脚本验证）——
KEY_RAW = "mN6KpXq8Sv2WxYz9LdFcRgHjMnBvCtDxZaS3QwE5rT0yU7I4O1A"
KEY_VERSION = "1.0.0"
META_HEADER = "QM-Encrypt-Meta"
CACHE_DIR = os.environ.get("CODE_CACHE_DIR", os.path.join(os.path.expanduser("~"), "Documents", "写代码"))

os.makedirs(CACHE_DIR, exist_ok=True)

COOKIE_FILE = os.path.join(CACHE_DIR, "bwchacookie.json")
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/122.0.0.0 Safari/537.36 MicroMessenger/7.0.20.1781(0x6700143B) NetType/WIFI "
    "MiniProgramEnv/Windows WindowsWechat/WMPF WindowsWechat(0x63090a1b)XWEB/11097"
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
    print("║ 🍵 白雾茶动态 code 版                         ║")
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
      YYB_BASE  YYB 服务地址，例如 http://127.0.0.1:8000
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


def b64relax(value: str) -> bytes:
    """宽松 base64 解码（自动补齐 padding）。"""
    return base64.b64decode(value + "=" * ((4 - len(value) % 4) % 4))


def derive_key(raw: str) -> bytes:
    """解包 M()：宽松 base64 解码，非 32 字节则取前 32 补零。"""
    try:
        b = b64relax(raw)
    except Exception:
        b = raw.encode("utf-8")
    if len(b) == 32:
        return b
    out = bytearray(32)
    out[: min(len(b), 32)] = b[:32]
    return bytes(out)


KEY = derive_key(KEY_RAW)


def gcm_encrypt(plaintext: str, iv: bytes) -> str:
    """AES-256-GCM：返回 base64(ciphertext + 16字节tag)。"""
    cipher = AES.new(KEY, AES.MODE_GCM, nonce=iv)
    enc, tag = cipher.encrypt_and_digest(plaintext.encode("utf-8"))
    return base64.b64encode(enc + tag).decode("utf-8")


def gcm_decrypt(payload_b64: str, iv: bytes) -> str:
    buf = base64.b64decode(payload_b64)
    tag = buf[-16:]
    data = buf[:-16]
    cipher = AES.new(KEY, AES.MODE_GCM, nonce=iv)
    return cipher.decrypt_and_verify(data, tag).decode("utf-8")


def common_headers(token: str | None = None) -> Dict[str, str]:
    """企迈平台固定头（参考源脚本与同平台契约）。"""
    headers = {
        "User-Agent": USER_AGENT,
        "Accept": "v=1.0",
        "Content-Type": "application/json",
        "xweb_xhr": "1",
        "qm-from-type": "catering",
        "qm-from": "wechat",
        "scene": "1101",
        "store-id": SELLER_ID,
        "multi-store-id": "",
        "accept-language": "zh-CN",
        "sec-fetch-site": "cross-site",
        "sec-fetch-mode": "cors",
        "sec-fetch-dest": "empty",
        "Referer": f"https://servicewechat.com/{APPID}/xxx/page-frame.html",
    }
    if token:
        headers["qm-user-token"] = token
    return headers


def qmai_request(
    method: str,
    url: str,
    body: Dict[str, Any],
    token: str = "",
    extra_headers: Dict[str, str] | None = None,
    proxies: Dict[str, str] | None = None,
    server: str = "",
) -> Dict[str, Any]:
    """企迈加密请求：AES-GCM 请求体 + QM-Encrypt-Meta 头，响应加密时自动解密。"""
    if AES is None:
        return {"status": False, "code": -1, "message": "缺少 pycryptodome，请先 pip install pycryptodome"}

    payload_obj = dict(body or {})
    if not payload_obj.get("appid"):
        payload_obj["appid"] = APPID
    iv = os.urandom(12)
    ts = int(time.time() * 1000)
    meta = base64.b64encode(
        json.dumps({
            "version": KEY_VERSION,
            "timestamp": ts,
            "iv": base64.b64encode(iv).decode("utf-8"),
        }).encode("utf-8")
    ).decode("utf-8")

    headers = common_headers(token)
    headers[META_HEADER] = meta
    if extra_headers:
        headers.update(extra_headers)

    response = request_with_proxy(
        method,
        url,
        headers=headers,
        json={"payload": gcm_encrypt(json.dumps(payload_obj), iv)},
        proxies=proxies,
        server=server,
    )
    try:
        data = response.json()
    except Exception:
        return {"status": False, "code": -1, "message": f"JSON解析失败: {response.text[:300]}"}

    if isinstance(data, dict) and isinstance(data.get("payload"), str):
        rmeta = response.headers.get(META_HEADER) or response.headers.get(META_HEADER.lower())
        if not rmeta:
            return {"status": False, "code": -1, "message": "响应加密但缺少 QM-Encrypt-Meta"}
        try:
            meta_obj = json.loads(b64relax(rmeta).decode("utf-8"))
            return json.loads(gcm_decrypt(data["payload"], b64relax(meta_obj["iv"])))
        except Exception as exc:
            return {"status": False, "code": -1, "message": f"响应解密失败: {exc}"}

    return data


def is_ok(data: Any) -> bool:
    """qmai 平台响应判定：status == True"""
    return isinstance(data, dict) and data.get("status") is True


def err_msg(data: Any) -> str:
    if isinstance(data, dict):
        return str(data.get("message") or data.get("msg") or json_preview(data, 200))
    return str(data)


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


def extract_user_id(data: Any) -> str:
    """从登录响应里提取用户 id（签名用）"""
    if not isinstance(data, dict):
        return ""

    inner = data.get("data")
    if isinstance(inner, dict):
        for key in ("userId", "user_id", "id", "uid", "memberId"):
            value = inner.get(key)
            if value not in (None, "", "null"):
                return str(value)

        user = inner.get("user")
        if isinstance(user, dict):
            for key in ("userId", "user_id", "id", "uid", "memberId"):
                value = user.get(key)
                if value not in (None, "", "null"):
                    return str(value)

    for key in ("userId", "user_id", "id", "uid", "memberId"):
        value = data.get(key)
        if value not in (None, "", "null"):
            return str(value)

    return ""


def make_sign(timestamp: str, user_id: str) -> str:
    """照源脚本 getSign：键名升序 k=v& 拼接 + &key=反转 activityId 后 md5"""
    data_object = {
        "activityId": NEW_ACTIVITY_ID,
        "sellerId": SELLER_ID,
        "timestamp": timestamp,
        "userId": user_id,
    }
    query_string = "&".join(f"{key}={data_object[key]}" for key in sorted(data_object.keys()))
    query_string += f"&key={NEW_ACTIVITY_ID[::-1]}"
    return hashlib.md5(query_string.encode("utf-8")).hexdigest()


def login_by_code(server: str, code: str, proxies: Dict[str, str] | None) -> Tuple[str | None, Dict[str, Any] | None]:
    """企迈 AES-GCM 加密登录（实证）：code 换 qm-user-token"""
    try:
        print("🔐 [登录] 使用 code 换 qm-user-token（企迈 AES-GCM 加密登录）")
        data = qmai_request(
            "POST",
            LOGIN_URL,
            {"code": code, "eVersion": "1.0"},
            proxies=proxies,
            server=server,
        )
        if not (data.get("status") is True and int(data.get("code") or 0) == 0):
            print(f"❌ [登录] 接口返回失败: {json_preview(data)}")
            return None, data

        token = extract_token(data)
        if token:
            user_id = extract_user_id(data)
            if user_id:
                ACCOUNT_USER_ID[server] = user_id
                print(f"✅ [登录] token 获取成功: {mask(token)} (userId={user_id})")
            else:
                print(f"✅ [登录] token 获取成功: {mask(token)} (userId 未识别)")
            return token, data

        print(f"❌ [登录] 未识别 token 字段: {json_preview(data)}")
        return None, data
    except Exception as exc:
        print(f"❌ [登录] 请求异常: {exc}")
        return None, None


ACCOUNT_USER_ID: Dict[str, str] = {}


def api_get(server: str, url: str, token: str, proxies: Dict[str, str] | None) -> Dict[str, Any]:
    """业务 GET：企迈加密契约统一 POST + 加密 body（照 smallfawn qmai.js request()）。"""
    return qmai_request(
        "POST",
        url,
        {},
        token=token or "",
        proxies=proxies,
        server=server,
    )


def api_post(server: str, url: str, token: str, proxies: Dict[str, str] | None, payload: Dict[str, Any]) -> Dict[str, Any]:
    """业务 POST：企迈接口走 AES-GCM 加密请求。"""
    return qmai_request(
        "POST",
        url,
        payload,
        token=token or "",
        proxies=proxies,
        server=server,
    )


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


def get_cached_user_id(server: str) -> str:
    entry = load_token_cache().get(server) or {}
    return str(entry.get("userId") or "")


def set_cached_token(server: str, token: str, expire_time: str, user_id: str = "") -> None:
    cache = load_token_cache()
    cache[server] = {
        "token": token,
        "expireTime": expire_time,
        "updateTime": datetime.now().isoformat(),
        "userId": user_id,
    }
    save_token_cache(cache)


def login_with_cache(server: str, proxies: Dict[str, str] | None) -> Tuple[str | None, Dict[str, Any] | None]:
    """优先使用缓存 token（用户中心接口验证），失效自动 code 刷新"""
    cache_token = get_cached_token(server)
    if cache_token:
        ACCOUNT_USER_ID[server] = get_cached_user_id(server)
        print("🔍 [缓存] 验证 token")
        try:
            check_resp = api_get(server, f"{CHECK_LOGIN_URL}?appid={APPID}", cache_token, proxies)
            if is_ok(check_resp) or check_resp.get("status"):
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
    set_cached_token(server, token, expire_time, ACCOUNT_USER_ID.get(server, ""))
    return token, raw_login


def run_account(index: int, total: int, server: str) -> Dict[str, Any]:
    result = {
        "server": server,
        "success": False,
        "proxyStatus": "未使用代理",
        "proxyIp": "-",
        "token": "-",
        "userMsg": "-",
        "signMsg": "-",
        "pointMsg": "-",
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
        # 用户信息
        user_resp = api_get(server, f"{USER_INFO_URL}?appid={APPID}", token, proxies)
        if is_ok(user_resp):
            info = safe_data(user_resp)
            phone = str(info.get("mobilePhone") or "")
            nick = info.get("name") or "未知用户"
            result["userMsg"] = f"{nick}({phone})"
            print(f"✅ [用户] {nick} 登录成功")
        else:
            result["userMsg"] = err_msg(user_resp)
            print(f"⚠️ [用户] {result['userMsg']}")

        sleep(random.randint(1, 3))

        # 查询新版签到状态
        stats_resp = api_post(
            server,
            SIGN_STATS_URL,
            token,
            proxies,
            {"activityId": NEW_ACTIVITY_ID, "appid": APPID},
        )
        sign_days = None
        need_sign = True
        if is_ok(stats_resp):
            stats = safe_data(stats_resp)
            sign_days = stats.get("signDays")
            if stats.get("signStatus") == 1:
                need_sign = False
                result["signMsg"] = f"今天已经签到过了, 已连续签到{sign_days}天"
                print(f"✅ [签到] {result['signMsg']}")
            else:
                print("🔍 [签到] 今日未签到，准备签到")
        else:
            print(f"⚠️ [签到] 查询签到状态失败: {err_msg(stats_resp)}")

        # 签到
        if need_sign:
            wait_time = random.randint(3, 5)
            print(f"⏳ [签到] 签到前等待 {wait_time}s")
            sleep(wait_time)

            user_id = ACCOUNT_USER_ID.get(server, "")
            timestamp = str(int(time.time() * 1000))
            sign_resp = api_post(
                server,
                SIGN_TAKE_URL,
                token,
                proxies,
                {
                    "activityId": NEW_ACTIVITY_ID,
                    "storeId": int(SELLER_ID),
                    "timestamp": int(timestamp),
                    "signature": make_sign(timestamp, user_id),
                    "appid": APPID,
                    "store_id": int(SELLER_ID),
                },
            )
            if is_ok(sign_resp):
                result["signMsg"] = "新版-签到成功"
                print(f"✅ [签到] {result['signMsg']}")
            else:
                result["signMsg"] = f"新版-签到失败: {err_msg(sign_resp)}"
                print(f"❌ [签到] {result['signMsg']}")

        sleep(random.randint(1, 3))

        # 积分查询
        point_resp = api_post(server, POINTS_URL, token, proxies, {"appid": APPID})
        if is_ok(point_resp):
            data = safe_data(point_resp)
            total_points = data.get("totalPoints", "未知")
            soon_expired = data.get("soonExpiredPoints", 0) or 0
            expired_time = data.get("expiredTime", "")
            result["pointMsg"] = f"当前积分: {total_points}"
            if soon_expired and to_float(soon_expired) > 0:
                result["pointMsg"] += f"（{soon_expired}积分将在{expired_time}失效）"
            else:
                result["pointMsg"] += "（暂无过期积分）"
            print(f"💰 [积分] {result['pointMsg']}")
        else:
            result["pointMsg"] = err_msg(point_resp)
            print(f"⚠️ [积分] {result['pointMsg']}")

        result["success"] = True
        return result

    except Exception as exc:
        result["error"] = traceback.format_exc().strip()
        print(f"❌ [账号] 执行失败: {exc}")
        return result


def build_notify(results: List[Dict[str, Any]]) -> str:
    success_count = sum(1 for item in results if item["success"])
    fail_count = len(results) - success_count

    content = f"""🍵 白雾茶任务结果

━━━━━━━━━━━━━━━━━━━━
🏁 总结：{success_count} 成功 / {fail_count} 失败
🕒 时间：{now_text()}
━━━━━━━━━━━━━━━━━━━━
"""

    for idx, res in enumerate(results, 1):
        icon = "✅" if res["success"] else "❌"

        content += f"""
🧩 账号 {idx}
👤 用户：{res["userMsg"]}
📝 签到：{res["signMsg"]}
💰 积分：{res["pointMsg"]}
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
                "userMsg": "-",
                "signMsg": "-",
                "pointMsg": "-",
                "error": traceback.format_exc().strip(),
            })

        if index < len(SERVERS):
            print("⏳ [间隔] 等待 2s 后处理下一个账号")
            sleep(2)

    success_count = sum(1 for item in results if item["success"])
    fail_count = len(results) - success_count

    print()
    print("╔" + "═" * 50 + "╗")
    print("║ 🏁 白雾茶任务执行完成                        ║")
    print(f"║ ✅ 成功: {success_count:<39}║")
    print(f"║ ❌ 失败: {fail_count:<39}║")
    print(f"║ 🕒 结束时间: {now_text():<32}║")
    print("╚" + "═" * 50 + "╝")

    send_pushplus("🍵 白雾茶任务完成", build_notify(results))


if __name__ == "__main__":
    main()
