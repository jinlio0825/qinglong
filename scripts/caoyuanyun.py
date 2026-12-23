#!/usr/bin/env python3
# cron "37 8 * * *" caoyuanyun.py
# new Env('草原云每日签到');
"""草原云签到与金币查询。CYY_NATIVE_TOKEN 每行一个原生登录令牌。"""

import os
import secrets
import time

from _daily_activity import ActivityError, count, flag, request, run


BASE = "https://cyy.nmgcyy.com.cn"
CHECKIN = BASE + "/tenmacheckin_referral/Api"


def api(session, method, url, **kwargs):
    body = request(session, method, url, **kwargs)
    if str(body.get("code")) not in ("0", "200"):
        raise ActivityError("请求未获确认，请检查原生令牌及签到活动编号")
    return body.get("data")


def signed(session, activity):
    data = api(session, "GET", CHECKIN + "/checkinStatus", params={"activity_id": activity})
    if not isinstance(data, dict):
        raise ActivityError("签到状态缺失")
    return flag(data.get("signed"))


def show_balance(session):
    try:
        rows = api(session, "GET", BASE + "/tenma01yyzj_rgzro/Coin/memberCoin")
    except ActivityError as error:
        print(f"金币查询失败：{error}")
        return
    if isinstance(rows, list):
        for row in rows:
            if isinstance(row, dict) and row.get("type") == "now_coin":
                print(f"当前金币 {count(row.get('num'))}")
                return
    print("当前金币未知")


def checkin(session, token):
    activity = os.getenv("CYY_CHECKIN_ACTIVITY_ID", "1").strip()
    if not activity.isascii() or not activity.isdecimal():
        raise ActivityError("请检查 CYY_CHECKIN_ACTIVITY_ID")
    session.headers.update({"token": token, "Referer": BASE + "/"})
    if signed(session, activity):
        print("今日已签到")
    else:
        key = f"{int(time.time() * 1000):x}{secrets.token_hex(4)}"
        api(session, "POST", CHECKIN + "/checkin",
            data={"activity_id": activity, "request_key": key})
        if not signed(session, activity):
            raise ActivityError("提交后尚未确认签到，请稍后查询")
        print("已确认今日签到")
    show_balance(session)


if __name__ == "__main__":
    raise SystemExit(run("CYY_NATIVE_TOKEN", checkin))
