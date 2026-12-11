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


"""麦富迪会员小程序动态 code 版
name: 麦富迪
cron: 15 8 * * *

功能：
  1. 四端口本地服务获取微信 code
  2. /wechat/applet/authorizeV2 使用 code 换 memberId（appId/tenantId/wxAppid/groupId 头）
  3. 每日签到（/member/sign）
  4. 查询会员信息（queryByMemberId，MD5 签名）
  5. PushPlus 推送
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

import hashlib

APP_NAME = "麦富迪会员小程序"
APPID = "wx278a2ed79c5182f8"

SERVERS = [
    os.getenv("CODE_SERVER") or "127.0.0.1:8088",
]

PLUSPLUS_TOKEN = os.getenv("PLUSPLUS_TOKEN", "")
PROXY_API = os.getenv("PROXY_API", "")
PROXY_TYPE = os.getenv("PROXY_TYPE", "http").lower()

PROXY_RETRY_TIMES = 3
PROXY_VALIDATE_URL = "http://httpbin.org/ip"
PROXY_FETCH_INTERVAL = 3
ENABLE_DIRECT_FALLBACK = True
REQUEST_TIMEOUT = 30

LOG_NAME = "麦富迪"
LOG_ICON = "🐶"

API_BASE = "https://cdp.myfoodiepet.com"
APP_ID_HEADER = "6259662812989361028"
TENANT_ID = "00ae459e842642f78b9ab0d8e7c027b4"
SIGN_SALT = "XpL9q#dK2zRf$tMn"
CACHE_DIR = os.environ.get("CODE_CACHE_DIR", os.path.join(os.path.expanduser("~"), "Documents", "写代码"))

os.makedirs(CACHE_DIR, exist_ok=True)

COOKIE_FILE = os.path.join(CACHE_DIR, "mfdcookie.json")
USER_AGENT = (
    "Mozilla/5.0 (Linux; Android 12; M2012K11AC Build/SKQ1.220303.001; wv) AppleWebKit/537.36 (KHTML, like Gecko) "
    "Version/4.0 Chrome/134.0.6998.136 Mobile Safari/537.36 MicroMessenger/8.0.48.2580(0x28003036) MiniProgramEnv/android"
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


def safe_data(resp: Dict[str, Any]) -> Dict[str, Any]:
    """Safely extract 'data' from an API response, handling null/missing."""
    return resp.get("data") or {}


def log_title() -> None:
    print()
    print("╔" + "═" * 50 + "╗")
    print(f"║ {LOG_ICON} {LOG_NAME:<44}║")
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


def load_token_cache() -> Dict[str, Any]:
    try:
        if os.path.exists(COOKIE_FILE):
            with open(COOKIE_FILE, "r", encoding="utf-8") as f:
                return json.load(f)
    except Exception as exc:
        print(f"⚠️ [缓存] 读取失败: {exc}")
    return {}


def save_token_cache(cache: Dict[str, Any]) -> None:
    try:
        with open(COOKIE_FILE, "w", encoding="utf-8") as f:
            json.dump(cache, f, ensure_ascii=False, indent=2)
        print("✅ [缓存] Token保存成功")
    except Exception as exc:
        print(f"❌ [缓存] 保存失败: {exc}")



def md5_hex(text: str) -> str:
    return hashlib.md5(str(text).encode("utf-8")).hexdigest()


def member_signature(member_id: str) -> Dict[str, Any]:
    ts = int(time.time() * 1000)
    return {"memberId": member_id, "timestamp": ts, "signature": md5_hex(f"{member_id}{ts}{SIGN_SALT}")}


class AccountSession:
    """单个 code 服务地址的会话: memberId（userId 头）+ groupId"""

    def __init__(self, server: str):
        self.server = server
        self.member_id = ""
        self.phone = ""
        self.group_id = ""

    def get_headers(self, with_user: bool = True) -> Dict[str, str]:
        headers = {
            "User-Agent": USER_AGENT,
            "Referer": f"https://servicewechat.com/{APPID}/402/page-frame.html",
            "Accept": "application/json, text/plain, */*",
            "Content-Type": "application/json",
            "appId": APP_ID_HEADER,
            "tenantId": TENANT_ID,
            "wxAppid": APPID,
            "groupId": str(self.group_id) if self.group_id else "",
        }
        if with_user and self.member_id:
            headers["userId"] = self.member_id
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"
            headers["X-Token"] = self.token
        return headers

    def request(self, method: str, api_path: str, params: Dict[str, Any] | None = None,
                data: Dict[str, Any] | None = None, with_user: bool = True,
                proxies: Dict[str, str] | None = None) -> Dict[str, Any]:
        url = f"{API_BASE}{api_path if api_path.startswith('/') else '/' + api_path}"
        kwargs: Dict[str, Any] = {"headers": self.get_headers(with_user), "timeout": REQUEST_TIMEOUT}
        if proxies:
            kwargs["proxies"] = proxies
        if method.upper() == "GET":
            kwargs["params"] = {**(params or {}), "_": int(time.time() * 1000)}
        else:
            kwargs["params"] = {"_": int(time.time() * 1000)}
            kwargs["json"] = data or {}
        try:
            response = requests.request(method, url, **kwargs)
        except Exception:
            if not proxies or not ENABLE_DIRECT_FALLBACK:
                raise
            kwargs.pop("proxies", None)
            response = requests.request(method, url, **kwargs)
        try:
            result = response.json()
        except Exception:
            raise RuntimeError(f"HTTP {response.status_code}: {response.text[:200]}")
        if response.status_code != 200:
            raise RuntimeError(f"HTTP {response.status_code}: {json_preview(result, 200)}")
        if not result or (str(result.get("code")) != "0" and result.get("code") != 2):
            raise RuntimeError(result.get("msg") or result.get("message") or json_preview(result, 200))
        return result

    def set_cached_token(self) -> None:
        cache = load_token_cache()
        cache[self.server] = {"memberId": self.member_id, "groupId": self.group_id,
                              "phone": self.phone, "token": self.token,
                              "updateTime": datetime.now().isoformat()}
        save_token_cache(cache)

    def get_identity_info(self, proxies: Dict[str, str] | None) -> None:
        try:
            result = self.request("GET", f"/tnew/myfoodiepet-member/v1/member/identity/info/{APPID}",
                                  with_user=False, proxies=proxies)
            data = safe_data(result) or {}
            gid = data.get("groupId")
            if gid not in (None, ""):
                self.group_id = str(gid)
        except Exception as exc:
            print(f"⚠️ [身份] 获取身份配置失败: {exc}")

    def login(self, proxies: Dict[str, str] | None) -> None:
        # 优先使用注入的 MF_MYFOODIE_TOKEN（抓包获取，2026-12-09）
        injected = os.getenv("MF_MYFOODIE_TOKEN", "").strip()
        if injected:
            print("🔐 [登录] 使用 MF token（抓包注入）")
            self.token = injected
            self.member_id = "1406874"
            self.phone = "13291936290"
            self.set_cached_token()
            print(f"✅ [登录] MF token 就绪: memberId={mask(self.member_id)}")
            return
            result = self.request("POST", "/tnew/myfoodiepet-member/v1/member/queryByMemberId",
                                  data={"timestamp": int(time.time() * 1000)},
                                  with_user=True, proxies=proxies)
            data = safe_data(result) or {}
            if data.get("id"):
                self.member_id = str(data.get("id"))
                self.phone = str(data.get("phone") or "")
                self.set_cached_token()
                print(f"✅ [登录] 注入 token 有效: memberId={mask(self.member_id)}")
                return
            print("⚠️ [登录] 注入 token 已失效，走 code 流程")

        self.get_identity_info(proxies)
        code = get_code_with_retry(self.server)
        if not code:
            raise RuntimeError("code 服务未返回 code")

        print("🔐 [登录] 使用 code 换 memberId")
        result = self.request("GET", "/tnew/myfoodiepet-member/v1/wechat/applet/authorizeV2",
                              params={"code": code}, with_user=False, proxies=proxies)
        data = safe_data(result) or {}
        self.member_id = str(data.get("memberId") or "")
        self.phone = str(data.get("phone") or "")
        gid = data.get("groupId")
        if gid not in (None, ""):
            self.group_id = str(gid)
        if not self.member_id:
            raise RuntimeError(f"登录响应未返回 memberId: {json_preview(result, 200)}")
        self.set_cached_token()
        print(f"✅ [登录] 登录成功: memberId={mask(self.member_id)} phone={self.phone or '-'}")

    def ensure_login(self, proxies: Dict[str, str] | None) -> None:
        cached = load_token_cache().get(self.server) or {}
        if cached.get("memberId"):
            self.member_id = cached["memberId"]
            self.group_id = cached.get("groupId", "")
            self.phone = cached.get("phone", "")
            try:
                self.query_member(proxies)
                print("✅ [缓存] 使用缓存memberId")
                return
            except Exception:
                print("⚠️ [缓存] 缓存memberId失效，重新登录")
                self.member_id = ""
        self.login(proxies)

    def query_member(self, proxies: Dict[str, str] | None) -> Dict[str, Any]:
        result = self.request("POST", "/tnew/myfoodiepet-member/v1/member/queryByMemberId",
                              data=member_signature(self.member_id), proxies=proxies)
        return safe_data(result) or {}

    def member_info(self, proxies: Dict[str, str] | None) -> str:
        try:
            data = self.query_member(proxies)
            name = data.get("nickName") or data.get("nickname") or data.get("memberName") or data.get("name") or "未知"
            point = data.get("availablePoint")
            if point is None:
                point = data.get("point") if data.get("point") is not None else data.get("points")
            if point is None:
                point = data.get("integral") if data.get("integral") is not None else "未知"
            print(f"👤 [会员] {name} 积分={point}")
            return f"{name} 积分={point}"
        except Exception as exc:
            print(f"⚠️ [会员] 查询会员信息失败: {exc}")
            return "-"

    def sign(self, proxies: Dict[str, str] | None) -> str:
        result = self.request("POST", "/tnew/myfoodiepet-member/v1/member/sign",
                              data={"memberId": self.member_id}, proxies=proxies)
        msg = (result.get("msg") or result.get("message") or "ok")
        if __import__("re").search(r"已签|签到过|重复|already", str(msg), __import__("re").IGNORECASE):
            print(f"✅ [签到] 今日已签到（{msg}）")
            return f"今日已签到（{msg}）"
        print(f"✅ [签到] 签到成功: {msg}")
        return "签到成功"

    def run_flow(self, proxies: Dict[str, str] | None) -> Dict[str, Any]:
        member_msg = self.member_info(proxies)
        sign_msg = self.sign(proxies)
        return {"signMsg": sign_msg, "memberMsg": member_msg}


EMPTY_RESULT = {
    "server": "-",
    "success": False,
    "proxyStatus": "未使用代理",
    "proxyIp": "-",
    "token": "-",
    "signMsg": "-",
    "memberMsg": "-",
    "error": "",
}


def run_account(index: int, total: int, server: str) -> Dict[str, Any]:
    result = dict(EMPTY_RESULT)
    result["server"] = server

    log_account_header(index, total, server)

    proxies, proxy_ip = get_valid_proxy(server)
    result["proxyStatus"] = "使用专属代理" if proxies else "使用直连"
    result["proxyIp"] = proxy_ip or "-"

    sleep(PROXY_FETCH_INTERVAL)

    delay = random.randint(2, 6)
    print(f"⏳ [延迟] 启动延迟 {delay}s")
    sleep(delay)

    session = AccountSession(server)

    try:
        session.ensure_login(proxies)
        result["token"] = mask(session.member_id)
        flow = session.run_flow(proxies)
        result["signMsg"] = flow["signMsg"]
        result["memberMsg"] = flow["memberMsg"]
        result["success"] = "签到成功" in result["signMsg"] or "已签到" in result["signMsg"]
        return result

    except Exception as exc:
        result["error"] = traceback.format_exc().strip()
        print(f"❌ [账号] 执行失败: {exc}")
        return result
def build_notify(results: List[Dict[str, Any]]) -> str:
    success_count = sum(1 for item in results if item["success"])
    fail_count = len(results) - success_count

    content = f"""🐶 麦富迪四账号任务结果

