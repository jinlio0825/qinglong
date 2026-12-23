#!/usr/bin/env python3
# cron "41 8 * * *" huangguo.py
# new Env('黄果短剧每日签到');
"""黄果短剧签到与果币查询。HG_INITDATA 每行一份本人有效的 initData。"""

from _daily_activity import ActivityError, count, flag, request, run


ORIGIN = "https://hg.huangguobot.net"


def wallet(session, init_data, action):
    body = request(
        session, "POST", f"{ORIGIN}/h5wallet.php",
        params={"action": action}, json={"initData": init_data},
    )
    error = body.get("error")
    if error:
        if action == "sign" and isinstance(error, dict) and error.get("code") == "ALREADY_SIGNED":
            return {}
        raise ActivityError("钱包接口拒绝请求，请核实 HG_INITDATA 有效期")
    data = body.get("data")
    if not isinstance(data, dict):
        raise ActivityError("缺少钱包数据")
    return data


def status(session, init_data):
    data = wallet(session, init_data, "info")
    sign = data.get("sign")
    if not isinstance(sign, dict):
        raise ActivityError("缺少签到记录")
    signed = flag(sign.get("signed"))
    print(f"果币 {count(data.get('coins'))}，连签 {count(sign.get('streak'))} 天")
    return signed


def checkin(session, init_data):
    session.headers.update({"Origin": ORIGIN, "Referer": ORIGIN + "/", "Accept": "application/json"})
    if status(session, init_data):
        print("今日已签到")
        return
    result = wallet(session, init_data, "sign")
    if not status(session, init_data):
        raise ActivityError("提交后尚未确认签到，请稍后查询")
    print(f"已确认今日签到，接口返回奖励 {count(result.get('reward'))} 果币")


if __name__ == "__main__":
    raise SystemExit(run("HG_INITDATA", checkin))
