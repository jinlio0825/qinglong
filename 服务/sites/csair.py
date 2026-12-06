# -*- coding: utf-8 -*-
"""
name: 南方航空 每日签到
cron: 45 9 * * *

南方航空小程序每日签到得里程。

功能:
1. 查询签到日历 (GET /marketing-tools/sign/getSignCalendar)
2. 签到 (POST /marketing-tools/activity/join?activityType=sign)

依赖: pip install requests

环境变量:
    CSair_ACCOUNTS   必填, 多账号用换行或 # 分隔
        格式: sign_user_token 的值（不要带 "sign_user_token=" 前缀）

    获取方式:
        抓包南航小程序 https://wxapi.csair.com/marketing-tools/ 下任意请求
        从 Cookie 中取 sign_user_token 的值

示例:
    export CSAIR_ACCOUNTS="b59234ecxxxxxxxxxxxxxxxxxx"

注意:
    sign_user_token 有效期有限，失效后需重新抓包。
"""

import os
import sys
import time
import random
import traceback
from datetime import datetime, timedelta

try:
    import requests
except ImportError:
    print('缺少依赖: pip install requests')
    sys.exit(1)

SITE_NAME = '南方航空'
ENV_KEY = 'CSAIR_ACCOUNTS'
BASE = 'https://wxapi.csair.com'
JOIN_URL = BASE + '/marketing-tools/activity/join?type=APPTYPE&chanel=ss&lang=zh'
CAL_URL = BASE + '/marketing-tools/sign/getSignCalendar'
TIMEOUT = 25
QUERY = 'type=APPTYPE&chanel=ss&lang=zh'

UA = ('Mozilla/5.0 (Linux; Android 13; SM-G9910) AppleWebKit/537.36 '
      '(KHTML, like Gecko) Chrome/119.0.0.0 Mobile Safari/537.36 '
      'MicroMessenger/8.0.49 NetType/WIFI Language/zh_CN miniProgram')


def notify(title, content):
    try:
        from notify import send
        send(title, content)
    except Exception:
        print('[通知] 未加载 notify 模块，跳过')


def mask(s):
    s = str(s or '')
    return s[:6] + '***' if len(s) > 10 else '***'


def parse_accounts(raw):
    out = []
    for line in raw.replace('&', '\n').split('\n'):
        line = line.strip()
        if not line:
            continue
        # 容忍误贴完整的 sign_user_token=xxx
        if line.startswith('sign_user_token='):
            line = line.split('=', 1)[1].strip()
        if line:
            out.append(line)
    return out


def headers_of(token):
    return {
        'User-Agent': UA,
        'Content-Type': 'application/json',
        'Cookie': 'sign_user_token=%s' % token,
    }


def call(session, method, url, token, **kw):
    kw.setdefault('timeout', TIMEOUT)
    kw.setdefault('headers', headers_of(token))
    try:
        r = session.request(method, url, **kw)
        if r.status_code >= 400:
            return {'code': r.status_code, 'message': 'HTTP %d' % r.status_code}
        return r.json()
    except Exception as e:
        return {'code': -1, 'message': str(e)}


def is_ok(d):
    if not isinstance(d, dict):
        return False
    for k in ('code', 'resultCode', 'status'):
        v = d.get(k)
        if str(v) in ('0', '200', 'success'):
            return True
        if v is True:
            return True
    return False


def msg_of(d):
    if not isinstance(d, dict):
        return str(d)[:100]
    return d.get('message') or d.get('msg') or d.get('errMsg') or ''


def run_account(token, index):
    session = requests.Session()
    session.trust_env = False
    lines, ok = [], True
    try:
        # 1. 查询签到日历（兼作 token 校验）
        now = datetime.now()
        first = now.replace(day=1).strftime('%Y-%m-%d')
        last = now.strftime('%Y-%m-%d')
        time.sleep(random.uniform(0.5, 1.2))
        cal = call(session, 'GET',
                   '%s?%s&startQueryDate=%s&endQueryDate=%s'
                   % (CAL_URL, QUERY, first, last), token)

        signed_today = False
        if is_ok(cal):
            d = cal.get('data') or {}
            days = d.get('signDays') or d.get('days') or []
            if isinstance(days, list):
                today = now.strftime('%Y-%m-%d')
                signed_today = any(
                    (x.get('signDate') or x.get('date')) == today
                    if isinstance(x, dict) else str(x) == today
                    for x in days)
            cnt = d.get('continuousDays') or d.get('totalDays') or ''
            lines.append('本月签到: %d 天%s'
                         % (len(days) if isinstance(days, list) else 0,
                            (' 连续%s天' % cnt) if cnt != '' else ''))
            if signed_today:
                lines.append('今日状态: 已签到')
                return True, '\n'.join(lines)
        else:
            m = msg_of(cal)
            if '登录' in str(m) or 'token' in str(m).lower():
                return False, '登录失效: %s（sign_user_token 需重新抓包）' % m
            lines.append('签到日历: %s' % (m or '查询失败'))

        # 2. 签到
        time.sleep(random.uniform(0.8, 1.5))
        r = call(session, 'POST', JOIN_URL, token,
                 json={'activityType': 'sign'})
        m2 = msg_of(r)
        if '已签' in str(m2) or '重复' in str(m2):
            lines.append('签到: 今日已签到')
        elif is_ok(r):
            gain = ''
            d2 = r.get('data')
            if isinstance(d2, dict):
                gain = d2.get('mileage') or d2.get('reward') or ''
            lines.append('签到: 成功%s' % ((' 里程+%s' % gain) if gain != '' else ''))
        else:
            lines.append('签到: 失败 %s' % (m2 or r))
            ok = False

        return ok, '\n'.join(lines)

    except Exception as e:
        return False, '异常 %s: %s' % (type(e).__name__, e)
    finally:
        session.close()


def main():
    raw = (os.getenv(ENV_KEY) or '').strip()
    if not raw:
        print('未配置环境变量 %s，退出' % ENV_KEY)
        return 0
    accounts = parse_accounts(raw)
    if not accounts:
        print('没有有效账号配置')
        return 1

    print('%s：共 %d 个账号\n' % (SITE_NAME, len(accounts)))
    results, ok_cnt = [], 0
    for i, tk in enumerate(accounts, 1):
        good, msg = run_account(tk, i)
        ok_cnt += 1 if good else 0
        block = '账号%d [%s]\n%s' % (i, mask(tk), msg)
        results.append(block)
        print(block + '\n')

    summary = '%s：成功 %d/%d\n\n%s' % (SITE_NAME, ok_cnt, len(accounts),
                                        '\n\n'.join(results))
    print(summary)
    notify(SITE_NAME, summary)
    return 0 if ok_cnt == len(accounts) else 1


if __name__ == '__main__':
    try:
        sys.exit(main())
    except Exception:
        traceback.print_exc()
        sys.exit(1)
