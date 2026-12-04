# -*- coding: utf-8 -*-
"""
name: 金典有机生活+ 每日签到
cron: 15 9 * * *

伊利金典「有机生活+」小程序每日签到，签到得积分。

功能:
1. 查询用户信息 (GET /gateway/api/auth/account/user/info)
2. 查询签到状态 (GET /gateway/api/member/sign/status)
3. 未签则签到 (POST /gateway/api/member/daily/sign)

依赖: pip install requests

环境变量:
    JINDIAN_ACCOUNTS   必填, 多账号用换行或 # 分隔
        格式: access-token
        获取方式: 抓包「金典有机生活+」小程序任一请求，
                 取请求头 access-token 的值

示例:
    export JINDIAN_ACCOUNTS="abc123token"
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

SITE_NAME = '金典'
ENV_KEY = 'JINDIAN_ACCOUNTS'
BASE = 'https://msmarket.msx.digitalyili.com'
STATUS_URL = BASE + '/gateway/api/member/sign/status'
SIGN_URL = BASE + '/gateway/api/member/daily/sign'
USER_URL = BASE + '/gateway/api/auth/account/user/info'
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
    out = []
    for line in raw.replace('&', '\n').replace('#', '\n').split('\n'):
        line = line.strip()
        if line:
            out.append(line)
    return out


def call(session, method, url, token, **kw):
    kw.setdefault('timeout', TIMEOUT)
    kw.setdefault('headers', {
        'User-Agent': UA,
        'Content-Type': 'application/json',
        'access-token': token,
    })
    try:
        r = session.request(method, url, **kw)
        if r.status_code >= 400:
            return {'status': False, 'message': 'HTTP %d' % r.status_code}
        return r.json()
    except Exception as e:
        return {'status': False, 'message': str(e)}


def run_account(token, index):
    session = requests.Session()
    session.trust_env = False
    lines, ok = [], True
    try:
        # 1. 用户信息（兼作 token 校验）
        time.sleep(random.uniform(0.5, 1.5))
        u = call(session, 'GET', USER_URL, token)
        if not u.get('status'):
            return False, '登录失效: %s（access-token 可能过期）' % (
                u.get('message') or u.get('msg') or '')
        nick = ''
        ud = u.get('data')
        if isinstance(ud, dict):
            nick = ud.get('nickName') or ud.get('nickname') or ud.get('phone') or ''
            lines.append('用户: %s' % (nick or '已登录'))

        # 2. 签到状态
        time.sleep(random.uniform(0.8, 1.5))
        st = call(session, 'GET', STATUS_URL, token)
        if not st.get('status'):
            return False, '查询签到状态失败: %s' % (st.get('message') or '')

        sd = st.get('data') or {}
        signed = bool(sd.get('signed'))
        if signed:
            lines.append('今日状态: 已签到')
            return True, '\n'.join(lines)
        lines.append('今日状态: 未签到')

        # 3. 签到
        time.sleep(random.uniform(0.8, 1.5))
        sg = call(session, 'POST', SIGN_URL, token, json={})
        if sg.get('status'):
            bonus = ''
            sgd = sg.get('data')
            if isinstance(sgd, dict):
                ds = sgd.get('dailySign') or {}
                bonus = ds.get('bonusPoint') or ''
            lines.append('签到: 成功%s' % ((' 积分+%s' % bonus) if bonus else ''))
            return True, '\n'.join(lines)

        msg = sg.get('message') or sg.get('msg') or ''
        if '已签' in str(msg) or '重复' in str(msg):
            lines.append('签到: 今日已签到')
            return True, '\n'.join(lines)
        lines.append('签到: 失败 %s' % (msg or sg))
        return False, '\n'.join(lines)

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
