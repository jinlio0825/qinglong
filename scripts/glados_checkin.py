
#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
GLaDOS (glados.rocks) 青龙面板签到脚本

接口分析结果（2026-09-08，直接来自 glados.rocks 前端 JS）：
  签到   : POST https://glados.rocks/api/user/checkin
           JSON body: {"token": "glados.rocks"}   # token = 当前主站域名
  状态   : GET  https://glados.rocks/api/user/status
  积分   : GET  https://glados.rocks/api/user/points

用法：
  python3 glados_checkin.py            # 执行签到
  python3 glados_checkin.py checkin    # 同上
  python3 glados_checkin.py status     # 只读模式：仅查询状态与积分，不签到

环境变量：
  GLADOS_COOKIE  必填，登录 Cookie
                 多账号用 & 分隔：cookie1&cookie2
  GLADOS_DOMAIN  可选，默认 glados.rocks（多主站域名脚本可改）
  PUSHPLUS_TOKEN 可选，推送结果到 PushPlus

通知：脚本会优先使用青龙内置通知（新版 QLAPI.notify / 旧版 notify.py 的 send），
     通知渠道跟随你在青龙系统设置里配置的“默认通知”（例如 wxpusher）。

青龙定时建议：每天 8:05 执行，cron: 5 8 * * *
"""

import base64
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation

BEIJING = timezone(timedelta(hours=8))


DEFAULT_DOMAIN = "glados.rocks"
UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/126.0.0.0 Safari/537.36"
)


def log(msg):
    print("[{}] {}".format(datetime.now().strftime("%Y-%m-%d %H:%M:%S"), msg), flush=True)


def get_domain():
    domain = (os.getenv("GLADOS_DOMAIN") or DEFAULT_DOMAIN).strip().lower()
    domain = re.sub(r"^https?://", "", domain).rstrip("/")
    return domain


def get_cookies():
    raw = (
        os.getenv("GLADOS_COOKIE")
        or os.getenv("GLaDOS_COOKIE")
        or os.getenv("GLADOS_COOKIES")
        or ""
    ).strip()
    if not raw:
        log("未配置 GLADOS_COOKIE，无法签到。")
        raise SystemExit(2)

    raw = raw.strip().strip("\"'")
    raw = re.sub(r"^Cookie\s*:\s*", "", raw, flags=re.I)
    raw = re.sub(r"\s+", " ", raw)  # 粘贴时可能带换行/多余空格
    accounts = [c.strip() for c in raw.split("&") if c.strip()]
    if not accounts:
        log("GLADOS_COOKIE 内容为空。")
        raise SystemExit(2)
    return accounts


def mask_email(email):
    if not email or "@" not in email:
        return email or ""
    name, _, host = email.partition("@")
    if len(name) <= 2:
        return name[0] + "***@" + host
    return name[:2] + "***@" + host


def cookie_expire_info(cookie):
    """尝试解码 koa:sess 里的 _expire，返回 (过期时间, 剩余天数) 或 None。"""
    m = re.search(r"(?:^|;\s*)koa:sess=([^;\s]+)", cookie)
    if not m:
        return None
    raw = m.group(1)
    try:
        raw = raw.replace("-", "+").replace("_", "/")
        raw += "=" * ((4 - len(raw) % 4) % 4)
        info = json.loads(base64.b64decode(raw).decode("utf-8"))
        expire_ms = info.get("_expire")
        if not expire_ms:
            return None
        expire_at = datetime.fromtimestamp(float(expire_ms) / 1000.0)
        days_left = (expire_at - datetime.now()).days
        return expire_at, days_left
    except Exception:
        return None


def request(method, path, cookie, payload=None, retries=3):
    """发起一次 /api 请求，返回 (http_status, text)。带 429/5xx 重试。"""
    domain = get_domain()
    # 前端 axios baseURL = "/api"，所以完整接口为 https://<domain>/api/user/...
    url = "https://{}/api{}".format(domain, path)
    headers = {
        "User-Agent": UA,
        "Accept": "application/json, text/plain, */*",
        "Referer": "https://{}/console/checkin".format(domain),
        "Origin": "https://{}".format(domain),
    }
    data = None
    if payload is not None:
        data = json.dumps(payload).encode("utf-8")
        headers["Content-Type"] = "application/json;charset=UTF-8"

    last_err = None
    for attempt in range(1, retries + 1):
        req = urllib.request.Request(url, data=data, headers=headers, method=method)
        req.add_unredirected_header("Cookie", cookie)
        try:
            with urllib.request.urlopen(req, timeout=25) as resp:
                return resp.status, resp.read().decode("utf-8", errors="replace")
        except urllib.error.HTTPError as e:
            try:
                body = e.read().decode("utf-8", errors="replace")
            except Exception:
                body = ""
            if e.code in (429, 500, 502, 503, 504) and attempt < retries:
                log("HTTP {}，{} 秒后重试（{}/{}）".format(e.code, 5 * attempt, attempt, retries))
                time.sleep(5 * attempt)
                continue
            return e.code, body
        except Exception as e:
            last_err = e
            if attempt < retries:
                log("网络异常：{}，5 秒后重试（{}/{}）".format(e, attempt, retries))
                time.sleep(5)
                continue
            raise RuntimeError("请求失败: {}".format(last_err))
    raise RuntimeError("请求失败: {}".format(last_err))


def parse_json(body):
    if not body:
        return None
    try:
        return json.loads(body)
    except ValueError:
        return None


def fetch_status(cookie):
    """GET /api/user/status：返回 (state, status_data, raw_text)"""
    http_code, text = request("GET", "/user/status", cookie)
    data = parse_json(text)
    if not isinstance(data, dict) or http_code != 200:
        return "parse_error", None, text
    code = data.get("code")
    if code == -2:
        return "login_expired", None, text
    if code == 0 and isinstance(data.get("data"), dict):
        return "ok", data.get("data") or {}, text
    return "failed", None, text


def ts_to_date(value):
    """兼容数字时间戳与 ISO 字符串，转成北京时间日期 YYYY-MM-DD。"""
    if value is None:
        return ""
    if isinstance(value, (int, float)):
        ts = float(value)
        if ts > 1e12:
            ts /= 1000.0
        try:
            return datetime.fromtimestamp(ts, BEIJING).date().isoformat()
        except (ValueError, OverflowError, OSError):
            return ""
    if isinstance(value, str):
        text = value.strip()
        if re.fullmatch(r"\d+", text):
            return ts_to_date(int(text))
        try:
            dt = datetime.fromisoformat(text.replace("Z", "+00:00"))
            if dt.tzinfo is not None:
                dt = dt.astimezone(BEIJING)
            return dt.strftime("%Y-%m-%d")
        except ValueError:
            return ""
    return ""


def ledger_status(history):
    """同日只要有签到扣分，优先告警，不用其他入账抵消。"""
    if not isinstance(history, list):
        return "pending", None
    today = datetime.now(BEIJING).date().isoformat()
    status, credit = "ready", None
    for item in history:
        if not isinstance(item, dict):
            status = "pending"
            continue
        label = str(item.get("business")).strip().lower()
        if label not in {"system:checkin", "checkin", "check_in", "check-in"}:
            continue
        day = ts_to_date(item.get("detail")) or ts_to_date(item.get("time"))
        if not day:
            status = "pending"
            continue
        if day != today:
            continue
        status = "pending"
        try:
            change = Decimal(str(item.get("change")))
        except InvalidOperation:
            continue
        if not change.is_finite():
            continue
        if change < 0:
            return "debit", item
        if change > 0:
            credit = item
    return ("credited", credit) if credit else (status, None)


def ledger_result(base, points, submitted=False):
    status, entry = ledger_status(points.get("history"))
    result = dict(base, points=points.get("points"), streak=points.get("streak"), already=False)
    if status == "debit":
        return dict(result, ok=False, type="debit", reason="今日签到流水有扣分，请核对账户，暂停重复提交")
    if status == "credited":
        return dict(result, ok=True, type="success" if submitted else "already",
                    already=not submitted, today_change=entry["change"], reason="今日签到正积分流水已确认")
    if submitted or status == "pending":
        return dict(result, ok=False, type="pending", reason="未确认签到入账，请先复查流水，不要重复提交")
    return dict(result, ok=True, type="ready")


def query_account(cookie):
    """只读模式：查询状态与积分，不调用签到接口。"""
    log("开始只读查询（不会签到）...")

    expire = cookie_expire_info(cookie)
    base = {
        "cookie_expire": expire[0].strftime("%Y-%m-%d %H:%M") if expire else None,
        "cookie_days_left": expire[1] if expire else None,
    }

    state, status_data, raw = fetch_status(cookie)
    if state == "login_expired":
        log("Cookie 已失效或未登录（code=-2），请在浏览器重新登录后更新 GLADOS_COOKIE。")
        return dict(base, ok=False, type="cookie_expired",
                    reason="Cookie 已失效/登录过期（code=-2），请重新获取 Cookie")
    if state != "ok":
        log("状态接口异常，跳过本次提交")
        return dict(base, ok=False, type="api_error", reason="状态接口异常")

    email = status_data.get("email") or ""
    email_masked = mask_email(email)
    left_days = status_data.get("leftDays") or status_data.get("left") or "-"
    plan = status_data.get("plan") or status_data.get("level") or "-"
    log("登录账号：{}，剩余：{} 天，套餐：{}".format(email_masked or "未知", left_days, plan))
    if expire and expire[1] is not None and 0 <= expire[1] <= 7:
        log("注意：Cookie 将于 {} 过期（剩余 {} 天），请提前更新。".format(
            expire[0].strftime("%Y-%m-%d %H:%M"), expire[1]))

    http_code, text = request("GET", "/user/points", cookie)
    points = parse_json(text)
    if http_code != 200 or not isinstance(points, dict) or points.get("code") != 0:
        log("积分接口异常：HTTP {}".format(http_code))
        return dict(base, ok=False, type="api_error", reason="积分接口异常",
                    email=email_masked, left_days=left_days)

    return ledger_result(dict(base, email=email_masked, left_days=left_days), points)


def do_checkin(cookie):
    result = query_account(cookie)
    if result.get("type") != "ready":
        return result
    # 写请求超时也可能已经受理，只复查流水，不自动重发。
    rejected = False
    try:
        http, text = request("POST", "/user/checkin", cookie, payload={"token": get_domain()}, retries=1)
        resp = parse_json(text)
        if isinstance(resp, dict) and http == 200 and resp.get("code") not in (None, 0):
            rejected = not re.search(r"already|repeat|已签到|重复", str(resp.get("message")), re.I)
    except RuntimeError:
        log("提交结果未知，改为只读核对")
    try:
        http, text = request("GET", "/user/points", cookie, retries=2)
        points = parse_json(text)
    except RuntimeError:
        points = None
    if not isinstance(points, dict) or http != 200 or points.get("code") != 0:
        return ledger_result(result, {}, submitted=True)
    checked = ledger_result(result, points, submitted=True)
    if rejected and checked["type"] == "pending":
        checked.update(type="checkin_failed", reason="签到被拒绝，未确认入账")
    return checked


def ql_notify(title, content):
    """优先使用青龙内置通知能力（通知渠道跟随青龙系统设置，例如 wxpusher）。"""
    # 新版青龙：QLAPI 模块/全局对象
    try:
        import QLAPI
    except Exception:
        QLAPI = None

    for label, notifier in (
        ("QLAPI.notify", getattr(QLAPI, "notify", None)),
        ("全局 QLAPI.notify", getattr(globals().get("QLAPI"), "notify", None)),
    ):
        if callable(notifier):
            try:
                notifier(title, content)
                log("已通过青龙 {} 发送通知".format(label))
                return True
            except Exception as e:
                log("青龙 {} 发送失败：{}".format(label, e))

    # 旧版青龙：脚本目录下自带的 notify.py / sendNotify.py
    for modname in ("notify", "sendNotify"):
        try:
            module = __import__(modname)
            if callable(getattr(module, "send", None)):
                module.send(title, content)
                log("已通过青龙 {}.send 发送通知".format(modname))
                return True
        except Exception as e:
            log("青龙 {} 不可用：{}".format(modname, e))

    log("未找到青龙通知模块（QLAPI / notify.py），无法使用面板默认通知。")
    return False


def build_report(mode, results):
    """把执行结果整理成 wxpusher / 青龙通知用的标题与正文。"""
    all_ok = all(r.get("ok") for r in results)
    if mode == "checkin":
        title = "GLaDOS 签到：成功" if all_ok else "GLaDOS 签到：有异常"
    else:
        title = "GLaDOS 状态查询：正常" if all_ok else "GLaDOS 状态查询：有异常"

    lines = []
    for index, result in enumerate(results, start=1):
        account = result.get("email") or "账号{}".format(index)
        lines.append("【{}】".format(account))

        rtype = result.get("type")
        if not result.get("ok") and not rtype:
            lines.append("结果：请求异常，待核实")
        elif rtype == "debit":
            lines.append("结果：⚠️ 签到扣分")
        elif rtype == "pending":
            lines.append("结果：⏳ 入账待确认")
        elif rtype == "cookie_expired":
            lines.append("结果：❌ Cookie 已失效")
            lines.append("Cookie 状态：❌ 已过期/登录失效")
        elif rtype == "checkin_failed":
            lines.append("结果：❌ 签到失败")
            lines.append("Cookie 状态：✔ 有效（登录正常）")
        elif rtype == "api_error":
            lines.append("结果：❌ 接口查询异常")
            lines.append("Cookie 状态：未知")
        elif result.get("already"):
            lines.append("结果：✔ 今日已签到")
            lines.append("Cookie 状态：✔ 有效")
        elif mode == "checkin":
            lines.append("结果：✅ 签到成功")
            lines.append("Cookie 状态：✔ 有效")
        else:
            lines.append("结果：✅ 查询正常")
            lines.append("Cookie 状态：✔ 有效")

        if result.get("today_change") is not None:
            lines.append("签到入账记录：{}".format(result["today_change"]))
        if result.get("points") is not None:
            lines.append("当前积分：{}".format(result["points"]))
        if result.get("streak") is not None:
            lines.append("连续签到：{}".format(result["streak"]))
        if result.get("left_days") is not None:
            lines.append("剩余天数：{}".format(result["left_days"]))

        note = result.get("reason") or result.get("message")
        if note:
            lines.append("说明：{}".format(note))

        expire = result.get("cookie_expire")
        if expire:
            lines.append("Cookie 有效期至：{}".format(expire))
            days_left = result.get("cookie_days_left")
            if days_left is not None and 0 <= days_left <= 7:
                lines.append("⚠️ Cookie 即将过期（剩余约 {} 天），请提前更新".format(days_left))

        lines.append("")

    return title, "\n".join(lines).strip()


def pushplus(title, content):
    """可选 PushPlus 兜底通知（青龙内一般用不到，仅便于本地测试）。"""
    token = os.getenv("PUSHPLUS_TOKEN") or os.getenv("PUSH_PLUS_TOKEN") or ""
    if not token:
        return False
    try:
        payload = json.dumps(
            {"token": token, "title": title, "content": content, "template": "txt"}
        ).encode("utf-8")
        req = urllib.request.Request(
            "https://www.pushplus.plus/send",
            data=payload,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=15) as resp:
            resp.read()
        log("PushPlus 推送成功")
        return True
    except Exception as e:
        log("PushPlus 推送失败（不影响签到）：{}".format(e))
        return False


def main():
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

    mode = "checkin"
    if len(sys.argv) > 1:
        mode = sys.argv[1].strip().lower()
    if mode not in ("checkin", "status"):
        print("用法：python3 glados_checkin.py [checkin|status]")
        raise SystemExit(2)

    accounts = get_cookies()
    domain = get_domain()
    log("目标主站：{}，共 {} 个账号".format(domain, len(accounts)))

    summary = []
    all_ok = True
    for index, cookie in enumerate(accounts, start=1):
        log("======== 账号 {}/{} ========".format(index, len(accounts)))
        try:
            res = query_account(cookie) if mode == "status" else do_checkin(cookie)
        except Exception as e:
            res = {"ok": False, "reason": "异常：{}".format(e)}
            log(str(e))

        if not res.get("ok"):
            all_ok = False
        summary.append(res)

    ok_count = sum(1 for r in summary if r.get("ok"))
    if mode == "status":
        log("只读查询完成：成功 {}/{}".format(ok_count, len(accounts)))
    else:
        log("签到执行完成：成功 {}/{}".format(ok_count, len(accounts)))
    for i, r in enumerate(summary, start=1):
        if r.get("ok"):
            if r.get("already"):
                log("账号 {}：今日已签到".format(i))
            else:
                log("账号 {}：成功".format(i))
        else:
            log("账号 {}：失败 - {}".format(i, r.get("reason") or "未知"))

    title, content = build_report(mode, summary)
    log("======== 通知内容 ========")
    for line in content.splitlines():
        log(line)
    log("==========================")
    sent = ql_notify(title, content)
    if not sent:
        sent = pushplus(title, content)
        if not sent:
            log("未发送外部通知：青龙内请确认系统设置已配置默认通知；本地测试可配置 PUSHPLUS_TOKEN。")

    raise SystemExit(0 if all_ok else 1)


if __name__ == "__main__":
    main()


