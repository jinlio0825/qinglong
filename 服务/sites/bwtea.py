# -*- coding: utf-8 -*-
"""
name: 霸王茶姬 每日签到
cron: 32 9 * * *

霸王茶姬（qmai SaaS 平台）小程序每日签到得积分。

功能:
1. 查询会员信息 (GET /web/catering2-apiserver/crm/customer-center)
2. 查询签到记录 (POST /web/catering/integral/sign/detail)
3. 签到 (POST /web/catering/integral/sign/signIn)

依赖: pip install requests

环境变量:
    BWTEA_ACCOUNTS   必填, 多账号用换行分隔
        格式: token#id
        两个字段用 # 分隔

        token  登录令牌
        id     user.id（会员 ID）

    获取方式:
        抓包「霸王茶姬」小程序，找到
        https://webapi2.qmai.cn/web/seller/oauth/flash-sale-login
        的响应体，从中取 token 和 user.id

示例:
    export BWTEA_ACCOUNTS="abc123#456789"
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

SITE_NAME = '霸王茶姬'
ENV_KEY = 'BWTEA_ACCOUNTS'
BASE = 'https://webapi2.qmai.cn'
APPID = 'wxafec6f8422cb357b'
CUST_URL = BASE + '/web/catering2-apiserver/crm/customer-center?appid=' + APPID
DETAIL_URL = BASE + '/web/catering/integral/sign/detail'
SIGN_URL = BASE + '/web/catering/integral/sign/signIn'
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
            print('[跳过] 格式错误（需 token#id）: %s' % mask(line))
            continue
        out.append({'token': p[0].strip(), 'uid': p[1].strip()})
    return out


def headers_of(a):
    return {
        'User-Agent': UA,
        'Content-Type': 'application/json',
        'token': a['token'],
        'uid': a['uid'],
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
    if str(d.get('code')) in ('0', '200', '10000'):
        return True, d.get('msg') or d.get('message') or ''
    if d.get('success') is True:
        return True, d.get('msg') or d.get('message') or ''
    return False, d.get('msg') or d.get('message') or ''


def run_account(a, index):
    session = requests.Session()
    session.trust_env = False
    lines, ok = [], True
    try:
        today = datetime.now().strftime('%Y-%m-%d')

        # 1. 会员信息（校验 token）
        time.sleep(random.uniform(0.5, 1.5))
        cu = call(session, 'GET', CUST_URL, a)
        g, m = is_ok(cu)
        if not g:
            return False, '登录失效: %s（token 可能过期）' % (m or '')
        d = cu.get('data')
        if isinstance(d, dict):
            nm = d.get('nickName') or d.get('nickname') or d.get('name') or ''
            if nm:
                lines.append('用户: %s' % nm)

        # 2. 签到记录
        time.sleep(random.uniform(0.8, 1.5))
        det = call(session, 'POST', DETAIL_URL, a,
                   json={'appid': APPID, 'signInDateList': []})
        g2, m2 = is_ok(det)
        if g2:
            dd = det.get('data')
            dates = []
            if isinstance(dd, dict):
                dates = dd.get('signInDateList') or []
            elif isinstance(dd, list):
                dates = dd
            if isinstance(dates, list) and today in dates:
                lines.append('签到: 今日已签到')
                return True, '\n'.join(lines)

        # 3. 签到
        time.sleep(random.uniform(0.8, 1.5))
        sg = call(session, 'POST', SIGN_URL, a,
                  json={'appid': APPID, 'signInDateList': []})
        g3, m3 = is_ok(sg)
        if g3:
            gain = ''
            sd = sg.get('data')
            if isinstance(sd, dict):
                gain = sd.get('integral') or sd.get('points') or sd.get('score') or ''
            lines.append('签到: 成功%s' % ((' 积分+%s' % gain) if gain else ''))
        elif '已签' in str(m3) or '重复' in str(m3):
            lines.append('签到: 今日已签到')
        else:
            lines.append('签到: 失败 %s' % (m3 or sg))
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
    for i, a in enumerate(accounts, 1):
        good, msg = run_account(a, i)
        ok_cnt += 1 if good else 0
        block = '账号%d [%s]\n%s' % (i, mask(a['uid']), msg)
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
