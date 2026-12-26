# -*- coding: utf-8 -*-
"""
任务名称
name: 中国联通 年终大促 50元话费券
定时规则
cron: 52 9 * * *

2026 年年终大促：每天 9:52 启动，等待 10:00 抢 200-50 元话费券。
账号复用环境变量 chinaUnicomCookie（与 china_unicom.py 相同），
本脚本独立实现活动接口，不修改也不依赖 china_unicom.py 的业务流程。
"""

import hashlib
import json
import os
import re
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from urllib.parse import quote

import requests


SCRIPT_VERSION = "v1.0.0"
SCRIPT_NAME = "中国联通 年终大促 50元话费券"
APP_VERSION = os.environ.get("UNICOM_APP_VERSION", "android@13.0201").strip() or "android@13.0201"


def mask_str(s):
    try:
        s = str(s)
        if len(s) == 11 and s.isdigit():
            return s[:3] + "****" + s[7:]
        if s.startswith("enc_"):
            return s
        if len(s) > 11:
            return s[:6] + "******" + s[-6:]
    except Exception:
        pass
    return s


def parse_recharge_session_overrides(raw):
    """解析年终大促场次覆盖，例如 S3=2026-12-29 10:00。"""
    overrides = {}
    for part in str(raw or "").split(","):
        if "=" not in part:
            continue
        sid, when = [x.strip() for x in part.split("=", 1)]
        if not sid or not when:
            continue
        for fmt in ("%Y-%m-%d %H:%M", "%Y/%m/%d %H:%M", "%Y-%m-%d %H:%M:%S"):
            try:
                overrides[sid] = datetime.strptime(when, fmt)
                break
            except ValueError:
                continue
    return overrides


RECHARGE_SESSION_OVERRIDES = parse_recharge_session_overrides(
    os.environ.get("UNICOM_RECHARGE_SESSION_OVERRIDES", "")
)
RECHARGE_SESSION_IDS = [
    x.strip() for x in os.environ.get("UNICOM_RECHARGE_SESSION_IDS", "").split(",") if x.strip()
]
RECHARGE_LEAD_SECONDS = max(0, int(os.environ.get("UNICOM_RECHARGE_LEAD_SECONDS", "120") or "120"))
RECHARGE_MAX_ATTEMPTS = max(1, int(os.environ.get("UNICOM_RECHARGE_MAX_ATTEMPTS", "25") or "25"))
RECHARGE_RETRY_SECONDS = max(0.0, float(os.environ.get("UNICOM_RECHARGE_RETRY_SECONDS", "0.15") or "0.15"))

RECHARGE_ACTIVITY_BASE = "https://activity.10010.com/activityRecharge2026"
RECHARGE_REFERER = "https://img.client.10010.com/26yearendactivity/index.html"
RECHARGE_H5_UA = (
    "Mozilla/5.0 (Linux; Android 10; MI 8 Build/QKQ1.190828.002; wv) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Version/4.0 Chrome/143.0.7499.146 "
    "Mobile Safari/537.36; unicom{version:"
    + APP_VERSION
    + ",desmobile:0};devicetype{deviceBrand:Xiaomi,deviceModel:MI 8}"
)

SIGN_COUPON_ACT_CODES = (
    "SHAKECLIENT_AC20220811152323,SHAKECLIENT_AC20231127165002,SIGNIN_AC20141230175502,"
    "SHAKECLIENT_AC20230322151845,SHAKECLIENT_AC20240806140724,SHAKECLIENT_AC20241119161231,"
    "SHAKECLIENT_AC20250226023238,SHAKECLIENT_AC20231128140323"
)
SIGN_COUPON_BAG_URL = (
    "https://m.client.10010.com/myPrizeForActivity/openServices/listWinningRecordsForDouble11"
)


def _load_login_module():
    """复用同目录 china_unicom.py 的账号登录能力，不修改原脚本。"""
    script_dir = os.path.dirname(os.path.abspath(__file__))
    if script_dir not in sys.path:
        sys.path.insert(0, script_dir)
    import china_unicom  # noqa: E402
    return china_unicom


