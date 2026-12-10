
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
from datetime import datetime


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


def mask_cookie(cookie):
    """日志里只显示 cookie 头尾，避免完整泄露。"""
    if len(cookie) <= 16:
        return "<已设置>"
    return cookie[:12] + "..." + cookie[-6:]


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
        "Cookie": cookie,
    }
    data = None
    if payload is not None:
        data = json.dumps(payload).encode("utf-8")
        headers["Content-Type"] = "application/json;charset=UTF-8"

    last_err = None
    for attempt in range(1, retries + 1):
        req = urllib.request.Request(url, data=data, headers=headers, method=method)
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
    if data is None:
        return "parse_error", None, text
    code = data.get("code")
    if code == -2:
        return "login_expired", None, text
    if code == 0:
        return "ok", data.get("data") or {}, text
    return "failed", None, text


def ts_to_date(value):
    """兼容数字时间戳与 ISO 字符串，转成本地日期 YYYY-MM-DD。"""
    if value is None:
        return ""
    if isinstance(value, (int, float)):
        ts = float(value)
        if ts > 1e12:
            ts /= 1000.0
        try:
            return time.strftime("%Y-%m-%d", time.localtime(ts))
        except (ValueError, OverflowError, OSError):
            return ""
    if isinstance(value, str):
        text = value.strip()
        if re.fullmatch(r"\d+", text):
            return ts_to_date(int(text))
        try:
            dt = datetime.fromisoformat(text.replace("Z", "+00:00"))
            if dt.tzinfo is not None:
                dt = dt.astimezone()
            return dt.strftime("%Y-%m-%d")
        except ValueError:
            return ""
    return ""


def find_today_checkin(history):
    """在 points 流水中找今天是否已有 checkin 记录。"""
    today = datetime.now().strftime("%Y-%m-%d")
    for item in history or []:
        business = str(item.get("business") or "")
        if "checkin" not in business.lower():
            continue
        # 服务端返回的 detail 就是 YYYY-MM-DD，优先用它判断；
        # 部分接口/历史版本可能没有 detail，再用 time 换算本地日期兜底。
        detail = str(item.get("detail") or "")
        if detail[:10] == today:
            return item
        if ts_to_date(item.get("time")) == today:
            return item
    return None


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
        log("状态接口异常：HTTP/body -> {}".format(raw[:300]))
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
    if points is None or points.get("code") != 0:
        log("积分接口异常：HTTP {} / body -> {}".format(http_code, (text or "")[:300]))
        return dict(base, ok=False, type="api_error", reason="积分接口异常",
                    email=email_masked, left_days=left_days)

    current = points.get("points")
    streak = points.get("streak")
    history = points.get("history") or []
    today_item = find_today_checkin(history)
    log("当前积分：{}，连续签到：{}".format(current, streak))
    if today_item:
        log("今天已签到：{}，变动 {}，签到后余额 {}。".format(
            today_item.get("business"),
            today_item.get("change"),
            today_item.get("balance"),
        ))
        return dict(base, ok=True, type="already", already=True, points=current,
                    streak=streak, email=email_masked, left_days=left_days,
                    today_change=today_item.get("change"))
    log("今天尚未签到，脚本可用 checkin 模式执行签到。")
    return dict(base, ok=True, type="ready", already=False, points=current,
                streak=streak, email=email_masked, left_days=left_days)


def do_checkin(cookie):
    """先做一次只读状态/积分确认，再调用签到接口。"""
    result = query_account(cookie)
    if not result.get("ok"):
        return result
    if result.get("already"):
        result["reason"] = "今日已签到，无需重复签到"
        result["type"] = "already"
        return result

    domain = get_domain()
    log("调用签到接口 POST /api/user/checkin ...")
    http_code, text = request(
        "POST",
        "/user/checkin",
        cookie,
        payload={"token": domain},
        retries=2,
    )
    resp = parse_json(text)
    if resp is None:
        log("签到接口返回非 JSON：HTTP {} / body -> {}".format(http_code, (text or "")[:400]))
        return dict(result, ok=False, type="checkin_failed", reason="签到接口返回异常")

    code = resp.get("code")
    message = str(resp.get("message") or "")
    log("接口响应 code={} message={}".format(code, message))

    if code == 0:
        log("签到成功！")
        msg = "签到成功"
    else:
        lowered = message.lower()
        if ("already" in lowered) or ("repeat" in lowered) or ("已签到" in message) or ("重复" in message):
            log("今日已签到（服务端返回）。")
            return dict(result, ok=True, type="already", already=True,
                        reason=message or "今日已签到（服务端返回）")
        log("签到失败。")
        return dict(result, ok=False, type="checkin_failed",
                    reason=message or ("code=" + str(code)))

    # 接口响应里的 points 是“本次获得的积分”，不是余额；
    # 重新读取 /user/points 拿实时积分，并确认流水里已出现今天的签到记录。
    reward = resp.get("points")
    points = reward
    streak = resp.get("streak")
    log("本次获得积分：{}".format(reward))
    try:
        _, points_text = request("GET", "/user/points", cookie, retries=2)
        points_data = parse_json(points_text)
        if points_data and points_data.get("code") == 0:
            points = points_data.get("points")
            streak = points_data.get("streak") or streak
            today_item = find_today_checkin(points_data.get("history") or [])
            log("签到后实时积分：{}，连续签到：{}".format(points, streak))
            if today_item:
                log("积分流水确认：{}（{}），变动 {}".format(
                    today_item.get("business"),
                    today_item.get("detail"),
                    today_item.get("change"),
                ))
    except Exception as e:
        log("刷新积分失败（不影响签到结果）：{}".format(e))
    return dict(result, ok=True, type="success", already=False,
                reward=reward, points=points, streak=streak,
                message=message or msg)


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
        if rtype == "cookie_expired":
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

        if result.get("reward") is not None:
            lines.append("获得积分：+{}".format(result["reward"]))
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
        log("======== 账号 {}/{} cookie={} ========".format(index, len(accounts), mask_cookie(cookie)))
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


