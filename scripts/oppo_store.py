#!/usr/bin/env python3
# -*- coding: utf-8 -*-
#
# cron "15 8 * * *" oppo_store.py
# new Env('OPPO 商城积分任务');
#
"""
OPPO 商城积分任务自动化（青龙面板脚本）

环境变量:
  OPPO_COOKIE  必填，TOKENSID 值（不含 "TOKENSID=" 前缀），多账号用 @ 或换行分隔
  OPPO_DEVICE  可选，设备标识 JSON，默认使用内置设备头

定时示例: 15 8 * * *

已验证接口 (2026-12-21, 含点赞+预约):
  - queryMemberCreditInfo   查询积分与登录状态
  - queryTaskList           查询任务列表
  - getSignInDetail         签到详情
  - signInOrShareTask       浏览类任务打卡 (taskType=1)
  - praise/thread           UGC 帖子点赞 (taskType=18)
  - reserveMaterials        商品预约 (taskType=4)
  - receiveAward            领取奖励 (打卡后可领, 无需 X-Euler 签名)

限制: 学生认证(14)、导购(13)、社群(22)、通知(23) 不做

依赖: pip install requests
"""

import sys
import io
if sys.stdout.encoding and sys.stdout.encoding.lower() != 'utf-8':
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', errors='replace')
    sys.stderr = io.TextIOWrapper(sys.stderr.buffer, encoding='utf-8', errors='replace')

import json
import os
import re
import time
import traceback
import uuid
from datetime import datetime, timezone, timedelta

import requests

# ==================== 配置 ====================

ACTIVITY_ID = "1919591795180969984"        # 积分商城任务活动
SIGN_ACTIVITY_ID_FALLBACK = "2127323960231337984"  # 签到活动（按月轮换，发现失败时回落）
CREDITS_ACTION_ID = "1788913e6d9e4683b8b9ab0088733560"  # 领奖 actionId

DEFAULT_DEVICE = {
    "guid": "7b7302fbfec78db79284938dc4728ef324d5342424bfe9b4cf4acb15f91d8c9b",
    "ouid": "AA3B166F1A884ED4BFD5A68C6BEBF3CC4c1745c8cfa8eaf748585bfd1e0cbfa5",
    "duid": "36F4065865924709B7960C7FECD93FA6EC7D424979CC9C5121E65EED82FBA7B6",
    "sa_device_id": "7b7302fbfec78db79284938dc4728ef324d5342424bfe9b4cf4acb15f91d8c9b",
    "model": "PKR110",
    "brand": "OnePlus_ColorOS",
}

BASE = "https://hd.opposhop.cn"
REFERER = "https://hd.opposhop.cn/bp/b371ce270f7509f0?nightModelEnable=true&us=wode&um=qiandaobanner&colorScheme=light"
UA = (
    "Mozilla/5.0 (Linux; Android 16; PKR110 Build/AP3A.240617.008; wv) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Version/4.0 Chrome/138.0.7204.179 Mobile Safari/537.36 "
    "oppostore/500701 ColorOS/V16.0.0 brand/OnePlus model/PKR110;"
    "appVersion:500701;packageName:com.oppo.store;netType:NETWORK_WIFI"
)


def make_headers(token: str, device: dict) -> dict:
    # biz_session_id 是 WebView 页面会话标识，App 每次打开生成一次 UUID v4（无连字符）
    # 服务端只校验该头存在与否，不校验具体值（实测随机值也能通过）
    biz_session = uuid.uuid4().hex
    return {
        "Accept": "application/json, text/plain, */*",
        "User-Agent": UA,
        "Referer": REFERER,
        "Cookie": (
            f"TOKENSID={token}; ENCODE_TOKENSID={token}; "
            "source_type=501; s_channel=oppo_appstore; s_version=500701; "
            f"brand={device['brand']}; clientPackage=com.oppo.store; apkPkg=com.oppo.store; "
            f"biz_session_id={biz_session}"
        ),
        "guid": device["guid"],
        "ouid": device["ouid"],
        "duid": device["duid"],
        "sa_device_id": device["sa_device_id"],
        "model": device["model"],
        "brand": device["brand"],
        "s_version": "500701",
        "s_channel": "oppo_appstore",
        "clientPackage": "com.oppo.store",
        "source_type": "501",
        "constToken": "NrncERNM2MVEWUFVVQacDJwUkAROmhre@bj",
        "biz_session_id": biz_session,
        "Origin": "https://hd.opposhop.cn",
        "X-Requested-With": "com.oppo.store",
    }


