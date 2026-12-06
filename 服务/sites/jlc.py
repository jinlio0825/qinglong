# -*- coding: utf-8 -*-
"""
name: 嘉立创 签到+领券
cron: 28 9 * * *

嘉立创（JLC）每日签到领积分，并领取签到券。

功能:
1. 查询个人信息 (GET /api/appPlatform/center/setting/selectPersonalInfo)
2. 查询签到配置 (GET /api/activity/sign/getCurrentUserSignInConfig)
3. 签到 (GET /api/activity/sign/signIn?source=4)
4. 领取签到券 (GET /api/activity/sign/receiveVoucher)

依赖: pip install requests

环境变量:
    JLC_ACCOUNTS   必填, 多账号用换行分隔
        格式: x-jlc-accesstoken#secretkey
        两个字段用 # 分隔

    获取方式:
        抓包「嘉立创」小程序或 m.jlc.com 网页请求，
        从请求头复制 x-jlc-accesstoken 与 secretkey。

示例:
    export JLC_ACCOUNTS="2616xx-xxx-xxx#xxxxxxxxxxxxxxx"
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

SITE_NAME = '嘉立创'
ENV_KEY = 'JLC_ACCOUNTS'
BASE = 'https://m.jlc.com'
INFO_URL = BASE + '/api/appPlatform/center/setting/selectPersonalInfo'
CONF_URL = BASE + '/api/activity/sign/getCurrentUserSignInConfig'
SIGN_URL = BASE + '/api/activity/sign/signIn?source=4'
VOUCHER_URL = BASE + '/api/activity/sign/receiveVoucher'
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
    for line in raw.replace('&', '\n').split('\n'):
        line = line.strip()
        if not line:
            continue
        p = line.split('#')
        if len(p) < 2:
            print('[跳过] 格式错误（需 token#secretkey）: %s' % mask(line))
            continue
        out.append({'token': p[0].strip(), 'secret': p[1].strip()})
    return out


def headers_of(a):
    return {
        'User-Agent': UA,
        'Content-Type': 'application/json',
        'x-jlc-accesstoken': a['token'],
        'secretkey': a['secret'],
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
        return False, ''
    if d.get('success') is True:
        return True, d.get('message') or d.get('msg') or ''
    for k in ('code', 'resultCode', 'retCode'):
        if str(d.get(k)) in ('0', '200', '20000'):
            return True, d.get('message') or d.get('msg') or ''
    return False, d.get('message') or d.get('msg') or ''


def run_account(a, index):
    session = requests.Session()
    session.trust_env = False
    lines, ok = [], True
    try:
        # 1. 个人信息（校验 token）
        time.sleep(random.uniform(0.5, 1.5))
        info = call(session, 'GET', INFO_URL, a)
        g, m = is_ok(info)
        if not g:
            return False, '登录失效: %s（token/secretkey 可能过期）' % (m or '')
        d = info.get('data')
        if isinstance(d, dict):
            nm = d.get('nickName') or d.get('userName') or d.get('mobile') or ''
            if nm:
                lines.append('用户: %s' % nm)

        # 2. 签到
        time.sleep(random.uniform(0.8, 1.5))
        sg = call(session, 'GET', SIGN_URL, a)
        g2, m2 = is_ok(sg)
        if g2:
            gain = ''
            sd = sg.get('data')
            if isinstance(sd, dict):
                gain = sd.get('integral') or sd.get('points') or sd.get('score') or ''
            lines.append('签到: 成功%s' % ((' 积分+%s' % gain) if gain else ''))
        elif '已签' in str(m2) or '重复' in str(m2):
            lines.append('签到: 今日已签到')
        else:
            lines.append('签到: 失败 %s' % (m2 or sg))
            ok = False

        time.sleep(random.uniform(0.8, 1.5))

        # 3. 领券
        v = call(session, 'GET', VOUCHER_URL, a)
        g3, m3 = is_ok(v)
        if g3:
            lines.append('领券: 成功')
        else:
            lines.append('领券: %s' % (m3 or '无可领'))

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
