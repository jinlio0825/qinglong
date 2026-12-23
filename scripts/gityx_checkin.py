#!/usr/bin/env python3
# cron "26 8 * * *" gityx_checkin.py
# new Env('Git游戏每日签到');
"""Git游戏每日签到。依赖 requests，GITYX_COOKIE 每行填写一个已登录账号的 Cookie。"""

import os

import requests


BASE_URL = "https://gityx.com"


def request_json(session, method, path, **kwargs):
    try:
        response = session.request(
            method, f"{BASE_URL}{path}", timeout=15, allow_redirects=False, **kwargs
        )
    except requests.RequestException:
        raise RuntimeError("请求失败，请检查网络和 Cookie 配置") from None

    if 300 <= response.status_code < 400 or response.status_code in (401, 403):
        raise RuntimeError("站点拒绝请求，请检查登录态")
    if response.status_code != 200:
        raise RuntimeError(f"站点返回 HTTP {response.status_code}")

    # 站点可能以 text/html 返回 JSON。
    try:
        payload = response.json()
    except ValueError:
        raise RuntimeError("站点未返回预期的 JSON，请检查登录态") from None
    if not isinstance(payload, dict):
        raise RuntimeError("站点返回的数据结构异常")
    if str(payload.get("code")) != "0":
        if payload.get("msg") == "请先登录":
            raise RuntimeError("Cookie 已失效，请重新登录")
        raise RuntimeError("站点拒绝了签到请求")
    return payload


def sign_status(session):
    data = request_json(session, "GET", "/Sign/info.html").get("data")
    if not isinstance(data, dict):
        raise RuntimeError("签到状态缺少数据")
    today = str(data.get("is_today")).lower()
    days = str(data.get("sign_days"))
    if today not in {"true", "false", "0", "1"} or not (days.isascii() and days.isdecimal()):
        raise RuntimeError("签到状态字段异常")
    return today in {"true", "1"}, days


def checkin(cookie):
    with requests.Session() as session:
        session.headers.update(
            {
                "Cookie": cookie,
                "Accept": "*/*",
                "Referer": f"{BASE_URL}/",
                "X-Requested-With": "XMLHttpRequest",
            }
        )
        signed, days = sign_status(session)
        if signed:
            return f"今日已签到，连续签到 {days} 天"

        request_json(session, "POST", "/Sign/index.html", data={"ajax": "1"})
        signed, days = sign_status(session)
        if not signed:
            raise RuntimeError("提交后站点未确认今日签到")
        return f"签到成功，连续签到 {days} 天"


def main():
    cookies = [
        line.strip()
        for line in os.getenv("GITYX_COOKIE", "").splitlines()
        if line.strip()
    ]
    if not cookies:
        print("请设置 GITYX_COOKIE，每行填写一个账号的 Cookie。")
        return 1

    failed = False
    for number, cookie in enumerate(cookies, start=1):
        try:
            print(f"账号 {number}：{checkin(cookie)}")
        except RuntimeError as error:
            failed = True
            print(f"账号 {number}：{error}")
    return int(failed)


if __name__ == "__main__":
    raise SystemExit(main())