━━━━━━━━━━━━━━━━━━━━
🏁 总结：{success_count} 成功 / {fail_count} 失败
🕒 时间：{now_text()}
━━━━━━━━━━━━━━━━━━━━
"""

    for idx, res in enumerate(results, 1):
        icon = "✅" if res["success"] else "❌"

        content += f"""
🧩 账号 {idx}
🌍 来源：{res["server"]}
🌐 代理：{res["proxyStatus"]}
📡 出口IP：{res["proxyIp"]}
🆔 MemberID：{res["token"]}
📝 签到：{res["signMsg"]}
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
            results.append({**EMPTY_RESULT, "server": server, "error": traceback.format_exc().strip()})

        if index < len(SERVERS):
            print("⏳ [间隔] 等待 2s 后处理下一个账号")
            sleep(2)

    success_count = sum(1 for item in results if item["success"])
    fail_count = len(results) - success_count

    print()
    print("╔" + "═" * 50 + "╗")
    print(f"║ 🏁 麦富迪任务执行完成          ║")
    print(f"║ ✅ 成功: {success_count:<39}║")
    print(f"║ ❌ 失败: {fail_count:<39}║")
    print(f"║ 🕒 结束时间: {now_text():<32}║")
    print("╚" + "═" * 50 + "╝")

    send_pushplus(f"{LOG_ICON} {LOG_NAME}四账号任务完成", build_notify(results))


if __name__ == "__main__":
    main()
