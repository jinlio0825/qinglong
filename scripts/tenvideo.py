#!/usr/bin/env python3
# cron "37 8 * * *" tenvideo.py
# new Env('腾讯视频金币中心每日登录');
"""TENVIDEO_COOKIE：本人金币中心 Cookie，每行一份。仅每日登录，无抽奖。"""
import time

from _daily_activity import ActivityError, request, run

BASE = "https://pbaccess.video.qq.com/"
QUERY = "activity/access/QueryActivityWeb"
LOGIN = "trpc.growth_raptor.generic_task.GenericTask/UserExec"
ACTIVITIES = {"12620": "大转盘", "12622": "盲盒", "12625": "老虎机"}


def session_params(cookie):
    if not cookie.isascii() or not cookie.isprintable():
        raise ActivityError("Cookie 格式异常")
    fields = {}
    for pair in cookie.split(";"):
        key, _, value = pair.strip().partition("=")
        if value:
            fields[key] = value
    session_key = next((fields[k] for k in ("vqq_vusession", "v_vusession", "vusession")
                        if k in fields), None)
    if not session_key:
        raise ActivityError("缺少腾讯视频会话")
    gtk = 5381
    for char in session_key:
        gtk = (gtk * 33 + ord(char)) & 0x7fffffff
    return {"g_tk": gtk, "g_vstk": gtk, "g_actk": 5381}


def completed(data):
    progress = data.get("sub_task_progress")
    return isinstance(progress, dict) and str(progress.get("status")) == "2"


def login_task(data):
    tasks = data.get("data")
    if not isinstance(tasks, list):
        raise ActivityError("活动列表不可用")
    matches = {}
    for task in tasks:
        if not isinstance(task, dict) or not isinstance(task.get("sub_task_config"), list):
            continue
        for sub in task["sub_task_config"]:
            if not isinstance(sub, dict) or str(sub.get("sub_task_type")) != "18":
                continue
            ids = task.get("task_id"), sub.get("sub_task_id")
            if all(isinstance(v, (str, int)) and not isinstance(v, bool) and v for v in ids):
                matches[ids] = matches.get(ids, False) or completed(sub)
    if len(matches) != 1:
        raise ActivityError("未识别到唯一的每日登录任务")
    return next(iter(matches.items()))


def activity(post, act_id):
    def query():
        result = post(QUERY, {"activity_id": act_id, "request_id": str(int(time.time() * 1000))})
        return login_task(result)

    ids, done = query()
    if done:
        return "今日登录已完成"
    now = str(int(time.time() * 1000))
    payload = {"common_params": {"request_id": now, "activity_id": act_id,
                                 "task_id": ids[0], "sub_task_id": ids[1]},
               "task_params": {"business_key": now, "business_params": ""}}
    try:
        if completed(post(LOGIN, payload)):
            return "登录完成，金币以账户明细为准"
    except ActivityError:
        pass
    # 超时、重复签到及无进度回执都只复查，不再发起登录。
    fresh, done = query()
    if ids == fresh and done:
        return "复查确认登录完成"
    raise ActivityError("已尝试提交，进度待核实，不重试")


def checkin(session, cookie):
    params = session_params(cookie)
    session.headers.update({"Cookie": cookie, "Origin": "https://m.v.qq.com",
                            "Referer": "https://m.v.qq.com/", "Accept": "application/json"})

    def post(path, payload):
        result = request(session, "POST", BASE + path, params=params, json=payload)
        codes = [result[k] for k in ("err_code", "ret") if k in result]
        if not codes or any(str(c) != "0" for c in codes) or not isinstance(result.get("data"), dict):
            raise ActivityError("接口未确认成功，请检查会话和活动资格")
        return result["data"]

    failed = 0
    for act_id, name in ACTIVITIES.items():
        try:
            print(name, activity(post, act_id))
        except ActivityError as error:
            print(name, error)
            failed += 1
    if failed:
        raise ActivityError(f"{failed} 个活动未确认")


if __name__ == "__main__":
    raise SystemExit(run("TENVIDEO_COOKIE", checkin))
