# -*- coding: utf-8 -*-
"""
name: 雀巢会员俱乐部 任务+积分
cron: 18 9 * * *

雀巢会员俱乐部小程序：拉取任务列表逐个完成，查询积分余额。
（雀巢的「签到」本身也是一个任务，会在任务列表里返回）

功能:
1. 查询用户信息 (GET /openapi/member/api/User/GetUserInfo)
2. 拉取任务列表 (POST /openapi/activityservice/api/task/getlist)
3. 逐个完成任务 (POST /openapi/activityservice/api/task/add)
4. 查询积分余额 (POST /openapi/pointsservice/api/Points/getuserbalance)

依赖: pip install requests

环境变量:
    NESTLE_ACCOUNTS   必填, 多账号用换行或 # 分隔
        格式: authorization（注意：要删掉前缀 "Bearer "）
        获取方式: 抓包「雀巢会员俱乐部」小程序任一请求，
                 取请求头 authorization 的值，去掉 Bearer 前缀

示例:
    export NESTLE_ACCOUNTS="eyJhbGciOiJIUzI1NiJ9.xxx"
"""

import os
import sys
import time
import random
import traceback

try:
    import requests
except ImportError:
    print('缺少依赖: pip install requests')
    sys.exit(1)

SITE_NAME = '雀巢'
ENV_KEY = 'NESTLE_ACCOUNTS'
BASE = 'https://crm.nestlechinese.com'
USER_URL = BASE + '/openapi/member/api/User/GetUserInfo'
TASK_LIST_URL = BASE + '/openapi/activityservice/api/task/getlist'
TASK_DO_URL = BASE + '/openapi/activityservice/api/task/add'
BALANCE_URL = BASE + '/openapi/pointsservice/api/Points/getuserbalance'
TIMEOUT = 20
MAX_TASK = 15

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
    out = []
    for line in raw.replace('&', '\n').replace('#', '\n').split('\n'):
        line = line.strip()
        if not line:
            continue
        if line.lower().startswith('bearer '):
            line = line[7:].strip()
        out.append(line)
    return [x for x in out if x]


def call(session, method, url, token, **kw):
    kw.setdefault('timeout', TIMEOUT)
    kw.setdefault('headers', {
        'User-Agent': UA,
        'Content-Type': 'application/json',
        'authorization': token,
    })
    try:
        r = session.request(method, url, **kw)
        if r.status_code >= 400:
            return {'errcode': r.status_code, 'errmsg': 'HTTP %d' % r.status_code}
        return r.json()
    except Exception as e:
        return {'errcode': -1, 'errmsg': str(e)}


def is_ok(d):
    if not isinstance(d, dict):
        return False, ''
    # 该站用 errcode，200 表示成功
    if 'errcode' in d:
        return str(d.get('errcode')) == '200', d.get('errmsg') or ''
    for k in ('code', 'retCode', 'resultCode'):
        if str(d.get(k)) in ('0', '200'):
            return True, d.get('msg') or d.get('message') or ''
    if d.get('success') is True:
        return True, d.get('message') or ''
    return False, d.get('msg') or d.get('message') or ''


def run_account(token, index):
    session = requests.Session()
    session.trust_env = False
    lines, ok = [], True
    try:
        # 1. 用户信息（兼作 token 校验）
        time.sleep(random.uniform(0.5, 1.5))
        u = call(session, 'GET', USER_URL, token)
        good, msg = is_ok(u)
        if not good:
            return False, '登录失效: %s（authorization 可能过期）' % (msg or '')

        # 2. 任务列表
        time.sleep(random.uniform(0.8, 1.5))
        tl = call(session, 'POST', TASK_LIST_URL, token, json={})
        good, msg = is_ok(tl)
        if not good:
            return False, '获取任务列表失败: %s' % (msg or '')

        tasks = tl.get('data') or []
        if not isinstance(tasks, list):
            tasks = []
        lines.append('任务数: %d' % len(tasks))

        # 3. 逐个完成
        done, fail = 0, 0
        for t in tasks[:MAX_TASK]:
            guid = t.get('task_guid') if isinstance(t, dict) else None
            title = (t.get('task_title') if isinstance(t, dict) else '') or guid or '?'
            if not guid:
                continue
            time.sleep(random.uniform(2, 2.5))
            r = call(session, 'POST', TASK_DO_URL, token, json={'task_guid': guid})
            g2, m2 = is_ok(r)
            if g2:
                done += 1
                lines.append('  任务[%s] 完成' % title)
            else:
                fail += 1
                lines.append('  任务[%s] 跳过: %s' % (title, m2 or ''))
        lines.insert(1, '任务完成: %d 成功 / %d 跳过' % (done, fail))

        # 4. 积分
        time.sleep(random.uniform(0.8, 1.5))
        b = call(session, 'POST', BALANCE_URL, token, json={})
        g3, _ = is_ok(b)
        if g3:
            dd = b.get('data')
            pts = ''
            if isinstance(dd, dict):
                pts = dd.get('balance') or dd.get('points') or dd.get('integral') or ''
            elif dd is not None:
                pts = dd
            if pts != '':
                lines.append('当前积分: %s' % pts)

        return True, '\n'.join(lines)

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
