#!/usr/bin/env python3
# cron "31 8 * * *" kuaiyin.py
# new Env('快音每日签到和宝箱');
"""KY_ACCOUNTS 每行一份登录配置，KY_SIGN_KEY 为调用方提供的签名密钥。"""

import hashlib
import hmac
import os
import time

from _daily_activity import ActivityError, count, flag, json_account, request, run


BASE = "https://h5.kaixinyf.cn"
SIGN_INS = (
    ("每日签到", "/api/SignIn/WelfareSignIn"),
    ("打卡签到", "/api/task/clock_sign_in"),
    ("全球红包签到", "/api/signIn/GlobalRedpackageSignGetReward"),
)


def call(session, account, path, **extra):
    params = {
        "utm-source": account["utm"], "app_v": account["app_v"],
        "device_id": account["device_id"], "client_v": account["client_v"],
        "proj": "kuaiyin_h5", "platform": "Android", "request_source": "app",
        "access_token": account["access_token"], "t": str(int(time.time() * 1000)),
        **extra,
    }
    message = "&".join(f"{key}={params[key]}" for key in sorted(params))
    key = os.environ["KY_SIGN_KEY"].encode()
    digest = hmac.new(key, message.encode(), hashlib.sha256).hexdigest()
    params["s"] = "grape|" + digest.upper()
    body = request(session, "POST", BASE + path, data=params)
    if str(body.get("code")) != "0" or not isinstance(body.get("data"), dict):
        raise ActivityError("快音未确认请求，请核实登录状态和签名配置")
    return body["data"]


def wallet(session, account):
    profile = call(session, account, "/api/me/wallet").get("profile")
    if not isinstance(profile, dict):
        raise ActivityError("钱包状态异常")
    balance = str(profile.get("balance_total"))
    if balance.isascii() and balance.replace(".", "", 1).isdigit() and len(balance) <= 20:
        print(f"钱包余额 {balance} 元")
    else:
        print("钱包余额未知")


def checkin(session, line):
    if not os.getenv("KY_SIGN_KEY", "").strip():
        raise ActivityError("缺少 KY_SIGN_KEY")
    account = json_account(line, ("access_token", "device_id", "app_v", "client_v", "utm"))
    session.headers.update({
        "access-token": account["access_token"], "device-id": account["device_id"],
        "client-v": account["client_v"], "app-v": account["app_v"],
        "utm-source": account["utm"], "platform": "Android", "app-name": "kuaiyin",
    })
    wallet(session, account)
    for label, path in SIGN_INS:
        data = call(session, account, path)
        amount = count(data.get("today_reward", data.get("reward_amount")))
        if "is_success" in data and flag(data["is_success"]):
            print(f"{label}：已确认，奖励 {amount} 金币")
        elif "today_is_sign_in" in data and flag(data["today_is_sign_in"]):
            print(f"{label}：今日已签")
        else:
            raise ActivityError(f"{label}结果未确认，请在客户端核实")

    chest = call(session, account, "/api/welfare/GetChestTask").get("chest")
    if not isinstance(chest, dict) or count(chest.get("status")) == "未知":
        raise ActivityError("宝箱状态异常")
    if str(chest["status"]) == "1":
        call(session, account, "/api/welfare/GetReward",
             taskType="chest_jump_open", page="my_welfare")
        print("宝箱领取请求已受理")
    else:
        print("宝箱暂不可领")
    wallet(session, account)


if __name__ == "__main__":
    raise SystemExit(run("KY_ACCOUNTS", checkin))