class Recharge50Service:
    """独立实现 2026 年终大促 activityRecharge2026 抢券逻辑。"""

    def __init__(self, index, config_str, base_service):
        self.index = index
        self.valid = False
        self.notify_logs = []
        if base_service:
            self.session = base_service.session
            self.account_mobile = getattr(base_service, "account_mobile", "")
            self.mobile = getattr(base_service, "mobile", "")
            self.token_online = getattr(base_service, "token_online", "")
            self.appId = getattr(base_service, "appId", "")
            self.ecs_token = getattr(base_service, "ecs_token", "")
            self.uuid = getattr(base_service, "uuid", "")
            self._base = base_service
        else:
            self.session = requests.Session()
            self.session.verify = False
            self.account_mobile = ""
            self.mobile = ""
            self.token_online = ""
            self.appId = ""
            self.ecs_token = ""
            self.uuid = ""
            self._base = None

    def configure_proxy(self):
        if self._base:
            return self._base.configure_proxy()

    def ensure_login(self):
        if self._base:
            return self._base.ensure_login()
        return False

    def log(self, msg, notify=False):
        line = f"[{datetime.now().strftime('%H:%M:%S')}] 账号[{self.index}]{msg}"
        print(line)
        if notify:
            self.notify_logs.append(str(msg))

    @staticmethod
    def _session_timeout_fields():
        return {"connect": 2.5, "read": 4.0}

    @staticmethod
    def _recharge_cookie_header(session):
        parts = []
        for c in session.cookies:
            domain = (c.domain or "").lstrip(".").lower()
            if domain and not any(x in domain for x in ("10010", "chinaunicom", "unicom")):
                continue
            if c.value:
                parts.append(f"{c.name}={c.value}")
        return "; ".join(parts)

    def _cookie_header_for_url(self, url):
        """逐域名筛选 cookie，避免把联通其他域的 cookie 发给活动接口。"""
        try:
            host = re.sub(r"^https?://", "", str(url), flags=re.I).split("/", 1)[0].split(":", 1)[0].lower()
        except Exception:
            host = ""
        parts = []
        for c in self.session.cookies:
            domain = (c.domain or "").lstrip(".").lower()
            if domain and host and not (host == domain or host.endswith("." + domain)):
                continue
            if c.value:
                parts.append(f"{c.name}={c.value}")
        return "; ".join(parts)

    def _recharge_request(self, method, path_or_url, *, params=None, headers=None, data=None, timeout=5):
        """调用年终大促接口，直接复用中国联通 App H5 的 Cookie 鉴权。

        开抢瞬间绕过外层长重试：单次超时即交给上层快速重试，
        避免一个卡住的请求吃掉整个抢券窗口。
        """
        url = path_or_url if str(path_or_url).startswith("http") else (
            RECHARGE_ACTIVITY_BASE + str(path_or_url)
        )
        is_activity_url = url.startswith(RECHARGE_ACTIVITY_BASE)
        req_headers = {
            "Accept": "application/json, text/plain, */*",
            "Origin": "https://activity.10010.com" if is_activity_url else "https://m.client.10010.com",
            "Referer": (
                RECHARGE_REFERER
                if is_activity_url
                else "https://m.client.10010.com/myPrizeForActivity/tenth517/homePage?channel=nav"
            ),
            "User-Agent": RECHARGE_H5_UA,
            "X-Requested-With": "com.sinovatech.unicom.ui",
        }
        req_headers.update(headers or {})
        cookie_header = self._cookie_header_for_url(url)
        if cookie_header:
            req_headers["Cookie"] = cookie_header
        try:
            raw_session = getattr(self.session, "_session", None)
            target = raw_session if raw_session is not None else self.session
            res = target.request(
                method.upper(), url, params=params, headers=req_headers, data=data, timeout=timeout, verify=False
            )
            if res is None:
                return None
            if res.status_code in (401, 403):
                self.log(f"🚫 [年终大促] 登录态被拒绝: HTTP {res.status_code}")
                return None
            if res.status_code >= 400:
                self.log(f"⚠️ [年终大促] HTTP {res.status_code}: {url}")
                return None
            return res.json()
        except Exception as e:
            self.log(f"⚠️ [年终大促] 请求 {path_or_url} 异常: {e}")
            return None

    def _recharge_get_session_time(self, session_id):
        data = self._recharge_request("get", f"/task/getTime/{session_id}")
        if not isinstance(data, dict) or str(data.get("code")) != "0000":
            return None
        payload = data.get("data") or {}
        try:
            return float(payload.get("second"))
        except (TypeError, ValueError):
            return None

    def _recharge_build_session_candidates(self):
        """读取完整场次列表，供等待逻辑重新计算。"""
        basic = self._recharge_request("get", "/activity/getBaseicInfo")
        if not isinstance(basic, dict) or str(basic.get("code")) != "0000":
            return []
        data = basic.get("data") or {}
        sessions = data.get("sessions") or []
        session_tasks = data.get("sessionTasks") or []
        coupon_tasks = []
        for item in session_tasks:
            if str(item.get("sessionType")) == "coupon":
                coupon_tasks = item.get("tasks") or []
                break
        target_task = None
        for task in coupon_tasks:
            name = str(task.get("taskName") or "")
            if self._match_grab_amount(name, [50]) == 50:
                target_task = task
                break
        if not target_task:
            return []
        now = datetime.now()
        year = int(getattr(self, "_recharge_session_year", now.year))
        candidates = []
        for s in sessions:
            if str(s.get("sessionType")) != "coupon":
                continue
            sid = str(s.get("sessionId") or "")
            if not sid or (RECHARGE_SESSION_IDS and sid not in RECHARGE_SESSION_IDS):
                continue
            start_dt = RECHARGE_SESSION_OVERRIDES.get(sid)
            if start_dt is None:
                m_date = re.search(r"(\d{1,2})[./月](\d{1,2})", str(s.get("sessionDateStr") or ""))
                m_time = re.search(r"(\d{1,2})\s*[:：点时]\s*(\d{1,2})?", str(s.get("sessionTimeStr") or ""))
                if not m_date or not m_time:
                    continue
                try:
                    start_dt = datetime.strptime(
                        f"{year}-{int(m_date.group(1)):02d}-{int(m_date.group(2)):02d} "
                        f"{int(m_time.group(1)):02d}:{int(m_time.group(2) or 0):02d}",
                        "%Y-%m-%d %H:%M",
                    )
                except ValueError:
                    continue
            candidates.append({
                "sessionId": sid,
                "start": start_dt,
                "dateText": str(s.get("sessionDateStr") or ""),
                "timeText": str(s.get("sessionTimeStr") or ""),
                "task": target_task,
            })
        candidates.sort(key=lambda x: x["start"])
        return candidates

    def _recharge_get_flow(self, session_id, max_wait=2.0):
        end_at = time.time() + max(0.2, max_wait)
        while time.time() <= end_at:
            resp = self._recharge_request("get", "/task/flowManagement", params={"sessionId": session_id}, timeout=4)
            if isinstance(resp, dict) and str(resp.get("code")) == "0000":
                payload = resp.get("data") or {}
                url_list = payload.get("urlList") or []
                if url_list:
                    return {
                        "urlList": url_list,
                        "timeRandom": payload.get("timeRandom"),
                        "second": payload.get("second"),
                    }
            time.sleep(0.15)
        return None

    @staticmethod
    def _recharge_pick_flow_urls(flow, task_id):
        """从 flowManagement.urlList 中按 taskId 精确选出目标任务 URL。"""
        urls = []
        for item in (flow or {}).get("urlList") or []:
            if isinstance(item, dict):
                item_task_id = str(item.get("taskId") or "")
                item_url = item.get("url") or item.get("taskUrl") or ""
                if item_task_id and str(item_task_id) != str(task_id):
                    continue
                if item_url:
                    urls.append(str(item_url))
            elif item:
                urls.append(str(item))
        return urls

    def _recharge_build_submit_url(self, base_url, task_id, session_id):
        sep = "&" if "?" in str(base_url) else "?"
        return f"{base_url}{sep}taskId={quote(str(task_id))}&sessionId={quote(str(session_id))}"

    def _recharge_winning_record(self, uuid_value):
        """按页面逻辑查询结果：0000 成功，0102/9999/网络异常允许重试。"""
        for attempt in range(4):
            resp = self._recharge_request(
                "get", "/task/winningRecord", params={"uuid": uuid_value}, timeout=4
            )
            if isinstance(resp, dict):
                code = str(resp.get("code"))
                if code == "0000":
                    return True, resp
                if code in ("0105", "0108", "0110", "0101"):
                    return False, resp
                if code == "0009":
                    time.sleep(0.4)
                    continue
                if code not in ("0102", "9999", "0001"):
                    return False, resp
            if attempt < 3:
                time.sleep(0.5)
        return False, {"code": "RETRY_EXHAUSTED", "desc": "结果查询未返回最终状态"}

    def _recharge_candidate_alive(self, candidate, now=None):
        """未来场次一律保留，已开场只预检到开场后 30 分钟。"""
        now = now or datetime.now()
        start = candidate["start"]
        if start > now:
            return True
        return (now - start) <= timedelta(minutes=30)

    @staticmethod
    def _match_grab_amount(p_name, amounts=None):
        """精确匹配话费券面额，避免把 50 误匹配为 15/5 等项目。"""
        if amounts is None:
            amounts = [50]
        try:
            cand_list = [int(a) for a in amounts]
        except (TypeError, ValueError):
            return None
        text = str(p_name or "")
        for amount in cand_list:
            pattern = r"(?<![\d.])" + str(amount) + r"(?![\d.])"
            if not re.search(pattern, text):
                continue
            is_discount_only = True
            for m in re.finditer(pattern, text):
                tail = text[m.end():m.end() + 1]
                if tail in ("折", "％", "%"):
                    continue
                is_discount_only = False
                break
            if not is_discount_only:
                return amount
        return None

    def _fetch_coupon_bag(self):
        """拉取我的卡券奖品列表，失败返回 None。"""
        try:
            res = self._recharge_request(
                "post",
                SIGN_COUPON_BAG_URL,
                data={
                    "sysActiveStr": SIGN_COUPON_ACT_CODES,
                    "enMobile": "",
                    "otherFlag": "1",
                },
                headers={
                    "Referer": "https://m.client.10010.com/myPrizeForActivity/tenth517/homePage?channel=nav"
                },
                timeout=15,
            )
            if not isinstance(res, dict):
                return None
            code = str(res.get("code", ""))
            if code != "200":
                self.log(f"🔍 [券包] 查询未成功: code={code} {res.get('desc', '')}")
                return None
            data = res.get("data") or {}
            return data.get("winningRecords") or []
        except Exception as e:
            self.log(f"🔍 [券包] 查询异常: {e}")
            return None

    @staticmethod
    def _coupon_fingerprint(rec):
        return "|".join([
            str(rec.get("prizeRecordID", "") or ""),
            str(rec.get("prizeName", "") or ""),
            str(rec.get("winningTime", "") or ""),
            str(rec.get("prizeUseBeginTime", "") or ""),
        ])

    def _recharge_verify_coupon_baseline(self, baseline_fps):
        baseline_fps = set(baseline_fps or [])
        try:
            bag = self._fetch_coupon_bag()
            if bag is not None:
                for reward in bag:
                    if self._coupon_fingerprint(reward) in baseline_fps:
                        continue
                    reward_text = json.dumps(reward, ensure_ascii=False) if isinstance(reward, dict) else str(reward)
                    if self._match_grab_amount(reward_text, [50]) == 50 and "话费" in reward_text:
                        return True
        except Exception:
            pass
        return False

    def recharge50_task(self):
        """2026 年终大促 10 点场：只抢 200-50 话费券。"""
        if os.environ.get("UNICOM_RECHARGE_ENABLE", "1").strip().lower() in ("0", "false", "no", "off"):
            self.log("⏭️ [年终大促] 开关关闭，跳过 50 元券")
            return
        self.log("🎯 [年终大促] 目标: 话费券 50 元（充值满 200 元可用）")
        baseline_coupons = set()
        try:
            bag = self._fetch_coupon_bag()
            if bag is not None:
                baseline_coupons = set(self._coupon_fingerprint(r) for r in bag)
                self.log(f"📋 [到账核对] 抢券前卡券基线: {len(baseline_coupons)} 张券")
        except Exception as e:
            self.log(f"📋 [到账核对] 获取卡券基线失败(不阻断抢券): {e}")

        candidates = self._recharge_build_session_candidates()
        if not candidates:
            self.log("❌ [年终大促] 未解析到可用话费券场次")
            return
        target = None
        for cand in candidates:
            if not self._recharge_candidate_alive(cand):
                continue
            target = cand
            break
        if target is None:
            self.log("⏭️ [年终大促] 没有尚未结束的话费券场次，退出")
            return
        session_id = target["sessionId"]
        task_id = str(target["task"].get("taskId") or "")
        self.log(
            f"📅 [年终大促] 锁定场次 {session_id} "
            f"{target['start'].strftime('%Y-%m-%d %H:%M:%S')}，任务 {task_id}"
        )

        wait_seconds = (target["start"] - datetime.now()).total_seconds()
        if wait_seconds > 600:
            self.log(f"⏭️ [年终大促] 距离开抢 {wait_seconds:.1f}s（超过 10 分钟），先做预检后退出")
            precheck = self._recharge_request("get", "/task/seckillStockAndProgressBar/" + session_id, timeout=4)
            if isinstance(precheck, dict):
                self.log(f"🔎 [预检] {precheck.get('data') or precheck}")
            return

        server_remaining = self._recharge_get_session_time(session_id)
        server_start = time.time() + server_remaining if server_remaining is not None else None
        if server_remaining is not None:
            self.log(f"⏱️ [年终大促] 服务端倒计时: {server_remaining:.1f}s")
            target_start_ts = server_start
            if abs((target["start"] - datetime.now()).total_seconds() - server_remaining) > 180:
                target_start_ts = target["start"].timestamp()
        else:
            target_start_ts = target["start"].timestamp()

        lead = RECHARGE_LEAD_SECONDS if wait_seconds > RECHARGE_LEAD_SECONDS else 0
        start_fetch_at = target_start_ts - lead
        self.log(f"⏳ [年终大促] 等待抢券窗口（提前 {lead:.0f}s 获取抢券 URL）...")
        while time.time() < start_fetch_at:
            remain = start_fetch_at - time.time()
            if remain > 5:
                time.sleep(min(1.0, remain - 2))
            else:
                time.sleep(min(0.1, max(0.01, remain)))

        flow = None
        pre_flow = self._recharge_get_flow(session_id, max_wait=1.0)
        if pre_flow:
            flow = pre_flow
            self.log(
                f"🔗 [年终大促] 抢券 URL 已预热，已匹配目标任务入口 "
                f"{len(self._recharge_pick_flow_urls(flow, task_id))} 条"
            )
        else:
            wait_to_submit = target_start_ts - 1.5 - time.time()
            if wait_to_submit > 0:
                time.sleep(wait_to_submit)

        submit_urls = self._recharge_pick_flow_urls(flow, task_id)
        if not submit_urls:
            deadline = max(target_start_ts + 0.8, time.time() + 0.8)
            while time.time() <= deadline and not submit_urls:
                got = self._recharge_get_flow(session_id, max_wait=0.7)
                if got:
                    submit_urls = self._recharge_pick_flow_urls(got, task_id)
                    flow = got
                else:
                    time.sleep(0.08)
        if not submit_urls:
            self.log("❌ [年终大促] 未获取到抢券 URL（可能未开抢/已抢完/登录态失效）")
            return

        primary_url = submit_urls[0]
        if not primary_url:
            self.log("❌ [年终大促] 抢券 URL 为空")
            return
        self.log(f"🎯 [年终大促] 已锁定抢券入口，准备提交（{session_id}）")

        precise_wait = target_start_ts - time.time()
        while precise_wait > 0.02:
            time.sleep(min(0.02, max(0.002, precise_wait)))
            precise_wait = target_start_ts - time.time()

        max_attempts = RECHARGE_MAX_ATTEMPTS
        last_resp = None
        for attempt in range(1, max_attempts + 1):
            current_url = primary_url
            if attempt > 1 and submit_urls:
                current_url = submit_urls[(attempt - 1) % len(submit_urls)]
            submit_url = self._recharge_build_submit_url(current_url, task_id, session_id)
            resp = self._recharge_request("get", submit_url, timeout=4)
            last_resp = resp
            if isinstance(resp, dict):
                code = str(resp.get("code"))
                data = resp.get("data") if isinstance(resp.get("data"), dict) else {}
                uuid_value = data.get("uuid") or resp.get("uuid")
                if code == "0000" and uuid_value:
                    self.log(f"📝 [年终大促] 第{attempt}次提交成功，获得工单，查询最终结果...")
                    ok, result = self._recharge_winning_record(uuid_value)
                    if ok:
                        self.log("🎉🎉🎉 [抢券成功] 已抢到 50 元话费券（满 200 元可用）！", notify=True)
                        self.log("📌 请在 7 天内通过中国联通 APP-交费充值-手机-交话费，给本机充值 200 元使用。", notify=True)
                        return
                    result_code = str((result or {}).get("code"))
                    result_desc = (result or {}).get("desc") or (result or {}).get("message") or ""
                    self.log(f"📭 [年终大促] 结果未确认: {result_code} {result_desc}")
                    if result_code in ("0105", "0108", "0110", "0101"):
                        return
                elif code in ("0105", "0108", "0110", "0101"):
                    desc = resp.get("desc") or resp.get("message") or ""
                    self.log(f"📭 [年终大促] 提交被拒绝: {code} {desc}")
                    return
                elif code in ("0001",):
                    self.log("⚠️ [年终大促] 登录态失效，无法继续")
                    return
                else:
                    desc = resp.get("desc") or resp.get("message") or ""
                    self.log(f"🔥 [年终大促] 第{attempt}次提交返回 {code} {desc}，继续重试")
            else:
                self.log(f"🔥 [年终大促] 第{attempt}次提交无响应，继续重试")

            if attempt in (3, 8, 15, max_attempts):
                try:
                    if self._recharge_verify_coupon_baseline(baseline_coupons):
                        self.log("🎉 [到账核对] 券包发现新增话费券，判定已抢到！", notify=True)
                        return
                except Exception:
                    pass
            if attempt in (4, 12):
                refreshed = self._recharge_get_flow(session_id, max_wait=0.5)
                refreshed_urls = self._recharge_pick_flow_urls(refreshed, task_id)
                if refreshed_urls:
                    submit_urls = refreshed_urls
                    primary_url = refreshed_urls[0]
            if attempt < max_attempts:
                time.sleep(RECHARGE_RETRY_SECONDS)
        self.log(f"❌ [年终大促] {max_attempts} 次尝试均未确认抢到，最后返回: {last_resp}", notify=True)


