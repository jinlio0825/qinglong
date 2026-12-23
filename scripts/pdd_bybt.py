#!/usr/bin/env python3
# cron "23 8 * * *" pdd_bybt.py
# new Env('拼多多百亿补贴会员打卡');
"""PDD_BYBT_ACCOUNTS 每行一份 JSON。仅普通打卡，不抽奖。"""
import time

from _daily_activity import ActivityError, count, json_account, request, run

SITE = "https://m.pinduoduo.net"
BASE = SITE + "/proxy/api/api/brand-burberry/bybt_point/"


def today(root):
    sign = root.get("signIn") or root.get("sign_in")
    if not isinstance(sign, dict):
        raise ActivityError("未返回会员打卡模块")
    items = sign.get("sevenSignItemList", sign.get("seven_sign_item_list"))
    matches = [i for i in items if isinstance(i, dict) and
               (i.get("todayItem") is True or i.get("today_item") is True)] if isinstance(items, list) else []
    if len(matches) != 1:
        raise ActivityError("无法唯一定位今天的打卡档位")
    item = matches[0]
    points = count(root.get("point", root.get("userPoint")))
    days = count(sign.get("signInStatus", sign.get("sign_in_status")))
    print(f"会员积分 {points}，连续打卡 {days} 天")
    if any(item.get(k, False) not in (False, 0, "0", "false") for k in ("isDraw", "is_draw")):
        return "draw", points
    return str(item.get("status")), points


def checkin(session, line):
    account = json_account(line, ("uid", "cookie", "ua"))
    if count(account["uid"]) in ("未知", "0"):
        raise ActivityError("请检查 uid")
    for part in account["cookie"].split(";"):
        name, _, value = part.strip().partition("=")
        if name == "pdd_user_id" and value != account["uid"]:
            raise ActivityError("uid 与会员 Cookie 不匹配")
    headers = {"Origin": SITE, "Referer": SITE + "/tandy_vase.html?__rp_name=xbrand_points_landing",
               "Cookie": account["cookie"], "User-Agent": account["ua"], "p-mode": "1"}
    if account.get("anti_token"):
        headers["anti-token"] = json_account(line, ("anti_token",))["anti_token"]
    if any(not v.isascii() for v in headers.values()):
        raise ActivityError("请求头格式错误")
    session.headers.update(headers)

    def post(path, **payload):
        data = request(session, "POST", BASE + path, params={"pdduid": account["uid"]},
                       json=dict(payload, isPostRisk=True))
        errors = (data.get(k) for k in ("error_code", "errorCode"))
        if data.get("success") is not True or any(str(v) != "0" for v in errors if v is not None):
            raise ActivityError("会员接口未确认成功，请检查会话和活动资格")
        return data.get("result") or data.get("data") or {}

    def status():
        root = post("index", access_from="home")
        if not isinstance(root, dict):
            raise ActivityError("会员数据异常")
        return today(root)

    state, before = status()
    if state in ("1", "3"):
        print("今日已打卡")
        return
    if state in ("draw", "4"):
        print("抽奖日，已跳过" if state == "draw" else "今天暂不可打卡")
        return
    if state != "0":
        raise ActivityError("状态不明，未打卡")
    post("manual_sign", is_draw=False)
    time.sleep(1)
    try:
        state, after = status()
    except ActivityError:
        raise ActivityError("已提交，复查失败，请在会员页核实") from None
    if state not in ("1", "3"):
        raise ActivityError("已提交，尚未确认打卡")
    print("打卡已确认")
    if "未知" not in (before, after):
        print(f"查询期间积分变化 {int(after) - int(before):+d}")


if __name__ == "__main__":
    raise SystemExit(run("PDD_BYBT_ACCOUNTS", checkin))