def request_api(h: dict, path: str, method: str = "GET", body=None):
    """统一请求，响应异常时只返回状态码。"""
    url = BASE + path
    try:
        if method == "POST":
            resp = requests.post(url, headers=h, data=body, timeout=15, allow_redirects=False)
        else:
            resp = requests.get(url, headers=h, timeout=15, allow_redirects=False)
        if resp.status_code != 200:
            return {"status": resp.status_code}
        try:
            result = resp.json()
            return result if isinstance(result, dict) else {"status": resp.status_code}
        except Exception:
            return {"status": resp.status_code}
    except requests.RequestException:
        return {"status": -1}


def get_msg(r: dict) -> str:
    for k in ("message", "errorMessage", "msg"):
        if r.get(k):
            return r[k]
    return "接口未确认成功"


def sleep(seconds: float):
    time.sleep(seconds)


# ==================== API 封装 ====================

def query_credit(h):
    return request_api(h, "/api/cn/oapi/marketing/member/queryMemberCreditInfo")


def query_task_list(h):
    return request_api(h, f"/api/cn/oapi/marketing/task/queryTaskList?activityId={ACTIVITY_ID}&source=c")


def get_sign_detail(h, activity_id):
    return request_api(h, f"/api/cn/oapi/marketing/cumulativeSignIn/getSignInDetail?activityId={activity_id}")


def discover_sign_activity(h):
    """从签到 H5 页面动态发现当期活动 ID（活动 ID 按月轮换，内置 ID 会过期）"""
    try:
        resp = requests.get(REFERER, headers={**h, "Accept": "text/html,*/*"}, timeout=15, allow_redirects=False)
        if resp.status_code != 200:
            return None
        html = resp.text
        anchor = re.search(r'"type"\s*:\s*"SignIn"', html)
        if not anchor:
            return None
        segment = html[anchor.start():anchor.start() + 2000]
        m = re.search(r'"activityInfo"\s*:\s*\{[^{}]*"activityId"\s*:\s*"(\d+)"', segment)
        return m.group(1) if m else None
    except Exception:
        return None




def sign_period(data):
    today = datetime.now(timezone(timedelta(hours=8))).date()
    awards = data.get("baseAwards")
    if not isinstance(awards, list) or not awards:
        return "签到周期缺失"
    dates = set()
    for row in awards:
        try:
            value = datetime.fromisoformat(str(row["signTime"]).replace("Z", "+00:00"))
            if value.tzinfo:
                value = value.astimezone(timezone(timedelta(hours=8)))
            dates.add(value.date())
        except (ValueError, KeyError, TypeError, OverflowError):
            return "签到日期格式异常"
    if today < min(dates):
        return "签到活动未开始"
    if today > max(dates):
        return "签到活动已过期"
    return None if today in dates else "签到日历缺少今天"


def current_sign(h):
    reason = "签到详情不可用"
    for attempt in range(2):
        activity = discover_sign_activity(h)
        if not activity and attempt:
            break
        activity = activity or SIGN_ACTIVITY_ID_FALLBACK
        result = get_sign_detail(h, activity)
        data = result.get("data") if isinstance(result, dict) and result.get("code") == 200 else None
        if not isinstance(data, dict):
            continue
        reason = sign_period(data)
        if not reason:
            return activity, data, None
    return None, {}, reason


def sign_in_post(h, activity_id, credits_action_id=CREDITS_ACTION_ID):
    """真正的签到接口（需 constToken/biz_session_id 头，缺了返回 500）"""
    hh = {**h, "Content-Type": "application/json"}
    body = json.dumps({
        "activityId": activity_id,
        "creditsAddActionId": credits_action_id,
        "business": 1,
    })
    return request_api(hh, "/api/cn/oapi/marketing/cumulativeSignIn/signIn",
                       method="POST", body=body)


def sign_in_or_share_task(h, task_id, activity_id=ACTIVITY_ID):
    return request_api(
        h,
        f"/api/cn/oapi/marketing/taskReport/signInOrShareTask?taskId={task_id}&activityId={activity_id}&taskType=1",
    )


def receive_award(h, task_id):
    return request_api(
        h,
        f"/api/cn/oapi/marketing/task/receiveAward?taskId={task_id}&activityId={ACTIVITY_ID}"
        f"&creditsAddActionId={CREDITS_ACTION_ID}&business=1",
    )


def get_hot_threads(h):
    return request_api(
        h,
        "/api/cn/oapi/java/ugc/frontend/hot/thread/v1/list?contentId=30&viewType=2&dataType=1&limit=10&page=1",
    )


def praise_thread(h, token, tid, uid):
    hh = {**h, "Content-Type": "application/x-www-form-urlencoded", "token": token}
    return request_api(hh, "/api/cn/oapi/java/ugc/frontend/praise/thread",
                       method="POST", body=f"tid={tid}&uid={uid}".encode())


