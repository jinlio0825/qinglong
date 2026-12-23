"""每日活动共用的账号隔离、请求校验和日志处理。"""

import json
import os

import requests


class ActivityError(Exception):
    """只携带可以安全输出的固定提示。"""


def request(session, method, url, **kwargs):
    try:
        response = session.request(method, url, timeout=(6, 20), allow_redirects=False, **kwargs)
    except (requests.RequestException, ValueError):
        raise ActivityError("请求失败，操作结果未知，请先查询状态") from None
    if response.status_code in (401, 403) or 300 <= response.status_code < 400:
        raise ActivityError("请求被拒绝，请核实登录状态")
    if response.status_code != 200:
        raise ActivityError(f"站点返回 HTTP {response.status_code}")
    try:
        body = response.json()
    except ValueError:
        raise ActivityError("响应不是 JSON，请检查登录状态") from None
    if not isinstance(body, dict):
        raise ActivityError("响应格式异常")
    return body


def flag(value):
    text = str(value).lower()
    if text in ("true", "1"):
        return True
    if text in ("false", "0"):
        return False
    raise ActivityError("无法确认今日签到状态")


def count(value):
    text = str(value)
    return text if text.isascii() and text.isdecimal() and len(text) <= 20 else "未知"


def json_account(line, fields):
    try:
        account = json.loads(line)
    except ValueError:
        raise ActivityError("账号应为单行 JSON 对象") from None
    if not isinstance(account, dict):
        raise ActivityError("账号应为单行 JSON 对象")
    for key in fields:
        value = account.get(key)
        if not isinstance(value, str) or not value.strip() or not value.isprintable():
            raise ActivityError(f"请检查账号字段 {key}")
    return account


def run(env, process):
    lines = os.getenv(env, "").splitlines()
    accounts = list(dict.fromkeys(line.strip() for line in lines if line.strip()))
    if not accounts:
        print(f"请配置 {env}，每行一个账号")
        return 1

    failed = False
    for index, account in enumerate(accounts, 1):
        print(f"账号 {index}")
        try:
            with requests.Session() as session:
                process(session, account)
        except ActivityError as error:
            print(f"未完成：{error}")
            failed = True
    return int(failed)