def _notify(users):
    """复用同目录 notify.py 推送；没有推送模块时静默跳过。"""
    import importlib
    script_dir = os.path.dirname(os.path.abspath(__file__))
    if script_dir not in sys.path:
        sys.path.insert(0, script_dir)
    send = None
    for module_name in ("notify", "sendNotify"):
        try:
            send = getattr(importlib.import_module(module_name), "send")
            break
        except (ImportError, AttributeError):
            continue
    if send is None:
        return
    content = []
    for u in users:
        if u.notify_logs:
            phone = u.mobile or u.account_mobile
            phone_str = mask_str(phone) if phone else ""
            content.append(f"【账号{u.index}】{phone_str}")
            content.extend(u.notify_logs)
            content.append("")
    if content:
        try:
            send(f"{SCRIPT_NAME} {SCRIPT_VERSION}", "\n".join(content))
        except Exception as e:
            print(f"推送失败: {e}")


def main():
    print(f"[{datetime.now().strftime('%H:%M:%S')}] [Script Start] chinaUnicom Recharge50 {SCRIPT_VERSION}")
    cookies = os.environ.get("chinaUnicomCookie", "")
    if not cookies:
        print("[-] 未在环境变量 chinaUnicomCookie 中找到配置")
        sys.exit(1)
    accounts = [c.strip() for c in re.split(r"[&\n]", cookies) if c.strip()]
    print(f"[{datetime.now().strftime('%H:%M:%S')}] 发现 {len(accounts)} 个账号")

    base_mod = _load_login_module()
    users = []
    for idx, config in enumerate(accounts):
        base_service = None
        try:
            base_service = base_mod.UserService(idx + 1, config)
        except Exception as e:
            print(f"[-] 账号[{idx + 1}] 初始化登录组件失败: {e}")
        u = Recharge50Service(idx + 1, config, base_service)
        users.append(u)
        if u.appId:
            print(f"账号[{idx + 1}] 识别到 Token#AppId 模式")
        elif u.account_mobile:
            print(f"账号[{idx + 1}] 识别到纯手机号模式: {mask_str(u.account_mobile)}")

    def run_one(u):
        u.configure_proxy()
        if not u.ensure_login():
            u.log("登录流程失败，跳过 50 元券抢券")
            return
        try:
            u.recharge50_task()
        except Exception as e:
            u.log(f"年终大促 50 元券任务异常: {e}")

    print(f"🚀 [年终大促] 启动 {len(users)} 个账号并发等待 10 点场...")
    with ThreadPoolExecutor(max_workers=max(1, len(users))) as executor:
        futures = [executor.submit(run_one, u) for u in users]
        for future in futures:
            try:
                future.result()
            except Exception as e:
                print(f"[-] 年终大促线程异常: {e}")
    _notify(users)


if __name__ == "__main__":
    main()