def reserve_materials(h, goods_activity_id, jimu_activity_id="11510"):
    hh = {**h, "Content-Type": "application/json"}
    body = json.dumps({
        "activityId": goods_activity_id,
        "reserveType": 2,
        "reserveChannel": "积木页",
        "reserveComp": "任务组件预约",
        "jimuActivityId": jimu_activity_id,
    })
    return request_api(hh, "/api/cn/oapi/marketing/reserve/materials/reserveMaterials",
                       method="POST", body=body)


def try_receive_award(h, task_id, log, name):
    """领奖 + 日志；首次失败等 10 秒重试一次（服务端计数落库有延迟）"""
    for attempt in (1, 2):
        award = receive_award(h, task_id)
        if award.get("code") == 200 and (award.get("data") or {}).get("receiveStatus"):
            val = award["data"].get("awardValue", "?")
            suffix = "（重试成功）" if attempt == 2 else ""
            log(f"✅ [{name}] +{val} 积分{suffix}")
            return True
        if attempt == 1:
            sleep(10)
    log(f"⚠️ [{name}] 领奖失败: {get_msg(award)}")
    return False


# ==================== 业务流程 ====================

def run_account(token: str, device: dict, label: str) -> str:
    h = make_headers(token, device)
    logs = []

    def log(msg):
        print(f"[{label}] {msg}", flush=True)
        logs.append(msg)

    log("开始执行")

    # 1. 查积分 & 登录校验
    credit = query_credit(h)
    data = credit.get("data") or {}
    if credit.get("code") != 200 or not data or data.get("login") is False:
        log("❌ Cookie 已失效或登录失败")
        return "\n".join(logs)
    log(f"✅ 登录成功 | 昵称: {data.get('userNickName', '?')} | 当前积分: {data.get('amount', '?')}")

    # 2. 签到（动态发现活动 ID，失败回落内置）
    sign_activity_id, sdata, reason = current_sign(h)
    if sign_activity_id:
        if sdata.get("todaySignIn") in (True, 1, "1", "true"):
            log("✅ 今日已签到")
        elif sdata.get("todaySignIn") in (False, 0, "0", "false"):
            sr = sign_in_post(h, sign_activity_id)
            if (sr.get("code") == 200 and isinstance(sr.get("data"), dict)
                    and sr["data"].get("receiveStatus") in (True, 1, "1", "true")):
                award_val = sr["data"].get("awardValue", "?")
                log(f"✅ 签到成功 +{award_val} 积分")
            else:
                log(f"⚠️ 签到失败: {get_msg(sr)}")
        else:
            log("⚠️ 今日状态不明，跳过签到")
    else:
        log(f"⚠️ {reason}，跳过签到，继续独立任务")

    # 签到奖励立即入账，基线取签到后的值，避免汇总误算
    credit_after_sign = query_credit(h)
    start_credit = (credit_after_sign.get("data") or {}).get("amount") or 0

    # 3. 任务列表
    tasks = query_task_list(h)
    tdata = tasks.get("data") or {}
    task_list = tdata.get("taskDTOList") if isinstance(tdata.get("taskDTOList"), list) else []
    if tasks.get("code") != 200 or not task_list:
        log("⚠️ 获取任务列表失败")
        return "\n".join(logs)

    # 4. 浏览类任务 (taskType=1): 打卡 → 领奖
    browse_tasks = [t for t in task_list if t.get("taskType") == 1 and t.get("taskStatus") == 1]
    log(f"📋 浏览任务 {len(browse_tasks)} 个")

    for task in browse_tasks:
        name = task.get("taskName", "?")
        sleep(2)  # 模拟浏览间隔
        check = sign_in_or_share_task(h, task.get("taskId"))
        if check.get("code") != 200 or check.get("data") != 200:
            log(f"⚠️ [{name}] 打卡失败: {get_msg(check)}")
            continue
        sleep(1)
        try_receive_award(h, task.get("taskId"), log, name)

    # 5. 点赞任务 (taskType=18): 热帖列表 → 点赞5次 → 领奖
    like_task = next((t for t in task_list if t.get("taskType") == 18 and t.get("taskStatus") != 3), None)
    if like_task:
        name = like_task.get("taskName", "?")
        log(f"📋 [{name}] 开始点赞")
        hot = get_hot_threads(h)
        rows = ((hot.get("data") or {}).get("rows")) if hot.get("code") == 200 else None
        if rows:
            praised = 0
            for row in rows:
                if praised >= 5:
                    break
                tid = ((row.get("threadBaseInfoVO") or {}).get("tid"))
                author_uid = (row.get("author") or {}).get("uid")
                if not tid or not author_uid:
                    continue
                sleep(1.5)
                pr = praise_thread(h, token, tid, author_uid)
                if pr.get("code") == 200 and pr.get("data") is True:
                    praised += 1
                    log(f"  👍 点赞 {praised}/5 (tid={tid})")
                elif "取消点赞" in (pr.get("msg") or ""):
                    # 已点过赞被取消，重新点赞
                    sleep(0.5)
                    re_pr = praise_thread(h, token, tid, author_uid)
                    if re_pr.get("code") == 200 and re_pr.get("data") is True:
                        praised += 1
                        log(f"  👍 重新点赞 {praised}/5 (tid={tid})")
            if praised >= 5:
                # 点赞计数落库需要时间。轮询任务状态，等 status 变为 2 或 3 再领奖
                log("  ⏳ 等待服务端计数落库")
                task_status_now = None
                for attempt in range(5):
                    sleep(3)
                    status = query_task_list(h)
                    task_now = next((t for t in ((status.get("data") or {}).get("taskDTOList") or []) if t.get("taskId") == like_task.get("taskId")), None)
                    task_status_now = task_now.get("taskStatus") if task_now else None
                    if task_status_now in (2, 3):
                        log(f"  ✅ 任务状态: {task_status_now} (第 {attempt + 1}/5 次查询)")
                        break
                if task_status_now == 3:
                    log(f"✅ [{name}] 已自动发奖")
                elif task_status_now == 2:
                    try_receive_award(h, like_task.get("taskId"), log, name)
                else:
                    log(f"  ⚠️ [{name}] 尚未确认可领奖，本轮跳过")
            else:
                log(f"⚠️ [{name}] 点赞不足 5 次 (实际 {praised})")
        else:
            log(f"⚠️ [{name}] 获取热帖列表失败")

    # 6. 预约任务 (taskType=4): reserveMaterials → 领奖
    reserve_task = next((t for t in task_list if t.get("taskType") == 4 and t.get("taskStatus") != 3), None)
    if reserve_task:
        name = reserve_task.get("taskName", "?")
        goods_id = ((reserve_task.get("attachConfigOne") or {}).get("goodsReserveActivityId"))
        if goods_id:
            log(f"📋 [{name}] 开始预约 (activityId={goods_id})")
            res = reserve_materials(h, goods_id)
            if res.get("code") == 200 and (res.get("data") or {}).get("reserveSuccess"):
                log(f"✅ [{name}] 预约成功")
                sleep(1)
                try_receive_award(h, reserve_task.get("taskId"), log, name)
            else:
                log(f"⚠️ [{name}] 预约失败: {get_msg(res)}")
        else:
            log(f"⚠️ [{name}] 无 goodsReserveActivityId")

    # 7. 汇总
    sleep(1)
    after = query_credit(h)
    end_credit = (after.get("data") or {}).get("amount") or start_credit
    gained = end_credit - start_credit
    sign_char = "+" if gained >= 0 else ""
    log(f"📊 积分变化: {start_credit} → {end_credit} ({sign_char}{gained})")

    return "\n".join(logs)


