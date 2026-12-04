# -*- coding: utf-8 -*-
"""
name: 日清体验馆 签到+任务+抽奖
cron: 20 9 * * *

日清体验馆小程序每日签到、加购任务与幸运抽奖。

功能:
1. 每日签到 (GET /gw-shop/app/v1/signs/sign)
2. 加购任务 ×2 (POST /gw-shop/app/v1/store-cart/add)
3. 幸运抽奖 (POST /gw-shop/app/v1/activity-center/luck-draw/initiate)
4. 查询积分 (GET /gw-shop/app/v1/user-center/detail)

依赖: pip install requests

环境变量:
    RQTYG_ACCOUNTS   必填, 多账号用换行或 # 分隔
        格式: token
        获取方式: 抓包「日清体验馆」小程序任意请求，
                 取请求头 token 的值

示例:
    export RQTYG_ACCOUNTS="eyJhbGciOiJIUzI1NiJ9.xxx"
"""

import os
import sys
import time
import random
import traceback
from datetime import datetime

try:
    import requests
except ImportError:
    print('缺少依赖: pip install requests')
    sys.exit(1)

SITE_NAME = '日清体验馆'
ENV_KEY = 'RQTYG_ACCOUNTS'
BASE = 'https://prod-api.nissinfoodium.com.cn/gw-shop/app/v1'
TIMEOUT = 20
RETRY = 2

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
    return s[:4] + '***' if len(s) > 6 else '***'


def parse_accounts(raw):
    """多账号：换行 / & / # 分隔

    注意：# 是本站的账号分隔符（源脚本约定），不是 token 的一部分。
    """
    out = []
    for line in raw.replace('&', '\n').replace('#', '\n').split('\n'):
        line = line.strip()
        if line:
            out.append(line)
    return out


def call(session, method, url, token, **kw):
    kw.setdefault('timeout', TIMEOUT)
    kw.setdefault('headers', {
        'token': token,
        'User-Agent': UA,
        'Content-Type': 'application/json',
    })
    last = None
    for i in range(RETRY + 1):
        try:
            r = session.request(method, url, **kw)
            if r.status_code >= 400:
                return {'code': r.status_code, 'msg': 'HTTP %d' % r.status_code}
            return r.json()
        except Exception as e:
            last = e
            if i < RETRY:
                time.sleep(1 + i)
    return {'code': -1, 'msg': str(last)}


def run_account(token, index):
    """返回 (是否成功, 多行描述)"""
    session = requests.Session()
    session.trust_env = False
    lines, ok = [], True
    try:
        # 1. 签到
        today = datetime.now().strftime('%Y-%m-%d')
        res = call(session, 'GET',
                   '%s/signs/sign?date=%s&type=1' % (BASE, today), token)
        code = res.get('code') if isinstance(res, dict) else None
        msg = (res.get('msg') or res.get('message') or '') if isinstance(res, dict) else ''
        if code in (0, 200, 20000) or '已签' in str(msg) or '重复' in str(msg):
            lines.append('签到: %s' % (msg or '成功'))
        else:
            lines.append('签到: 失败 %s' % (msg or res))
            ok = False

        time.sleep(random.uniform(1, 2))

        # 2. 加购任务（2 次，源脚本行为）
        add_ok = 0
        for _ in range(2):
            r2 = call(session, 'POST', BASE + '/store-cart/add', token, json={})
            if isinstance(r2, dict) and r2.get('code') in (0, 200, 20000):
                add_ok += 1
            time.sleep(random.uniform(1, 2))
        lines.append('加购任务: %d/2' % add_ok)

        # 3. 抽奖
        r3 = call(session, 'POST', BASE + '/activity-center/luck-draw/initiate', token, json={})
        c3 = r3.get('code') if isinstance(r3, dict) else None
        m3 = (r3.get('msg') or r3.get('message') or '') if isinstance(r3, dict) else ''
        if c3 in (0, 200, 20000):
            prize = ''
            d = r3.get('data')
            if isinstance(d, dict):
                prize = d.get('prizeName') or d.get('name') or ''
            lines.append('抽奖: 成功 %s' % prize)
        else:
            # 抽奖次数用尽属正常
            lines.append('抽奖: %s' % (m3 or '无次数'))

        time.sleep(random.uniform(1, 2))

        # 4. 积分
        r4 = call(session, 'GET', BASE + '/user-center/detail?type=1', token)
        if isinstance(r4, dict) and r4.get('code') in (0, 200, 20000):
            d4 = r4.get('data') or {}
            pts = d4.get('integral') or d4.get('points') or d4.get('score') or ''
            if pts != '':
                lines.append('当前积分: %s' % pts)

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
