#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
任务名称
name: 小蚕霸王餐
定时规则
cron: 10 8 * * *

==================================
小蚕霸王餐
==================================
小蚕 App 每日自动任务脚本，多账号支持，功能:

  登录验证 → 每日签到抽奖 → 开宝箱
  → 元宝领取 + 元宝闪购兑换(可配抢购) → 挑战赛自动报名
  → 日常任务×20 (含看广告加抽奖次数) → 抽奖(lucky_times 驱动) + 额外抽奖×2
  → 大牌券抢兑(9:30 场, 照 JS 原版 BrandCardAuto 移植)
  → 红包雨(自动选场次/等待开场/报名/抢包/广告加奖)
  → 余额≥1元 自动提现到支付宝(默认关)
  → 汇总推送钉钉机器人(可配)

 token 过期自动检测并钉钉提醒。
 依赖: pip install curl_cffi (腾讯云 WAF 按 TLS 指纹拦截, 必须浏览器指纹)

---------- 青龙面板使用 ----------
脚本管理新建 xc.py，环境变量添加:
  XC_DATA   必填, 账号 JSON 数组(见下)
  其余变量选配, 不设走默认值

环境变量一览:
  XC_DATA           账号数据, JSON 数组:
                       [{"userId":"123456","teemo":"1234567","token":"eyJ...","userName":"昵称"}, ...]
                       userId = x-vayne, teemo = x-teemo(silk_id), token = x-sivir, 抓包请求头复制即可
                       可选字段: phone_middle = 手机号中间4位(风控校验用, 缺省跳过风控)
  XC_WALLET         true=余额≥1元自动提现支付宝, 默认 false 不提现
  XC_INTERVAL       请求间隔秒数, 默认 1.0 (太低可能触发风控)
  XC_BASE_URL       RPC 网关, 默认 https://gw.xiaocantech.com/rpc
  XC_UA             User-Agent, 默认 XC;Android;3.23.2;
  XC_VERSION        x-version, 默认 3.23.2.6
  XC_CLIENT_VERSION version 头, 默认 3.23.2
  XC_APP_SR         x-app-sr, 抓包为 16
  XC_CHANNEL        x-channel, 默认空(APP=机型如VIVO; 不填则服务端按 xiaocan 处理)
  XC_PHONE_MIDDLE   手机号中间4位(全局兜底, 账号字段优先)
  XC_BRAND_ENABLE   true=开大牌券抢兑, 默认 true
  XC_BRAND_TYPE     大牌券 type, 默认 99
  XC_BRAND_ATTEMPTS 大牌连发次数, 默认 5
  XC_BRAND_INTERVAL_MS 大牌连发间隔 ms, 默认 100
  XC_BRAND_BEFORE_MS 提前量 ms, 默认 300
  XC_BRAND_WAIT_MAX_MS 距开抢最大等待 ms, 默认 180000
  XC_DD_BOT_TOKEN   钉钉机器人 access_token, 不设不推送
  XC_DD_BOT_SECRET  钉钉机器人加签密钥 SEC 开头
  XC_YB_FLASH_IDS   元宝闪购要抢的 exchange_id, 逗号分隔按序尝试
                    (8:40~9:05 启动进入抢兑模式才生效; 日常流程只展示列表)
  XC_YB_NEW_LEVEL   元宝闪购等级筛选, 默认 3
  XC_YB_IS_PLUS     元宝闪购含 svip, 默认 true
  XC_RAIN_CLICK_NUM 红包雨抢包点击次数, 默认 19
  XC_RAIN_EVENT_ID  指定红包雨场次 id, 默认 0 自动选
  XC_FREE_REDPACK_ENABLE false=关闭免费开红包(合作活动), 默认开
  XC_FREE_LOTTERY_ENABLE false=关闭每日免费开红包抽奖(day_num次,领3/9阶梯红包), 默认开
  XC_PARTNER_INTERVAL 合作活动请求间隔秒(带随机抖动), 默认 3.0
  XC_RAIN_ENABLE    false=关闭红包雨, 默认开
  XC_RAIN_AD_ENABLE false=关闭红包雨广告加奖, 默认开
