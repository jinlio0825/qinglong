# -*- coding: utf-8 -*-
"""
name: 海天美味馆 签到+抽奖+积分
cron: 25 9 * * *

海天美味馆小程序每日签到、抽奖与积分查询。

功能:
1. 每日签到 (POST /buyer-api/sign/activity/sign)
2. 领取登录抽奖机会 (GET /buyer-api/lucky/task/getLoginOpporturnity/...)
3. 抽奖 (GET /buyer-api/lucky/activity/extract)
4. 兑换 (GET /buyer-api/lucky/activity/redeem)
5. 查询积分 (GET /buyer-api/members/points/current)

依赖: pip install requests

环境变量:
    HADAY_ACCOUNTS   必填, 多账号用换行或 # 分隔
        格式: Authorization&uuid
        两个值用 & 连接

        Authorization  抓包请求头 Authorization
        uuid           抓包请求头 uuid

    获取方式:
        抓包「海天美味馆」小程序任一 cmallapi.haday.cn 请求，
        从请求头复制 Authorization 与 uuid。

    多账号写法:
        auth1&uuid1
        auth2&uuid2

示例:
    export HADAY_ACCOUNTS="Bearer xxx&550e8400-e29b"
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

SITE_NAME = 'vx海天美味馆'
ENV_KEY = 'HADAY_ACCOUNTS'
BASE = 'https://cmallapi.haday.cn/buyer-api'
ACT_CODE = 'jfcj0627'
SIGN_URL = BASE + '/sign/activity/sign'
OPP_URL = BASE + '/lucky/task/getLoginOpporturnity/' + ACT_CODE
DRAW_URL = BASE + '/lucky/activity/extract?activityCode=' + ACT_CODE
REDEEM_URL = BASE + '/lucky/activity/redeem?activityCode=' + ACT_CODE
POINT_URL = BASE + '/members/points/current'
TIMEOUT = 20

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
    """Authorization&uuid，多账号换行或 #"""
    out = []
    for line in raw.replace('#', '\n').split('\n'):
        line = line.strip()
        if not line:
            continue
        p = line.split('&')
        if len(p) < 2:
            print('[跳过] 格式错误（需 Authorization&uuid）: %s' % mask(line))
            continue
        out.append({'auth': p[0].strip(), 'uuid': p[1].strip()})
    return out


def headers_of(a):
    return {
        'User-Agent': UA,
        'Content-Type': 'application/json',
        'Authorization': a['auth'],
        'uuid': a['uuid'],
    }


def call(session, method, url, a, **kw):
    kw.setdefault('timeout', TIMEOUT)
    kw.setdefault('headers', headers_of(a))
    try:
        r = session.request(method, url, **kw)
        if r.status_code >= 400:
            return {'code': r.status_code, 'msg': 'HTTP %d' % r.status_code}
        return r.json()
    except Exception as e:
        return {'code': -1, 'msg': str(e)}


def is_ok(d):
    if not isinstance(d, dict):
        return False
    if d.get('success') is True:
        return True
    for k in ('code', 'retCode', 'resultCode', 'status'):
        if str(d.get(k)) in ('0', '200', '20000'):
            return True
    return False


def msg_of(d):
    if not isinstance(d, dict):
        return str(d)[:100]
    return (d.get('msg') or d.get('message') or d.get('errorMsg')
            or d.get('error') or '')


def run_account(a, index):
    session = requests.Session()
    session.trust_env = False
    lines, ok = [], True
    try:
        # 1. 签到
        time.sleep(random.uniform(0.5, 1.5))
        d1 = call(session, 'POST', SIGN_URL, a, json={})
        m1 = msg_of(d1)
        if is_ok(d1) or '已签' in m1 or '重复' in m1:
            days = ''
            dd = d1.get('data') if isinstance(d1, dict) else None
            if isinstance(dd, dict):
                days = dd.get('sign_day_num') or ''
            lines.append('签到: %s%s' % (m1 or '成功',
                                        (' 第%s天' % days) if days else ''))
        else:
            lines.append('签到: 失败 %s' % (m1 or d1))
            ok = False

        time.sleep(random.uniform(1, 2))

        # 2. 领抽奖机会
        call(session, 'GET', OPP_URL, a)
        time.sleep(random.uniform(0.8, 1.5))

        # 3. 抽奖
        d3 = call(session, 'GET', DRAW_URL, a)
        m3 = msg_of(d3)
        if is_ok(d3):
            prize = ''
            dd = d3.get('data')
            if isinstance(dd, dict):
                prize = dd.get('prizeName') or dd.get('name') or ''
            lines.append('抽奖: 成功 %s' % prize)
            # 4. 领奖
            time.sleep(random.uniform(0.8, 1.5))
            call(session, 'GET', REDEEM_URL, a)
            lines.append('领奖: 已请求')
        else:
            lines.append('抽奖: %s' % (m3 or '无次数'))

        time.sleep(random.uniform(0.5, 1.5))

        # 5. 积分
        d5 = call(session, 'GET', POINT_URL, a)
        if is_ok(d5):
            dd = d5.get('data')
            pts = ''
            if isinstance(dd, dict):
                pts = dd.get('points') or dd.get('point') or dd.get('integral') or ''
            elif dd is not None:
                pts = dd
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
    for i, a in enumerate(accounts, 1):
        good, msg = run_account(a, i)
        ok_cnt += 1 if good else 0
        block = '账号%d [%s]\n%s' % (i, mask(a['uuid']), msg)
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
