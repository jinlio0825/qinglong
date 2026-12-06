# -*- coding: utf-8 -*-
"""
name: 健达福利社 签到+抽奖
cron: 20 9 * * *

健达（Kinder）福利社小程序每日签到、抽奖与积分查询。

功能:
1. 每日签到 (POST /boss/boss/kinder/interaction/signin/record/create)
2. 幸运抽奖 (POST /boss/boss/lottery/v1/record/create)
3. 查询积分 (GET /boss/boss/scrm/member/point/get)

依赖: pip install requests

环境变量:
    KUMI_ACCOUNTS   必填, 多账号用换行或 # 分隔
        格式: KUMI-TOKEN&PROJECT-ID
        两个值用 & 连接

        KUMI-TOKEN   抓包请求头 KUMI-TOKEN
        PROJECT-ID   抓包请求头 PROJECT-ID

    获取方式:
        抓包「健达福利社」小程序任一 mole.ferrero.com.cn 请求，
        从请求头复制 KUMI-TOKEN 与 PROJECT-ID。

    多账号写法:
        token1&proj1
        token2&proj2

示例:
    export KUMI_ACCOUNTS="abc123&proj456"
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

SITE_NAME = 'vx健达福利社'
ENV_KEY = 'KUMI_ACCOUNTS'
BASE = 'https://mole.ferrero.com.cn/boss/boss'
SIGN_URL = BASE + '/kinder/interaction/signin/record/create'
LOTTERY_URL = BASE + '/lottery/v1/record/create'
POINT_URL = BASE + '/scrm/member/point/get'
LOTTERY_ID = 'ffffffffcb57dfb0ffffffffee417c91'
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
    """KUMI-TOKEN&PROJECT-ID，多账号换行或 #"""
    out = []
    for line in raw.replace('#', '\n').split('\n'):
        line = line.strip()
        if not line:
            continue
        p = line.split('&')
        if len(p) < 2:
            print('[跳过] 格式错误（需 TOKEN&PROJECT-ID）: %s' % mask(line))
            continue
        out.append({'token': p[0].strip(), 'project': p[1].strip()})
    return out


def headers_of(a):
    return {
        'User-Agent': UA,
        'Content-Type': 'application/json',
        'KUMI-TOKEN': a['token'],
        'PROJECT-ID': a['project'],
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
    for k in ('success', 'ok'):
        if d.get(k) is True:
            return True
    for k in ('code', 'retCode', 'resultCode'):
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
            lines.append('签到: %s' % (m1 or '成功'))
        else:
            lines.append('签到: 失败 %s' % (m1 or d1))
            ok = False

        time.sleep(random.uniform(1, 2))

        # 2. 抽奖
        d2 = call(session, 'POST', LOTTERY_URL, a,
                  json={'lotteryId': LOTTERY_ID})
        m2 = msg_of(d2)
        if is_ok(d2):
            prize = ''
            dd = d2.get('data')
            if isinstance(dd, dict):
                prize = dd.get('prizeName') or dd.get('name') or ''
            lines.append('抽奖: 成功 %s' % prize)
        else:
            lines.append('抽奖: %s' % (m2 or '无次数'))

        time.sleep(random.uniform(0.5, 1.5))

        # 3. 积分
        d3 = call(session, 'GET', POINT_URL, a)
        if is_ok(d3):
            dd = d3.get('data')
            pts = ''
            if isinstance(dd, dict):
                pts = dd.get('point') or dd.get('points') or dd.get('integral') or ''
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
        block = '账号%d [%s]\n%s' % (i, mask(a['token']), msg)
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