"""
import json
import os
import re
import time
import threading
import uuid
import base64
import hashlib
import hmac as hmac_mod
import random

# 网关启用腾讯云 WAF 的 TLS 指纹(JA3)校验, python requests 一律 403,
# 必须用 curl_cffi impersonate 浏览器指纹 (依赖: pip install curl_cffi)
try:
    from curl_cffi import requests as _curl_requests
    HTTP_IMPERSONATE = os.getenv("XC_IMPERSONATE", "chrome")
except ImportError:
    _curl_requests = None
    HTTP_IMPERSONATE = None
import requests

BASE_URL = os.getenv("XC_BASE_URL", "https://gw.xiaocantech.com/rpc")
UA = os.getenv("XC_UA", "XC;Android;3.23.2;")
X_VERSION = os.getenv("XC_VERSION", "3.23.2.6")
X_CLIENT_VERSION = os.getenv("XC_CLIENT_VERSION", "3.23.2")  # version 头（服务端路由用）
X_APP_SR = os.getenv("XC_APP_SR", "16")        # x-app-sr，抓包 3.23.2 = 16
APP_ID = int(os.getenv("XC_APP_ID", "16"))  # body app_id, 与 x-app-sr 一致(抓包16)
X_CHANNEL = os.getenv("XC_CHANNEL", "")      # x-channel, APP=机型(如VIVO); 留空则不发该头
# 合作活动 H5(WebView) 通道: 免费开红包等 (抓包 gwh + hzaiguojiang + app_id=10)
PARTNER_BASE_URL = os.getenv("XC_PARTNER_BASE_URL", "https://gwh.xiaocantech.com/rpc")
PARTNER_APP_SR = os.getenv("XC_PARTNER_APP_SR", "10")
PARTNER_APP_ID = int(os.getenv("XC_PARTNER_APP_ID", "10"))
PARTNER_INTERVAL = float(os.getenv("XC_PARTNER_INTERVAL", "3.0"))  # 合作活动不急, 单独较长间隔+抖动
PARTNER_UA = os.getenv("XC_PARTNER_UA",
    "Mozilla/5.0 (Linux; Android 16; PKR110 Build/AP3A.240617.008; wv) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Version/4.0 Chrome/138.0.7204.179 "
    "Mobile Safari/537.36 AgentWeb/5.0.8  UCBrowser/11.6.4.950  xcapp;3.23.2.6;Android")
CITY_CODE = 4501                      # 挑战赛城市码
DEFAULT_CITY = "330109"
RECOMMEND_ID = 12159598643

IS_WALLET = os.getenv("XC_WALLET", "false") != "false"
REQUEST_INTERVAL = float(os.getenv("XC_INTERVAL", "1.0"))

# 大牌券抢兑(JS 原版 BrandCardAuto 参数)
BRAND_ENABLE = os.getenv("XC_BRAND_ENABLE", "true").lower() != "false"
BRAND_TYPE = int(os.getenv("XC_BRAND_TYPE", "99"))
BRAND_ATTEMPTS = max(1, int(os.getenv("XC_BRAND_ATTEMPTS", "5")))
BRAND_INTERVAL_MS = max(0, int(os.getenv("XC_BRAND_INTERVAL_MS", "100")))
BRAND_BEFORE_MS = max(0, int(os.getenv("XC_BRAND_BEFORE_MS", "300")))
BRAND_WAIT_MAX_MS = int(os.getenv("XC_BRAND_WAIT_MAX_MS", "180000"))
BRAND_HOUR = 9            # 大牌券每天 09:30 开抢
BRAND_MIN = 30
YB_FLASH_HOUR = 9         # 元宝闪购每天 09:00 开抢
YB_FLASH_MIN = 0
YB_FLASH_BEFORE_MS = max(0, int(os.getenv("XC_YB_FLASH_BEFORE_MS", "300")))
YB_FLASH_WAIT_MAX_MS = int(os.getenv("XC_YB_FLASH_WAIT_MAX_MS", "180000"))
PHONE_MIDDLE_GLOBAL = os.getenv("XC_PHONE_MIDDLE", "")

# 钉钉机器人 (不设则不发)
DD_BOT_TOKEN = os.getenv("XC_DD_BOT_TOKEN", "")
DD_BOT_SECRET = os.getenv("XC_DD_BOT_SECRET", "")
SCRIPT_NAME = "小蚕霸王餐"

AD_SIGN_KEY = "lcjkbqadfrzsewxy"

NOTIFY = []          # 通知消息
SUCCESS = 0          # 成功账号数


def log(msg):
    try:
        print(msg)
    except UnicodeEncodeError:
        print(msg.encode("utf-8", "ignore").decode("utf-8", "ignore"))
    NOTIFY.append(msg)


def is_cookie_expired(resp):
    """token 失效判断: code=401 或消息含登录/凭证失效类关键词。"""
    status = (resp or {}).get("status") or {}
    code = status.get("code")
    if not status or code == 0:
        return False
    if code == 401:
        return True
    msg = status.get("msg") or status.get("message") or ""
    return bool(re.search(
        r"未登录|请.*登录|重新登录|需要.*登录"
        r"|(?:cookie|token|session|登录|凭证).*(?:失效|过期|无效)"
        r"|(?:失效|过期|无效).*(?:cookie|token|session|凭证)"
        r"|unauthori[sz]ed|unauthenticated|not[\s_-]*log(?:ged)?[\s_-]*in"
        r"|(?:cookie|token|session).*(?:expired|invalid)"
        r"|(?:expired|invalid).*(?:cookie|token|session)", msg, re.IGNORECASE))


def dingtalk_send(content):
    """钉钉机器人 text 消息 (加签模式)。未配置 token/secret 则跳过。"""
    if not (DD_BOT_TOKEN and DD_BOT_SECRET):
        return
    ts = str(round(time.time() * 1000))
    sign = base64.b64encode(
        hmac_mod.new(DD_BOT_SECRET.encode(), f"{ts}\n{DD_BOT_SECRET}".encode(), hashlib.sha256).digest()
    ).decode()
    try:
        r = requests.post(
            "https://oapi.dingtalk.com/robot/send",
            params={"access_token": DD_BOT_TOKEN, "timestamp": ts, "sign": sign},
            json={"msgtype": "text", "text": {"content": content}},
            timeout=10)
        d = r.json()
        if d.get("errcode") == 0:
            log("[INFO] 钉钉通知发送成功")
        else:
            log(f"[ERROR] 钉钉通知失败: {d}")
    except Exception as e:
        log(f"[ERROR] 钉钉通知异常: {e}")


def env_data():
    raw = os.getenv("XC_DATA", "")
    if not raw:
        for p in ("xc_data.json", "xcbwc_data.json", "accounts.json"):
            if os.path.exists(p):
                raw = open(p, encoding="utf-8").read()
                break
    if not raw:
        raise SystemExit("请设置环境变量 XC_DATA=[{userId,teemo,token,userName},...]")
    data = json.loads(raw)
    return data if isinstance(data, list) else [data]


def ad_sign(silk_id, bus_type, extra=""):
    """看广告/红包雨抽奖的签名: HMAC-SHA256(key, silk_id=..&timestamp=..&nonce=..&bus_type=..) → Base64"""
    ts = int(time.time())
    nonce = "".join(random.choice("abcdefghijklmnopqrstuvwxyz") for _ in range(6))
    if extra:
        msg = f"silk_id={silk_id}&{extra}&timestamp={ts}&nonce={nonce}"
    else:
        msg = f"silk_id={silk_id}&timestamp={ts}&nonce={nonce}&bus_type={bus_type}"
    mac = hmac_mod.new(AD_SIGN_KEY.encode(), msg.encode(), hashlib.sha256).digest()
    return base64.b64encode(mac).decode(), ts, nonce


class XiaocanUser:

    def __init__(self, acc, index):
        self.index = index
        self.userId = str(acc.get("userId", ""))
        self.teemo = str(acc.get("teemo") or acc.get("silk_id") or "")
        self.silk_id = int(self.teemo) if self.teemo.isdigit() else self.teemo
        self.token = acc.get("token") or acc.get("x-sivir") or ""
        self.userName = acc.get("userName") or self.userId
        self.city = str(acc.get("city") or DEFAULT_CITY)
        self.interval = REQUEST_INTERVAL    # 每账号独立间隔(抢兑时改这里, 不动全局)
        self.session_id = acc.get("sessionId") or str(uuid.uuid4())
        self.phone_middle = str(acc.get("phone_middle") or PHONE_MIDDLE_GLOBAL or "").strip()
        self.ck_status = True
        self.draw_status = True
        self.red_pack_rain_done = False
        self._interval_lock = None     # 抢兑时每账号独立的间隔控制
        self.headers = {
            "accept": "application/json, text/plain, */*",
            "user-agent": UA,
            "content-type": "application/json; charset=utf-8",
            "x-teemo": self.teemo,
            "x-annie": "XC",
            "x-version": X_VERSION,
            "version": X_CLIENT_VERSION,
            "x-vayne": self.userId,
            "x-sivir": self.token,
            "x-platform": "Android",
            "x-city": self.city,
            "x-session-id": self.session_id,
        }
        if X_APP_SR:
            self.headers["x-app-sr"] = X_APP_SR
        if X_CHANNEL:
            self.headers["x-channel"] = X_CHANNEL

    # ---------- RPC ----------
    @staticmethod
    def _sign_headers(silk_id, server, method):
        ts = str(int(time.time() * 1000))
        u = uuid.uuid4().hex
        sid = str(silk_id)
        nami = u[:4] + sid + u[4:20 - len(sid) - 4]
        ashe = hashlib.md5(
            (hashlib.md5(f"{server}.{method}".lower().encode()).hexdigest() + ts + nami).encode()
        ).hexdigest()
        return {"x-ashe": ashe, "x-garen": ts, "x-nami": nami}

    def rpc(self, server, method, body, no_delay=False):
        if isinstance(body, dict) and "app_id" not in body:
            body = {**body, "app_id": APP_ID}
        headers = {**self.headers, "servername": server, "methodname": method,
                   **self._sign_headers(self.teemo, server, method)}
        # TLS 指纹: 有 curl_cffi 用之(绕 WAF), 无则回落 requests(会被 403)
        send = _curl_requests.post if _curl_requests else requests.post
        kwargs = {"json": body, "headers": headers, "timeout": 20}
        if _curl_requests:
            kwargs["impersonate"] = HTTP_IMPERSONATE
        try:
            r = send(BASE_URL, **kwargs)
            if r.status_code != 200:
                log(f"[ERROR] {method}: HTTP {r.status_code}")
                return {}
            data = r.json()
            if is_cookie_expired(data) and not getattr(self, "_expired_notified", False):
                self._expired_notified = True
                self.ck_status = False
                name = self.userName or self.userId or f"账号{self.index}"
                msg = f"[{name}] Cookie 已过期，请重新登录更新 xcbwc_data"
                log(msg)
                dingtalk_send(f"{SCRIPT_NAME} Cookie 失效通知\n\n{msg}")
            return data
        except Exception as e:
            log(f"[ERROR] {method}: {e}")
            return {}
        finally:
            if not no_delay:
                time.sleep(self.interval)

    def yb_rpc(self, server, method, body, no_delay=False):
        """元宝社区通道: H5 头。"""
        if isinstance(body, dict) and "app_id" not in body:
            body = {**body, "app_id": APP_ID}
        headers = {**self.headers,
                   "origin": "https://gw.djtaoke.cn",
                   "referer": "https://gw.djtaoke.cn/",
                   "x-platform": "h5",
                   "x-version": X_VERSION,  # 原 3.18.3，跟随客户端版本
                   "servername": server,
                   "methodname": method,
                   **self._sign_headers(self.teemo, server, method)}
        try:
            send = _curl_requests.post if _curl_requests else requests.post
            kwargs = {"json": body, "headers": headers, "timeout": 20}
            if _curl_requests:
                kwargs["impersonate"] = HTTP_IMPERSONATE
            r = send(BASE_URL, **kwargs)
            data = r.json() if r.status_code == 200 else {}
            if is_cookie_expired(data) and not getattr(self, "_expired_notified", False):
                self._expired_notified = True
                self.ck_status = False
                name = self.userName or self.userId or f"账号{self.index}"
                msg = f"[{name}] Cookie 已过期，请重新登录更新 xcbwc_data"
                log(msg)
                dingtalk_send(f"{SCRIPT_NAME} Cookie 失效通知\n\n{msg}")
            return data
        except Exception as e:
            log(f"[ERROR] {method}: {e}")
            return {}
        finally:
            if not no_delay:
                time.sleep(self.interval)

    # ---------- 基础方法 ----------
    def GetUserInfo(self):
        d = self.rpc("Silkworm", "SilkwormService.GetClientUserInfo", {"silk_id": self.silk_id})
        if d.get("status", {}).get("code") != 0:
            self.ck_status = False
            log(f"[FAIL] 账号{self.index} token 失效: {d.get('status', {}).get('msg')}")
            return {}
        return d.get("user_info") or {}

    def GetPoint(self):
        d = self.rpc("ActivityTask", "ActivityTaskMobileService.UserTaskV2", {"silk_id": self.silk_id})
        return (d.get("data") or {}).get("point") or 0

    def GetRedPack(self):
        d = self.rpc("RedPackService", "RedPackService.GetAppRedPackList", {
            "silk_id": self.silk_id, "page_size": 1000, "page": 1})
        # 红包雨自动执行
        if os.getenv("XC_RAIN_ENABLE", "true") != "false":
            self.RedPackRainAuto()
        return len(d.get("unused_items") or [])

    def GetCard(self):
        d = self.rpc("SilkwormCard", "SilkwormCardService.GetUserCardList", {
            "silk_id": self.silk_id, "status": 0})
        return len(d.get("list") or [])

    def GetDailyTask(self, task_type):
        d = self.rpc("SilkwormLottery", "SilkwormLotteryMobile.AddLotteryTimes", {
            "silk_id": self.silk_id, "type": task_type})
        if (d.get("status") or {}).get("code") == 0:
            log(f"[任务] type={task_type} 完成, 抽奖次数+1")

    def OnAdViewed(self, bus_type):
        silk = int(self.teemo) if self.teemo.isdigit() else 0
        sign, ts, nonce = ad_sign(silk, bus_type)
        d = self.rpc("SilkwormLottery", "SilkwormLotteryMobile.OnAdViewed", {
            "silk_id": silk, "timestamp": ts, "nonce": nonce, "bus_type": bus_type, "sign": sign})
        if (d.get("status") or {}).get("code") == 0:
            log(f"[广告] bus_type={bus_type} 完成")

    def LotteryInfo(self):
        """转盘抽奖信息, lucky_times 是当前可用抽奖次数。"""
        d = self.rpc("SilkwormLottery", "SilkwormLotteryMobile.LotteryInfo", {"silk_id": self.silk_id})
        return d.get("lottery_info") or {}

    def Lottery(self):
        d = self.rpc("SilkwormLottery", "SilkwormLotteryMobile.Lottery", {
            "silk_id": self.silk_id, "prize_type": 1})
        prize = d.get("prize")
        if prize:
            log(f"[抽奖] {prize.get('name')}")
        else:
            st = d.get("status", {})
            if st.get("code") not in (0, None):
                log(f"[抽奖] {st.get('msg', st.get('code'))}")

    def ReceiveExtraLottery(self, step):
        d = self.rpc("SilkwormLottery", "SilkwormLotteryMobile.ReceiveExtraLottery", {
            "silk_id": self.silk_id, "step": step})
        prize = d.get("prize")
        if prize:
            log(f"[额外抽奖{step}] {prize.get('name')}")

    def OpenBox(self):
        d = self.rpc("ActivityTask", "ActivityTaskMobileService.OpenBox", {"silk_id": self.silk_id})
        prize = (d.get("prize") or {}).get("name") or (d.get("status") or {}).get("msg") or "无可领取奖励"
        log(f"[开宝箱] {prize}")

    def ListNormalPromotionsByUser(self):
        d = self.rpc("SilkwormChallenge", "ChallengeService.ListNormalPromotionsByUser", {
            "city_code": CITY_CODE, "silk_id": self.silk_id})
        return d.get("promotions") or []

    def CreateUserPromotion(self, promotion_id, name=""):
        d = self.rpc("SilkwormChallenge", "ChallengeService.CreateUserPromotion", {
            "city_code": CITY_CODE, "promotion_id": promotion_id, "silk_id": self.silk_id})
        st = d.get("status", {})
        label = name or f"id={promotion_id}"
        log(f"[挑战赛] 报名「{label}」: {'OK' if st.get('code') == 0 else st.get('msg', st.get('code'))}")

    def GetAgencyInfo(self):
        d = self.rpc("Silkworm", "SilkwormService.GetAgencyInfo", {"silk_id": self.silk_id})
        silk = (d.get("client_user") or {}).get("silk")
        return silk if silk is not None else 0

    def ClientWithdraw(self, silk):
        d = self.rpc("Silkworm", "SilkwormService.ClientWithdraw", {
            "silk_id": self.silk_id, "channel": 0, "silk": silk})
        cw_list = d.get("cw_list") or []
        got = (cw_list[0].get("silk") if cw_list else 0) or 0
        if (d.get("status") or {}).get("code") == 0:
            log(f"[提现] 成功! {got / 100} 元已到账支付宝")
        else:
            log(f"[提现] {(d.get('status') or {}).get('msg')}")

    def SignInLottery(self):
        d = self.rpc("SilkwormVip", "VipRightsService.SignInLottery", {"silk_id": self.silk_id})
        # score/price 在响应顶层(实测: data 层不存在, 旧代码读 data.score 恒为 0)
        if (d.get("status") or {}).get("code") == 0:
            score = (d.get("score") or 0) / 100
            prices = d.get("price") or []
            p0 = (prices[0] or {}).get("name") if prices and isinstance(prices[0], dict) else (prices[0] if prices else "")
            log(f"[签到] 成功! 奖 {score} 成长值" + (f" {p0}" if p0 else ""))
        else:
            st = d.get("status", {})
            log(f"[签到] {st.get('msg', st.get('code'))}")

    def BindInviter(self):
        self.rpc("InviteWord", "InviteWordService.BindInviter", {
            "inviter_silk_id": RECOMMEND_ID,
            "user_silk_id": self.silk_id,
        })

    def RiskPhoneCheck(self):
        """手机号中间四位风控校验(JS 原版 RiskPhoneCheck 移植)。

        签到/开宝箱前调用。phone_middle 缺省时跳过(JS 同行为)。
        """
        if not self.phone_middle:
            return
        if getattr(self, "_risk_checked", False):
            return
        d = self.rpc("Brs", "RiskCheckService.PhoneCheck", {
            "silk_id": self.silk_id, "number": self.phone_middle})
        self._risk_checked = bool(d and d.get("pass"))
        log(f"[风控] 手机中间四位校验: {'pass' if self._risk_checked else json.dumps(d.get('status') or d, ensure_ascii=False)[:80]}")

    # ---------- 元宝闪购 ----------
    def ListYbFlashSaleExchanges(self):
        new_level = int(os.getenv("XC_YB_NEW_LEVEL", "3"))
        is_plus = os.getenv("XC_YB_IS_PLUS", "true") != "false"
        d = self.yb_rpc("SilkwormCommunity", "SilkwormMobileCommunityService.ListFlashSaleExchanges", {
            "silk_id": self.silk_id, "is_plus": is_plus,
            "new_level": new_level, "user_id": int(self.userId) if self.userId.isdigit() else 0})
        items = []
        for group in ("vip", "svip"):
            for it in ((d.get("list") or {}).get(group) or []):
                it["yb_group"] = group
                items.append(it)
        items.sort(key=lambda x: (x.get("flash_sale_start_at") or 0, x.get("exchange_id") or 0))
        log(f"[元宝闪购] 列表 {len(items)} 项")
        for it in items[:12]:
            start = "-"
            if it.get("flash_sale_start_at"):
                try:
                    start = time.strftime("%m-%d %H:%M:%S", time.localtime(it["flash_sale_start_at"]))
                except OSError:
                    pass
            log(f"  闪购 {it.get('yb_group')} id={it.get('exchange_id')} {it.get('goods_name')} "
                f"价={it.get('community_silk')} left={it.get('flash_sale_stock', '?')} 开抢={start}")
        return items

    def ExchangeYbGoodsV2(self, exchange_id, no_delay=False):
        d = self.yb_rpc("SilkwormCommunity", "SilkwormMobileCommunityService.ExchangeGoodsV2", {
            "silk_id": self.silk_id, "exchange_id": int(exchange_id)}, no_delay=no_delay)
        st = d.get("status")
        log(f"[元宝兑换] id={exchange_id} 结果: {json.dumps(st, ensure_ascii=False)[:100] if st else d}")
        return d

    def CollectYbPoints(self):
        d = self.yb_rpc("ActivityTask", "ActivityTaskMobileService.UserTaskV2",
                        {"silk_id": self.silk_id, "user_id": int(self.userId) if self.userId.isdigit() else 0})
        data = d.get("data") or {}
        self._yb_balance_cache = data.get("yb_point")   # 供慢响应核验用
        log(f"[元宝] 余额 {data.get('yb_point', 0)} 待领取 {data.get('unreceived_points', 0)}")
        if data.get("unreceived_points"):
            d2 = self.yb_rpc("ActivityTask", "ActivityTaskMobileService.CollectPoints",
                             {"silk_id": self.silk_id,
                              "user_id": int(self.userId) if self.userId.isdigit() else 0})
            st = d2.get("status") or {}
            log(f"[元宝] 领取返回: {json.dumps(st, ensure_ascii=False)[:100]}")
            after = self.yb_rpc("ActivityTask", "ActivityTaskMobileService.UserTaskV2", {"silk_id": self.silk_id})
            log(f"[元宝] 领取后余额 {(after.get('data') or {}).get('yb_point', 0)}")
            self._yb_balance_cache = (after.get("data") or {}).get("yb_point")

    def YbFlashSale(self):
        self.CollectYbPoints()
        _flash_ids = os.getenv("XC_YB_FLASH_IDS") or os.getenv("XC_YB_GOODS_ID", "")
        ids = [int(x) for x in re.split(r"[,，\s]+", _flash_ids) if x.strip().isdigit()]
        items = self.ListYbFlashSaleExchanges()
        if not ids:
            log("[元宝闪购] 未配置 XC_YB_FLASH_IDS, 仅展示列表")
            return False
        # 日常流程只查询展示; 抢兑只在抢兑模式(YbFlashSaleGrab)进行
        log(f"[元宝闪购] 目标 {ids} 已配置, 抢兑请在 8:40~9:05 启动(cron), 日常模式不抢")
        return False

    def YbFlashSaleGrab(self):
        """元宝闪购抢兑主流程(8:40~9:05 由 main 进入):
        查列表 → 先查本周配额/元宝余额 → 按环境变量顺序逐档等待开抢。"""
        self.CollectYbPoints()
        _flash_ids = os.getenv("XC_YB_FLASH_IDS") or os.getenv("XC_YB_GOODS_ID", "")
        ids = [int(x) for x in re.split(r"[,，\s]+", _flash_ids) if x.strip().isdigit()]
        items = self.ListYbFlashSaleExchanges()
        if not ids:
            log("[元宝闪购] 未配置 XC_YB_FLASH_IDS, 仅展示列表不兑换")
            return False
        wait_max = YB_FLASH_WAIT_MAX_MS / 1000
        before = YB_FLASH_BEFORE_MS / 1000
        attempts = max(1, int(os.getenv("XC_YB_FLASH_ATTEMPTS", "10")))
        interval = float(os.getenv("XC_YB_FLASH_INTERVAL_MS", "100")) / 1000
        saved = self.interval
        self.interval = 0            # 抢兑窗口内零间隔(实例级), 结束恢复
        got = False
        for eid in ids:
            item = next((x for x in items if int(x.get("exchange_id") or 0) == eid), None)
            if not item:
                log(f"[闪购] id={eid} 不在列表中")
                continue
            # 先查后抢(小程序对齐): 本周已兑过 / 元宝不足 直接跳下一档, 不发无效请求
            if item.get("quota_limit_reach"):
                log(f"[闪购] id={eid} {item.get('goods_name')} 本周已兑过(配额满), 跳过")
                continue
            need = int(item.get("community_silk") or 0)
            if self._yb_balance_cache is not None and self._yb_balance_cache < need:
                log(f"[闪购] id={eid} 元宝不足({self._yb_balance_cache} < {need}), 跳过")
                continue
            start = item.get("flash_sale_start_at") or 0
            end = item.get("flash_sale_end_at") or 0
            now = time.time()
            if end and now > end:
                log(f"[闪购] id={eid} 已结束")
                continue
            delay = (start - now - before) if start else 0
            if delay > wait_max:
                # 统一策略: 超等待上限放弃本次, 绝不提前提交
                log(f"[闪购] id={eid} 距开抢 {int(delay)}s 超过最大等待 {int(wait_max)}s, 放弃本次")
                continue
            if delay > 0:
                log(f"[闪购] id={eid} 等待 {delay:.1f}s 后提交")
                time.sleep(delay)
            for att in range(1, attempts + 1):
                d = self.ExchangeYbGoodsV2(eid, no_delay=True)
                if (d.get("status") or {}).get("code") == 0:
                    log(f"[闪购] id={eid} 第{att}次提交成功!")
                    got = True
                    break
                code = (d.get("status") or {}).get("code")
                if code == 7:
                    log(f"[闪购] id={eid} 本周配额已满, 停止该档, 尝试下一档")
                    break
                if code == 24:
                    log(f"[闪购] id={eid} 今日已兑完, 停止该档, 尝试下一档")
                    break
                if att < attempts:
                    time.sleep(interval)
            if not got:
                # 慢响应兜底: 全部未确认成功时查一次实际到账再下结论
                self._verify_yb_exchange(eid, item)
        self.interval = saved
        return got

    def _verify_yb_exchange(self, eid, item):
        """连发全部未确认成功后, 查元宝余额变化判断是否慢响应成功。"""
        try:
            before = self._yb_balance_cache
        except AttributeError:
            before = None
        d = self.yb_rpc("ActivityTask", "ActivityTaskMobileService.UserTaskV2",
                        {"silk_id": self.silk_id,
                         "user_id": int(self.userId) if self.userId.isdigit() else 0})
        after = (d.get("data") or {}).get("yb_point")
        if before is not None and after is not None:
            need = int(item.get("community_silk") or 0)
            if after <= before - need:
                log(f"🎉 [闪购] id={eid} 慢响应核验: 元宝 {before}→{after}, 实际已兑换成功!")
                return
        log(f"[闪购] id={eid} 核验后确认未抢到 (元宝 {before} → {after})")

    # ---------- 红包雨 ----------
    def GetRedPackRainEventsByDate(self, date):
        d = self.rpc("SilkwormLottery", "SilkwormLotteryMobile.GetRedPackRainEventsByDate", {
            "silk_id": int(self.teemo) if self.teemo.isdigit() else 0,
            "city_code": int(self.city) if self.city.isdigit() else 0,
            "date": date})
        events = d.get("events") or []
        for e in events:
            t = "-"
            if e.get("time"):
                t = time.strftime("%H:%M:%S", time.localtime(e["time"]))
            log(f"[红包雨] 场次 id={e.get('event_id')} 时间={t} 状态={e.get('status')}")
        return events

    def GetRedPackRainHomeCurrentEventV2(self):
        return self.rpc("SilkwormLottery", "SilkwormLotteryMobile.GetRedPackRainHomeCurrentEvent", {
            "silk_id": int(self.teemo) if self.teemo.isdigit() else 0,
            "city_code": int(self.city) if self.city.isdigit() else 0})

    def GetRedPackRainEventInfoV2(self, event_id):
        return self.rpc("SilkwormLottery", "SilkwormLotteryMobile.GetRedPackRainEventInfo", {
            "silk_id": int(self.teemo) if self.teemo.isdigit() else 0,
            "event_id": int(event_id),
            "city_code": int(self.city) if self.city.isdigit() else 0})

    def JoinRedPackRainEventV2(self, event_id):
        d = self.rpc("SilkwormLottery", "SilkwormLotteryMobile.JoinRedPackRainEvent", {
            "silk_id": int(self.teemo) if self.teemo.isdigit() else 0,
            "event_id": int(event_id),
            "city_code": int(self.city) if self.city.isdigit() else 0})
        log(f"[红包雨] 报名 id={event_id} 返回: {json.dumps(d, ensure_ascii=False)[:120]}")
        return d

    def RedPackRainGrabNumV2(self, event_id, click_num):
        d = self.rpc("SilkwormLottery", "SilkwormLotteryMobile.RedPackRainGrabNum", {
            "silk_id": int(self.teemo) if self.teemo.isdigit() else 0,
            "event_id": int(event_id), "click_num": int(click_num)})
        item = (d.get("items") or [None])[0]
        log(f"[红包雨] 抢包: {item.get('name') + ':' + str(item.get('prize_value')) if item else json.dumps(d.get('status') or {}, ensure_ascii=False)[:80]}")
        return d

    def IsRedPackRainAdViewedV2(self):
        return self.rpc("SilkwormLottery", "SilkwormLotteryMobile.IsAdViewed", {
            "silk_id": int(self.teemo) if self.teemo.isdigit() else 0, "bus_type": 1})

    def OnRedPackRainAdViewedV2(self):
        silk = int(self.teemo) if self.teemo.isdigit() else 0
        sign, ts, nonce = ad_sign(silk, 1)
        return self.rpc("SilkwormLottery", "SilkwormLotteryMobile.OnAdViewed", {
            "silk_id": silk, "timestamp": ts, "nonce": nonce, "bus_type": 1, "sign": sign})

    def AdRedPackRainLotteryV2(self, click_num):
        silk = int(self.teemo) if self.teemo.isdigit() else 0
        sign, ts, nonce = ad_sign(silk, 1, extra=f"click_num={int(click_num)}")
        return self.rpc("SilkwormLottery", "SilkwormLotteryMobile.AdRedPackRainLottery", {
            "silk_id": silk, "click_num": int(click_num),
            "timestamp": ts, "nonce": nonce, "bus_type": 1, "sign": sign})

    def RedPackRainAdAuto(self, click_num):
        if os.getenv("XC_RAIN_AD_ENABLE", "true") == "false":
            return
        d0 = self.IsRedPackRainAdViewedV2()
        if d0.get("is_viewed") is True:
            log("[红包雨] 广告加奖已领取, 跳过")
            return
        d1 = self.OnRedPackRainAdViewedV2()
        if (d1.get("status") or {}).get("code") != 0:
            log("[红包雨] 广告确认失败")
            return
        d2 = self.AdRedPackRainLotteryV2(click_num)
        prize = d2.get("prize")
        if (d2.get("status") or {}).get("code") == 0:
            log(f"[红包雨] 广告加奖: {prize.get('name') if prize else '无奖品'}")
        else:
            log(f"[红包雨] 广告加奖失败: {json.dumps(d2.get('status') or {}, ensure_ascii=False)[:80]}")

    def RedPackRainAuto(self):
        click_num = int(os.getenv("XC_RAIN_CLICK_NUM", "19"))
        wait_max = float(os.getenv("XC_RAIN_WAIT_MAX_MS", "120000")) / 1000
        before = float(os.getenv("XC_RAIN_BEFORE_MS", "200")) / 1000
        join_after = float(os.getenv("XC_RAIN_JOIN_AFTER_MS", "300")) / 1000
        fixed_event = int(os.getenv("XC_RAIN_EVENT_ID", "0"))
        today = time.strftime("%Y-%m-%d")
        events = self.GetRedPackRainEventsByDate(today)
        now = time.time()
        ev = None
        if fixed_event:
            ev = next((e for e in events if int(e.get("event_id") or 0) == fixed_event), None)
        if not ev:
            ev = next((e for e in events if (e.get("time") or 0) <= now <= (e.get("end_time") or 0)
                       and int(e.get("status") or 0) != 3), None)
        if not ev:
            ev = next((e for e in events if (e.get("time") or 0) >= now
                       and int(e.get("status") or 0) != 3), None)
        if not ev:
            log("[红包雨] 今日无可参与场次")
            return
        start = (ev.get("time") or 0)
        end = (ev.get("end_time") or 0)
        if now > end:
            log(f"[红包雨] id={ev.get('event_id')} 已结束")
            return
        delay = start - now - before
        if delay > wait_max:
            log(f"[红包雨] id={ev.get('event_id')} 距开始 {int(delay)}s 超过最大等待, 跳过")
            return
        if delay > 0:
            log(f"[红包雨] id={ev.get('event_id')} 等待 {delay:.1f}s 后报名")
            time.sleep(max(delay, 0) + join_after)
        for poll in range(3):
            cur = self.GetRedPackRainHomeCurrentEventV2()
            ce = cur.get("current_event") or {}
            if int(ce.get("event_id") or 0) == int(ev.get("event_id") or 0):
                ev["status"] = ce.get("status", ev.get("status"))
                if int(ce.get("status") or 0) == 2:
                    break
            if poll < 2:
                time.sleep(0.5)
        if ev.get("status") and int(ev["status"]) != 2:
            log(f"[红包雨] 尚未开场 status={ev.get('status')}, 不提前报名")
            return
        info = self.GetRedPackRainEventInfoV2(ev.get("event_id"))
        ue = (info or {}).get("user_event") or {}
        if ue.get("joined_event") is True:
            log(f"[红包雨] 已参与, 奖品数 {len(ue.get('items') or [])}")
            self.red_pack_rain_done = True
            self.RedPackRainAdAuto(click_num)
            return
        d = self.JoinRedPackRainEventV2(ev.get("event_id"))
        joined = d.get("success") is True or ((d.get("status") or {}).get("code") == 0 and d.get("success") is not False)
        if not joined:
            info = self.GetRedPackRainEventInfoV2(ev.get("event_id"))
            ue = (info or {}).get("user_event") or {}
            if ue.get("joined_event") is True:
                log("[红包雨] 报名返回失败但服务端已记录, 继续抢包")
            else:
                log("[红包雨] 报名失败, 放弃")
                return
        self.RedPackRainGrabNumV2(ev.get("event_id"), click_num)
        self.red_pack_rain_done = True
        self.RedPackRainAdAuto(click_num)

    def GetActivityTaskStatusV2(self):
        return self.yb_rpc("ActivityTask", "ActivityTaskMobileService.UserTaskV2", {"silk_id": self.silk_id})

    # ---------- 大牌券(JS 原版 BrandCardAuto 移植) ----------
    def BrandCardRpc(self, method, body, no_delay=False):
        """大牌券专用通道(JS BrandCardRpc): APP 特征 + hzaiguojiang origin。"""
        headers = {**self.headers,
                   "origin": "https://gw.hzaiguojiang.com",
                   "referer": "https://gw.hzaiguojiang.com/",
                   "content-type": "application/json",
                   "servername": "SilkwormVip",
                   "methodname": method,
                   **self._sign_headers(self.teemo, "SilkwormVip", method)}
        try:
            send = _curl_requests.post if _curl_requests else requests.post
            kwargs = {"json": body, "headers": headers, "timeout": 20}
            if _curl_requests:
                kwargs["impersonate"] = HTTP_IMPERSONATE
            r = send(BASE_URL, **kwargs)
            return r.json() if r.status_code == 200 else {}
        except Exception as e:
            log(f"[ERROR] {method}: {e}")
            return {}
        finally:
            if not no_delay:
                time.sleep(self.interval)

    def partner_rpc(self, server, method, body, no_delay=False):
        """合作活动 H5(WebView) 专用通道: gwh + hzaiguojiang origin + app_id=10 + WebView UA。"""
        b = dict(body) if isinstance(body, dict) else body
        if isinstance(b, dict):
            b["app_id"] = PARTNER_APP_ID  # 强制 10, 覆盖主通道的 16
        headers = {**self.headers,
                   "origin": "https://gw.hzaiguojiang.com",
                   "referer": "https://gw.hzaiguojiang.com/",
                   "user-agent": PARTNER_UA,
                   "x-app-sr": PARTNER_APP_SR,
                   "x-requested-with": "com.realtech.xiaocan",
                   "content-type": "application/json",
                   "servername": server,
                   "methodname": method,
                   **self._sign_headers(self.teemo, server, method)}
        try:
            send = _curl_requests.post if _curl_requests else requests.post
            kwargs = {"json": b, "headers": headers, "timeout": 20}
            if _curl_requests:
                kwargs["impersonate"] = HTTP_IMPERSONATE
            r = send(PARTNER_BASE_URL, **kwargs)
            return r.json() if r.status_code == 200 else {}
        except Exception as e:
            log(f"[ERROR] {method}: {e}")
            return {}
        finally:
            if not no_delay:
                # 合作活动不急: 用较长间隔 + 随机抖动, 避免恒定节奏
                time.sleep(PARTNER_INTERVAL * (0.7 + 0.6 * random.random()))

    def LotterySendRedPack(self):
        """免费开红包(合作活动发红包): 抓包 code=0。有副作用, 默认不自动跑。"""
        try:
            d = self.partner_rpc("SilkwormMarketing",
                                 "PartnerPromotionService.LotterySendRedPack",
                                 {"silk_id": self.silk_id})
            st = d.get("status") or {}
            log(f"[免费开红包] code={st.get('code')} {st.get('msg','')}")
            return d
        except Exception as e:
            log(f"[免费开红包] 异常: {e}")
            return {}

    # ---------- 每日免费开红包抽奖(app_id=10 通道): day_num 次免费抽, 累计领阶梯红包 ----------
    def FreeLotteryInfo(self):
        """app_id=10 通道查免费抽奖信息: day_num=今日剩余免费次数。"""
        try:
            d = self.partner_rpc("SilkwormLottery", "SilkwormLotteryMobile.LotteryInfo",
                                 {"silk_id": self.silk_id})
            info = d.get("lottery_info") or {}
            return info
        except Exception as e:
            log(f"[免费抽奖信息] 异常: {e}")
            return {}

    def FreeLottery(self):
        """app_id=10 通道抽一次(prize_type=1)。"""
        try:
            d = self.partner_rpc("SilkwormLottery", "SilkwormLotteryMobile.Lottery",
                                 {"silk_id": self.silk_id, "prize_type": 1})
            return d
        except Exception as e:
            log(f"[免费抽奖] 异常: {e}")
            return {}

    def FreeLotteryProgress(self):
        try:
            d = self.partner_rpc("SilkwormLottery", "SilkwormLotteryMobile.GetLotteryProgress",
                                 {"silk_id": self.silk_id})
            return d.get("lottery_progress") or {}
        except Exception as e:
            log(f"[免费抽奖进度] 异常: {e}")
            return {}

    def FreeReceiveExtra(self, step):
        """app_id=10 通道领阶梯红包(step=1/2)。"""
        try:
            d = self.partner_rpc("SilkwormLottery", "SilkwormLotteryMobile.ReceiveExtraLottery",
                                 {"silk_id": self.silk_id, "step": step})
            prize = d.get("prize") or {}
            st = d.get("status") or {}
            if prize:
                log(f"[阶梯红包] 第{step}档领到 {prize.get('name')} (值{prize.get('prize_value')})")
            else:
                log(f"[阶梯红包] 第{step}档: {st.get('msg', st.get('code'))}")
            return d
        except Exception as e:
            log(f"[阶梯红包] 异常: {e}")
            return {}

    def HasExtraBrandCardPool(self):
        return self.BrandCardRpc("VipRightsService.HasExtraBrandCardPool", {"silk_id": self.silk_id})

    def ExtraBrandCardGrabTime(self):
        """新版大牌券抢券时间: {hasExtraPool, startTime, status}(主通道 rpc)。"""
        try:
            d = self.rpc("SilkwormVip", "VipRightsService.ExtraBrandCardGrabTime",
                         {"silk_id": self.silk_id})
            info = d.get("info") or d
            # 实际返回为顶层 snake_case: has_extra_pool / start_time
            has = info.get("has_extra_pool", info.get("hasExtraPool"))
            st = info.get("start_time", info.get("startTime"))
            log(f"[大牌] 额外券池={'有' if has else '无'}"
                + (f" 开抢 {time.strftime('%m-%d %H:%M:%S', time.localtime(st))}" if st else ""))
            return info
        except Exception as e:
            log(f"[大牌抢券时间] 异常: {e}")
            return {}

    def ExtraBrandCardPool(self):
        return self.BrandCardRpc("VipRightsService.ExtraBrandCardPool", {"silk_id": self.silk_id})

    def GrabExtraBrandCard(self, btype):
        d = self.BrandCardRpc("VipRightsService.GrabExtraBrandCard",
                              {"silk_id": self.silk_id, "type": int(btype)}, no_delay=True)
        card_id = ((d or {}).get("info") or {}).get("card_id")
        st = (d or {}).get("status") or {}
        log(f"[大牌] 抢券 type={btype} 返回: {json.dumps(st, ensure_ascii=False)[:120]}"
            + (f" card_id={card_id}" if card_id else ""))
        return d

    def GetServerTimeOffset(self):
        """服务器时钟偏差 ms(JS GetServerTimeOffset): 用响应 Date 头校准开抢等待。"""
        try:
            t0 = time.time()
            r = self.HasExtraBrandCardPool()
            t1 = time.time()
            # curl_cffi 响应头
            hd = getattr(r, "headers", None) if not isinstance(r, dict) else None
            date_str = ""
            if hd:
                date_str = hd.get("Date") or hd.get("date") or ""
            if not date_str:
                self.server_offset_ms = 0
                return 0
            from email.utils import parsedate_to_datetime
            server_ms = parsedate_to_datetime(date_str).timestamp() + (t1 - t0) / 2
            self.server_offset_ms = int((server_ms - t1) * 1000)
            log(f"[大牌] 服务器时钟偏差 {self.server_offset_ms}ms")
            return self.server_offset_ms
        except Exception:
            self.server_offset_ms = 0
            return 0

    def BrandCardAuto(self):
        """大牌券抢兑主流程(JS BrandCardAuto 逐行对照移植)。"""
        if not BRAND_ENABLE:
            log("[大牌] 未开启(XC_BRAND_ENABLE=false), 跳过")
            return False
        self.GetServerTimeOffset()
        a2 = self.HasExtraBrandCardPool()
        if a2 and a2.get("has") is False:
            log("[大牌] 没有额外券池, 跳过")
            return False
        a3 = self.ExtraBrandCardPool()
        a4 = (a3 or {}).get("info") or {}
        a5 = next((p for p in (a4.get("pools") or []) if int(p.get("type") or 0) == BRAND_TYPE), None)
        if not a5:
            log(f"[大牌] type={BRAND_TYPE} 未在券池中找到")
            return False
        if a4.get("today_grabbed") or a5.get("is_grabbed"):
            log(f"[大牌] type={BRAND_TYPE} 今日已领取, 跳过")
            return False
        start_ms = 1000 * (a5.get("start_time") or 0)
        now_ms = time.time() * 1000
        if a5.get("has_inventory") is False and (not start_ms or now_ms >= start_ms):
            log("[大牌] 暂无库存, 跳过")
            return False
        wait_ms = start_ms - now_ms - BRAND_BEFORE_MS - getattr(self, "server_offset_ms", 0)
        if wait_ms > BRAND_WAIT_MAX_MS:
            log(f"[大牌] 距开抢 {int(wait_ms / 1000)}s 超过最大等待 {BRAND_WAIT_MAX_MS // 1000}s, 放弃本次")
            return False
        # 预热(JS 原样): fire 2 发池查询, 不等返回 —— 覆盖等待期间的连接
        for _ in range(2):
            threading.Thread(target=self.ExtraBrandCardPool, daemon=True).start()
        if wait_ms > 0:
            log(f"[大牌] 等待 {wait_ms:.0f}ms 后抢券 (offset={getattr(self, 'server_offset_ms', 0)}ms)")
            time.sleep(wait_ms / 1000)
        saved = self.interval
        self.interval = 0            # 抢兑窗口内零间隔(实例级, 不动全局)
        try:
            # 连续发枪(JS .then() 模式): 发出→不等响应→睡 interval→下一包
            for i in range(1, BRAND_ATTEMPTS + 1):
                threading.Thread(target=self.GrabExtraBrandCard, args=(BRAND_TYPE,),
                                 daemon=True).start()
                if i < BRAND_ATTEMPTS and BRAND_INTERVAL_MS > 0:
                    time.sleep(BRAND_INTERVAL_MS / 1000)
            # JS 到此不等响应; APP 版以卡包核验为准, 等在途响应回来再查卡包
            time.sleep((BRAND_INTERVAL_MS + 800) / 1000)
        finally:
            self.interval = saved
        log(f"[大牌] 已连发 {BRAND_ATTEMPTS} 包 (间隔 {BRAND_INTERVAL_MS}ms), 不等待响应, 以卡包核验为准")
        return True

    def GetOwnedBrandCards(self):
        """已持有大牌券列表(卡包核验)。"""
        d = self.rpc("SilkwormCard", "SilkwormCardService.GetUserCardList", {
            "silk_id": self.silk_id, "status": 0, "offset": 0, "number": 1000,
            "card_types": [13, 3], "card_ids": None})
        cards = []
        for it in (d.get("list") or []):
            c = it.get("card") or {}
            if "大牌" in (c.get("name") or ""):
                cards.append(it)
        return cards


    # ---------- 小程序对齐：APP 同样可用的增强查询/活动 ----------
    def SignInInfo(self):
        """签到状态: 连续天数/今日是否已签/成长值节点(抓包确认 UserSignInDays+SignInNode)。"""
        try:
            d = self.rpc("SilkwormVip", "VipRightsService.UserSignInDays", {"silk_id": self.silk_id})
            days = d.get("days")
            signed = d.get("is_today_signed")
            if days is not None:
                log(f"[签到状态] 连续 {days} 天 | 今日{'已' if signed else '未'}签")
            n = self.rpc("SilkwormVip", "VipRightsService.SignInNode",
                         {"silk_id": self.silk_id, "need_status": True})
            nodes = n.get("nodes") or []
            nxt = next((x for x in nodes if not x.get("rewarded")), None)
            if nxt:
                log(f"[成长值] 下一节点 {nxt.get('days')}天 → +{nxt.get('value')} 成长值")
            return days, signed
        except Exception as e:
            log(f"[签到状态] 异常: {e}")
            return None, None

    def GetPointTaskAwardProgress(self):
        """任务进度里程碑(3/5/8 个任务各领 500 分)。"""
        try:
            d = self.rpc("ActivityTask", "ActivityTaskMobileService.GetPointTaskAwardProgress",
                         {"silk_id": self.silk_id})
            nodes = d.get("nodes") or []
            done = d.get("completed_count") or 0
            total = d.get("total_count") or 0
            avail = [n for n in nodes if n.get("available")]
            log(f"[任务里程碑] 已完成 {done}/{total}" + (f"，可领 {len(avail)} 个奖励" if avail else ""))
            return nodes
        except Exception as e:
            log(f"[任务里程碑] 异常: {e}")
            return []

    def GetUnreceivedPointRecords(self):
        """未领取积分明细(含即将过期)。"""
        try:
            d = self.rpc("ActivityTask", "ActivityTaskMobileService.GetUnReceivedPointRecords", {
                "silk_id": self.silk_id, "page": 1, "page_size": 5})
            point = d.get("point") or {}
            items = point.get("items") or []
            expiring = [i for i in items if i.get("will_expired")]
            if items:
                log(f"[未领积分] {len(items)} 条 共 {point.get('points')} 分"
                    + (f"，其中 {len(expiring)} 条即将过期" if expiring else ""))
            return items
        except Exception as e:
            log(f"[未领积分] 异常: {e}")
            return []

    def GetUpgradeTask(self):
        """成长值任务列表(看视频/下单/邀请等)。"""
        try:
            d = self.rpc("SilkwormVip", "SilkwormVipPoint.UpgradeTask",
                         {"silk_id": self.silk_id, "source": 2})
            tasks = d.get("tasks") or []
            if tasks:
                log(f"[成长值任务] {len(tasks)} 项")
                for t in tasks[:8]:
                    prog = t.get("progress") or {}
                    log(f"  {t.get('title')} +{t.get('score')}成长值 "
                        f"({prog.get('daily_completed_count')}/{prog.get('daily_limit')})")
            return tasks
        except Exception as e:
            log(f"[成长值任务] 异常: {e}")
            return []

    def GetYbPoint(self):
        data = self.GetActivityTaskStatusV2()
        return (data.get("data") or {}).get("yb_point") or 0

    def YbLotteryInfo(self):
        """元宝抽奖信息: 每日上限/单次消耗。"""
        try:
            d = self.rpc("ActivityTask", "ActivityTaskMobileService.YbLotteryInfo", {"silk_id": self.silk_id})
            info = d.get("lottery_info") or {}
            if info:
                log(f"[元宝抽奖] 每日上限 {info.get('daily_limit')} 次, 单次消耗 {info.get('cost')} 元宝")
            return info
        except Exception as e:
            log(f"[元宝抽奖信息] 异常: {e}")
            return {}

    def YbLottery(self):
        """元宝抽奖一次(消耗元宝)。"""
        try:
            d = self.rpc("ActivityTask", "ActivityTaskMobileService.YbLottery", {
                "silk_id": self.silk_id, "send_channel": 1})
            prizes = d.get("prizes") or []
            if prizes:
                log(f"[元宝抽奖] 获得 {len(prizes)} 个奖品")
            else:
                st = d.get("status") or {}
                log(f"[元宝抽奖] {st.get('msg', st.get('code'))}")
            return d
        except Exception as e:
            log(f"[元宝抽奖] 异常: {e}")
            return {}

    def TodayExchange(self):
        """今日可兑换商品(抓包确认)。"""
        try:
            ingot = self.GetYbPoint()
            d = self.rpc("SilkwormCommunity", "SilkwormMobileCommunityService.TodayExchange", {
                "silk_id": self.silk_id, "new_level": 4, "is_plus": True, "ingot": int(ingot)})
            goods = d.get("goods") or []
            if goods:
                log(f"[今日兑换] {len(goods)} 项")
                for g in goods:
                    log(f"  {g.get('goods_name')} 需 {g.get('ingot')} 元宝")
            return goods
        except Exception as e:
            log(f"[今日兑换] 异常: {e}")
            return []

    def GetUserTencentVipInfo(self):
        """腾讯 VIP 权益(含抢券节奏 grab_time/next_time)。"""
        try:
            d = self.rpc("SilkwormVip", "VipRightsService.UserTencentVipInfo", {"silk_id": self.silk_id})
            info = d.get("info") or {}
            if info:
                log(f"[腾讯VIP] 有额度={info.get('has_quota')} 可抢={info.get('available_count')} "
                    f"抢过={info.get('grab_time')} 有库存={info.get('has_inventory')}")
            return info
        except Exception as e:
            log(f"[腾讯VIP] 异常: {e}")
            return {}

    def GetBrandCardExpiredTime(self, card_type=1):
        """已持有大牌券的过期时间。"""
        try:
            d = self.rpc("SilkwormVip", "VipRightsService.GetBrandCardExpiredTime",
                         {"silk_id": self.silk_id, "type": int(card_type)})
            ts = d.get("expired_at")
            if ts:
                log(f"[大牌] type={card_type} 券过期时间: "
                    f"{time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(ts))}")
            return ts
        except Exception as e:
            log(f"[大牌过期时间] 异常: {e}")
            return None

    def ListProcessingUserPromotion(self):
        """查进行中的挑战(进度)。"""
        try:
            d = self.rpc("SilkwormChallenge", "ChallengeService.ListProcessingUserPromotion",
                         {"silk_id": self.silk_id})
            ups = d.get("user_promotions") or []
            for up in ups:
                p = up.get("promotion") or {}
                ut = up.get("user_task") or {}
                log(f"[挑战赛] 进行中: {p.get('name')} (已邀 {ut.get('current_number')})")
            return ups
        except Exception as e:
            log(f"[进行中挑战] 异常: {e}")
            return []

    def GetUserMaxRedPack(self):
        """当前可用红包(平台/美团/饿了么)最大值。"""
        try:
            d = self.rpc("RedPackService", "RedPackService.GetUserMaxRedPack", {"silk_id": self.silk_id})
            packs = d.get("platform_red_packs") or []
            mt = d.get("meituan_red_pack")
            ele = d.get("eleme_red_pack")
            log(f"[红包] 平台 {len(packs)} 个 | 美团{'有' if mt else '无'} 饿了么{'有' if ele else '无'}")
            return d
        except Exception as e:
            log(f"[最大红包] 异常: {e}")
            return {}


    # ---------- 小程序对齐：剩余接口 ----------
    def GetDailyTaskList(self):
        """拉日常任务列表(抓包: silk_id/user_id/city_code/platform)。注意与 GetDailyTask(加次数)不同。"""
        try:
            d = self.rpc("ActivityTask", "ActivityTaskMobileService.GetDailyTask", {
                "silk_id": self.silk_id,
                "city_code": int(self.city) if self.city.isdigit() else 0,
                "user_id": int(self.userId) if self.userId.isdigit() else 0,
                "platform": 3})
            lst = ((d.get("data") or {}).get("list")) or []
            if lst:
                log(f"[任务列表] 共 {len(lst)} 项")
                for t in lst[:20]:
                    limit = t.get("limit_num") or 0
                    done = t.get("completed_num") or 0
                    log(f"  id={t.get('id')} {t.get('brief_title') or t.get('title')} "
                        f"+{t.get('point')}分 {done}/{limit} platform={t.get('platform')}")
            return lst
        except Exception as e:
            log(f"[任务列表] 异常: {e}")
            return []

    def GetUserPointHistory(self, page=1, page_size=10):
        """积分/元宝流水。"""
        try:
            d = self.rpc("ActivityTask", "ActivityTaskMobileService.UserPointHistory", {
                "silk_id": self.silk_id, "page": page, "page_size": page_size,
                "type": 1, "action": 1})
            lst = ((d.get("data") or {}).get("list")) or []
            if lst:
                log(f"[流水] 最近 {len(lst)} 条")
                for it in lst[:10]:
                    log(f"  {it.get('time')} {it.get('title')} +{it.get('point')}")
            return lst
        except Exception as e:
            log(f"[流水] 异常: {e}")
            return []

    def TakeGift(self):
        """领渠道礼包(有副作用; 只定义, 主流程不自动调用)。"""
        try:
            d = self.rpc("MarketingAutomationChannel", "ChannelService.TakeGift", {"silk_id": self.silk_id})
            st = d.get("status") or {}
            log(f"[礼包] {'领取成功' if st.get('code') == 0 else st.get('msg', st.get('code'))}")
            return st.get("code") == 0
        except Exception as e:
            log(f"[礼包] 异常: {e}")
            return False

    def GetUserRedPackNum(self):
        d = self.rpc("RedPackService", "RedPackService.GetUserRedPackNum", {"silk_id": self.silk_id})
        return d.get("num") or 0

    def GetUserCardNumber(self):
        d = self.rpc("SilkwormCard", "SilkwormCardService.GetUserCardNumber",
                     {"silk_id": self.silk_id, "card_number_mode": 1})
        return d.get("can_use_number") or 0

    def GetLotteryProgress(self):
        """转盘抽奖进度(首档/二档宝箱)。"""
        try:
            d = self.rpc("SilkwormLottery", "SilkwormLotteryMobile.GetLotteryProgress",
                         {"silk_id": self.silk_id})
            p = d.get("lottery_progress") or {}
            if p:
                cnt = int(p.get("lottery_count") or 0)
                first_need = int(p.get("first_step_count") or 0)
                second_need = int(p.get("second_step_count") or 0)
                first_ok = (not p.get("has_got_first_step_prize")) and first_need > 0 and cnt >= first_need
                second_ok = (not p.get("has_got_second_step_prize")) and second_need > 0 and cnt >= second_need
                log(f"[抽奖进度] 首档 {cnt}/{first_need} {'可领' if first_ok else ('已领' if p.get('has_got_first_step_prize') else '未达标')} "
                    f"| 二档 {cnt}/{second_need} {'可领' if second_ok else ('已领' if p.get('has_got_second_step_prize') else '未达标')}")
            return p
        except Exception as e:
            log(f"[抽奖进度] 异常: {e}")
            return {}

    def ListExchangesV2(self, ingot=None):
        """元宝兑换列表(抓包参数: ingot/is_plus/new_level/filters/is_available/plus_only)。"""
        try:
            if ingot is None:
                ingot = self.GetYbPoint()
            d = self.rpc("SilkwormCommunity", "SilkwormMobileCommunityService.ListExchangesV2", {
                "silk_id": self.silk_id, "new_level": 4, "is_plus": True,
                "ingot": int(ingot), "filters": [], "is_available": False, "plus_only": False})
            lst = d.get("list") or []
            if lst:
                log(f"[元宝兑换] 列表 {len(lst)} 项")
                for it in lst[:12]:
                    log(f"  id={it.get('exchange_id')} {it.get('goods_name')} "
                        f"价={it.get('community_silk')} 库存={it.get('daily_stock')}")
            return lst
        except Exception as e:
            log(f"[元宝兑换] 异常: {e}")
            return []

    def BrandCardInfo(self):
        """大牌券持有状态(抓包: limited_type/include_card_summary/silk_id)。"""
        try:
            d = self.rpc("SilkwormVip", "VipRightsService.BrandCardInfo", {
                "silk_id": self.silk_id, "limited_type": 0, "include_card_summary": True})
            info = d.get("info") or {}
            pools = info.get("pools") or []
            if pools:
                log(f"[大牌] 持有状态: 今日已抢 {'是' if info.get('today_grabbed') else '否'}")
                for pp in pools:
                    log(f"  type={pp.get('type')} {pp.get('name')} 库存={pp.get('has_inventory')}")
            return info
        except Exception as e:
            log(f"[大牌持有] 异常: {e}")
            return {}


    # ---------- VIP 红包(开红包领饭票): 仅查询配置 ----------
    def VipPrizes(self):
        """查 VIP 红包配置: 当前积分/剩余次数/各档位(amount个/cost/vipLevel/inventory)。只读, 不开奖。"""
        try:
            d = self.rpc("SilkwormVip", "SilkwormVipMobile.VipPrizes", {"silk_id": self.silk_id})
            info = d.get("data") or d
            score = info.get("currentScore", info.get("current_score"))
            remain = info.get("remainingAmount", info.get("remaining_amount"))
            log(f"[VIP红包] 当前积分 {score} 剩余次数 {remain}")
            cfgs = info.get("redPackConfig") or info.get("red_pack_config") or []
            for i, c in enumerate(cfgs):
                daily = c.get("dailyRedPackVipConfig") or c.get("daily_red_pack_vip_config") or []
                for item in daily:
                    log(f"  档位{vip if (vip:=item.get('vipLevel', item.get('vip_level'))) else i} "
                        f"开{item.get('amount')}个红包 消耗{item.get('cost')} "
                        f"库存{item.get('inventory')} 倍数{item.get('multiplier')}")
            return info
        except Exception as e:
            log(f"[VIP红包] 异常: {e}")
            return {}


# ---------- 主流程 ----------
def run_account(u):
    info = u.GetUserInfo()
    if not u.ck_status:
        return False
    log(f"\n-------------账号{u.index}-------------")
    log(f"[INFO] 「{info.get('nickname', u.userName)}」登录成功!")

    u.RiskPhoneCheck()
    u.BindInviter()
    u.SignInLottery()
    try:
        u.SignInInfo()
    except Exception as e:
        log(f"[签到状态] 异常: {e}")
    u.OpenBox()
    # 领渠道礼包(小程序有此效益动作, APP 对齐); 8:40~9:05 抢兑窗口内跳过(会挤掉开抢等待)
    if not (BRAND_ENABLE and 520 <= time.localtime().tm_hour * 60 + time.localtime().tm_min <= 545):
        try:
            u.TakeGift()
        except Exception as e:
            log(f"[礼包] 异常: {e}")
    u.YbFlashSale()
    # 元宝抽奖: 任务存在且元宝够才抽(与小程序一致)
    try:
        yb_info = u.YbLotteryInfo()
        cost = int((yb_info or {}).get("cost") or 0)
        if cost and u.GetYbPoint() >= cost:
            u.YbLottery()
        elif not cost:
            pass  # 未取到消耗, 不盲抽
        else:
            log(f"[元宝抽奖] 元宝不足(需 {cost})")
    except Exception as e:
        log(f"[元宝抽奖] 异常: {e}")

    # 挑战赛: 先报进行中的进度, 再拉可报名列表, 只报列表里实际存在的
    try:
        u.ListProcessingUserPromotion()
    except Exception as e:
        log(f"[挑战赛] 进行中查询异常: {e}")
    try:
        promos = u.ListNormalPromotionsByUser()
        if not promos:
            log("[挑战赛] 当前无可报名的挑战")
        for p in promos:
            u.CreateUserPromotion(p.get("id"), p.get("name"))
    except Exception as e:
        log(f"[挑战赛] 异常: {e}")

    # 日常任务(次数加成): 先查 LotteryInfo 的 is_xxx 标志, 只发未完成的(与 mini 对齐,
    # 不再盲发 type 1~20)。type 与 is_xxx 对应关系见 xc_mini.py 同段注释。
    #   type=8 浏览霸王餐页 9 福利页 10 第三方广告 11 抖音商城 2 分享; type=3/5/6 不存在
    # 12/13 号位(看广告 bus_type=2/4)同样只在有未完成任务时发。
    li = u.LotteryInfo()
    TYPE_BY_FLAG = {
        "is_view_bwc_page": 8,
        "is_view_welfare_page": 9,
        "is_view_tp_ad": 10,
        "is_view_douyin_mall": 11,
        "if_shared": 2,
    }
    todo = [(flag, t) for flag, t in TYPE_BY_FLAG.items() if not li.get(flag)]
    if todo:
        for flag, t in todo:
            u.GetDailyTask(t)
        u.OnAdViewed(2)
        u.OnAdViewed(4)
        # 重新查, 让后面幸运抽奖拿到加次数后的 lucky_times
        li = u.LotteryInfo()
    else:
        log("[抽奖次数] 所有任务今日已完成")

    # 每日免费开红包抽奖(app_id=10 通道): 用 day_num(今日免费次数)把红包开完,
    # 累计 lottery_count 达到 3/9 次后领阶梯红包(饭票/现金红包)。不走幸运抽奖 lucky_times。
    if os.getenv("XC_FREE_LOTTERY_ENABLE", "true").lower() != "false":
        try:
            finfo = u.FreeLotteryInfo() or {}
            day_num = int(finfo.get("day_num") or 0)
            log(f"[免费开红包] 今日剩余 {day_num} 次")
            for _ in range(min(day_num, 20)):
                u.FreeLottery()
            prog = u.FreeLotteryProgress() or {}
            cnt = int(prog.get("lottery_count") or 0)
            log(f"[免费开红包] 累计抽奖 {cnt} 次")
            for step, need, got in (
                (1, prog.get("first_step_count"), prog.get("has_got_first_step_prize")),
                (2, prog.get("second_step_count"), prog.get("has_got_second_step_prize")),
            ):
                need_i = int(need or 0)
                if need_i > 0 and cnt >= need_i and not got:
                    u.FreeReceiveExtra(step)
                else:
                    log(f"[阶梯红包] 第{step}档跳过 (已抽 {cnt}/{need_i}, 已领={bool(got)})")
        except Exception as e:
            log(f"[免费开红包] 异常: {e}")

    # 幸运抽奖(另一套, lucky_times 驱动): 保留原逻辑
    try:
        li = u.LotteryInfo()
        lucky = int((li or {}).get("lucky_times") or 0)
        if lucky:
            log(f"[抽奖] 幸运次数 {lucky}, 开始抽奖")
            for _ in range(min(lucky, 6)):
                u.Lottery()
        else:
            log("[抽奖] 无幸运次数, 跳过")
    except Exception as e:
        log(f"[抽奖] 异常: {e}")

    # 提现 (≥1 元)
    if IS_WALLET:
        balance = u.GetAgencyInfo()
        log(f"[INFO] 当前余额: {(balance or 0) / 100}")
        if balance and balance >= 1:
            u.ClientWithdraw(balance)

    # 小程序对齐增强查询(纯查询/领奖, 失败不影响主流程)
    for fn_name, label in [
        ("GetPointTaskAwardProgress", "任务里程碑"),
        ("GetUnreceivedPointRecords", "待领积分"),
        ("GetUpgradeTask", "成长值任务"),
        ("TodayExchange", "今日兑换"),
        ("GetUserTencentVipInfo", "腾讯VIP"),
        ("ListProcessingUserPromotion", "进行中挑战"),
        ("GetUserMaxRedPack", "最大红包"),
        ("GetBrandCardExpiredTime", "大牌过期时间"),
        ("GetUserPointHistory", "积分流水"),
        ("VipPrizes", "VIP红包配置"),
    ]:
        try:
            getattr(u, fn_name)()
        except Exception as e:
            log(f"[{label}] 异常: {e}")

    # 免费开红包(合作活动 H5 通道, gwh+app_id=10): 开关默认开, 失败不影响主流程
    if os.getenv("XC_FREE_REDPACK_ENABLE", "true").lower() != "false":
        try:
            u.LotterySendRedPack()
        except Exception as e:
            log(f"[免费开红包] 异常: {e}")

    # 资产汇总 (红包雨在 GetRedPack 内自动触发)
    red_packs = u.GetRedPack()
    points = u.GetPoint()
    cards = u.GetCard()
    log(f"[汇总] 积分:{points} 红包:{red_packs} 卡票:{cards}")
    return True


def main():
    accounts = env_data()
    log(f"共 {len(accounts)} 个账号")

    # 抢兑模式判定(与 xc_mini 一致):
    #   8:40 ~ 9:05 启动 → 抢元宝闪购(先查配额/余额, 按 XC_YB_FLASH_IDS 顺序逐档)
    #   9:05 ~ 9:35 启动 → 抢大牌券
    now_lt = time.localtime()
    now_minutes = now_lt.tm_hour * 60 + now_lt.tm_min
    grab_mode = False
    grab_target = None
    if BRAND_ENABLE:
        if 520 <= now_minutes <= 545:
            grab_mode = True
            grab_target = "yb"
        elif 545 < now_minutes <= 575:
            grab_mode = True
            grab_target = "brand"
    if grab_mode and grab_target == "yb":
        goods = os.getenv("XC_YB_FLASH_IDS") or os.getenv("XC_YB_GOODS_ID", "")
        log(f"⏰ [抢兑模式] 目标: 元宝闪购 (开抢 {YB_FLASH_HOUR:02d}:{YB_FLASH_MIN:02d}, 商品 {goods})")
        ok = 0
        for i, acc in enumerate(accounts, 1):
            try:
                u = XiaocanUser(acc, i)
                info = u.GetUserInfo()
                if not u.ck_status:
                    continue
                log(f"\n-------------账号{u.index} [抢元宝闪购]-------------")
                log(f"[INFO] 「{info.get('nickname', u.userName)}」登录成功!")
                if u.YbFlashSaleGrab():
                    ok += 1
            except Exception as e:
                log(f"[账号{i}] 抢兑异常: {e}")
        log(f"\n共{len(accounts)}账号抢元宝闪购结束, 成功{ok}个")
        dingtalk_send(f"{SCRIPT_NAME} 元宝闪购抢兑结束\n\n" + "\n".join(NOTIFY))
        return
    if grab_mode and grab_target == "brand":
        log(f"⏰ [抢兑模式] 目标: 大牌券 (开抢 {BRAND_HOUR:02d}:{BRAND_MIN:02d})")
        ok = 0
        for i, acc in enumerate(accounts, 1):
            try:
                u = XiaocanUser(acc, i)
                info = u.GetUserInfo()
                if not u.ck_status:
                    continue
                log(f"\n-------------账号{u.index} [抢大牌]-------------")
                log(f"[INFO] 「{info.get('nickname', u.userName)}」登录成功!")
                if u.BrandCardAuto():
                    ok += 1
            except Exception as e:
                log(f"[账号{i}] 抢兑异常: {e}")
        log(f"\n共{len(accounts)}账号抢大牌结束, 成功{ok}个")
        dingtalk_send(f"{SCRIPT_NAME} 大牌券抢兑结束\n\n" + "\n".join(NOTIFY))
        return

    ok = 0
    for i, acc in enumerate(accounts, 1):
        try:
            u = XiaocanUser(acc, i)
            if run_account(u):
                ok += 1
        except Exception as e:
            log(f"[账号{i}] 异常: {e}")
    log(f"\n共{len(accounts)}账号, 成功{ok}个, 失败{len(accounts) - ok}个")
    # 汇总推送钉钉
    dingtalk_send(f"{SCRIPT_NAME} 运行结束\n\n" + "\n".join(NOTIFY))


if __name__ == "__main__":
    main()
