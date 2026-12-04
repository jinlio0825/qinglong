# -*- coding: utf-8 -*-
"""
name: 美的会员 每日签到
cron: 22 9 * * *

美的会员小程序每日签到领积分，并查询成长值状态。

功能:
1. 查询用户信息 (GET /next/mucuserinfo/getmucuserinfo)
2. 每日签到 (GET /my/score/create_daily_score)
3. 查询成长值状态 (GET /my/muc/get_growth_status)

依赖: pip install requests

环境变量:
    MIDEA_ACCOUNTS   必填, 多账号用换行或 # 分隔
        格式: Cookie 字符串
        获取方式: 抓包「美的会员」小程序任一 mvip.midea.cn 请求，
                 复制请求头 Cookie 的完整值

示例:
    export MIDEA_ACCOUNTS="sessionId=abc; userId=123; token=xyz"

注意:
    该站用 errcode=0 表示成功（不是 200），与其他站不同。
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

SITE_NAME = '美的会员'
ENV_KEY = 'MIDEA_ACCOUNTS'
BASE = 'https://mvip.midea.cn'
USER_URL = BASE + '/next/mucuserinfo/getmucuserinfo'
SIGN_URL = BASE + '/my/score/create_daily_score'
GROWTH_URL = BASE + '/my/muc/get_growth_status'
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
    return s[:8] + '***' if len(s) > 12 else '***'


def parse_accounts(raw):
    """每行一个完整 Cookie 串（Cookie 内部含 = 和 ; ，不能用 & # 简单切）"""
    out = []
    for line in raw.split('\n'):
        line = line.strip()
        if line:
            out.append(line)
    return out


def call(session, method, url, cookie, **kw):
    kw.setdefault('timeout', TIMEOUT)
    kw.setdefault('headers', {
        'User-Agent': UA,
        'Cookie': cookie,
        'Accept': 'application/json, text/plain, */*',
    })
    try:
        r = session.request(method, url, **kw)
        if r.status_code >= 400:
            return {'errcode': r.status_code, 'errmsg': 'HTTP %d' % r.status_code}
        return r.json()
    except Exception as e:
        return {'errcode': -1, 'errmsg': str(e)}


def is_ok(d):
    """美的用 errcode，0 为成功"""
    if not isinstance(d, dict):
        return False, ''
    if 'errcode' in d:
        return str(d.get('errcode')) == '0', d.get('errmsg') or d.get('msg') or ''
    if d.get('success') is True:
        return True, ''
    return False, d.get('msg') or d.get('message') or ''


def run_account(cookie, index):
    session = requests.Session()
    session.trust_env = False
    lines, ok = [], True
    try:
        # 1. 用户信息（兼作 Cookie 有效性校验）
        time.sleep(random.uniform(0.5, 1.5))
        u = call(session, 'GET', USER_URL, cookie)
        g1, m1 = is_ok(u)
        if not g1:
            return False, '登录失效: %s（Cookie 可能过期）' % (m1 or '')
        nick = ''
        ud = u.get('data')
        if isinstance(ud, dict):
            nick = ud.get('nickName') or ud.get('nickname') or ud.get('mobile') or ''
        lines.append('用户: %s' % (nick or '已登录'))

        # 2. 签到
        time.sleep(random.uniform(0.8, 1.5))
        s = call(session, 'GET', SIGN_URL, cookie)
        g2, m2 = is_ok(s)
        if g2:
            pts = ''
            sd = s.get('data')
            if isinstance(sd, dict):
                pts = sd.get('score') or sd.get('points') or sd.get('integral') or ''
            lines.append('签到: 成功%s' % ((' 积分+%s' % pts) if pts else ''))
        else:
            # 该站非 0 常见于「今日已签」
            lines.append('签到: 今日已签到（或 %s）' % (m2 or '已签'))

        time.sleep(random.uniform(0.8, 1.5))

        # 3. 成长值
        g3 = call(session, 'GET', GROWTH_URL, cookie)
        if isinstance(g3, dict):
            gd = g3.get('data')
            if isinstance(gd, dict):
                lv = gd.get('growthValue') or gd.get('level') or gd.get('grade') or ''
                if lv != '':
                    lines.append('成长值/等级: %s' % lv)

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
    for i, ck in enumerate(accounts, 1):
        good, msg = run_account(ck, i)
        ok_cnt += 1 if good else 0
        block = '账号%d [%s]\n%s' % (i, mask(ck), msg)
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