# ==================== 入口 ====================

def main():
    raw = os.getenv("OPPO_COOKIE", "")
    if not raw:
        print("❌ 未设置环境变量 OPPO_COOKIE")
        return

    # 多账号: @ 或换行分隔
    tokens = [t.strip() for t in re.split(r"[@\n]", raw) if t.strip().startswith("TOKEN_")]
    if not tokens:
        print("❌ OPPO_COOKIE 中未找到有效 TOKEN_ 值")
        return

    device = DEFAULT_DEVICE
    if os.getenv("OPPO_DEVICE"):
        try:
            device = json.loads(os.getenv("OPPO_DEVICE"))
        except Exception:
            pass

    results = []
    for i, token in enumerate(tokens):
        if i > 0:
            sleep(3)
        label = f"账号{i + 1}" if len(tokens) > 1 else "OPPO"
        try:
            results.append(run_account(token, device, label))
        except Exception:
            msg = f"❌ 执行异常: {traceback.format_exc().strip()}"
            print(f"[{label}] {msg}", flush=True)
            results.append(msg)

    summary = "【OPPO 商城积分任务】\n" + "\n\n──────────\n\n".join(results)
    print("\n" + summary, flush=True)

    # 青龙通知（兼容新版 notify.py 和旧版 sendNotify.py）
    try:
        from notify import send
        send("OPPO 商城积分任务", summary)
    except ImportError:
        try:
            from sendNotify import send  # type: ignore
            send("OPPO 商城积分任务", summary)
        except Exception:
            pass
    except Exception:
        pass


if __name__ == "__main__":
    main()
