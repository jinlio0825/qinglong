# -*- coding: utf-8 -*-
"""
name: 奈雪的茶 每日签到
cron: 30 9 * * *

奈雪的茶点单小程序每日签到，连续签到得饮品券。

功能:
1. 查询用户信息 (GET /user/base-userinfo)
2. 查询本月签到记录 (POST /user/sign/records)
3. 签到 (POST /user/sign/save)

依赖: pip install requests

环境变量:
    NAIXUE_ACCOUNTS   必填, 多账号用换行或 # 分隔
        格式: Authorization（注意：要删掉前缀 "Bearer "）
        获取方式: 抓包「奈雪的茶」小程序 tm-api.pin-dao.cn 域名请求，
                 取请求头 Authorization 的值，去掉 Bearer 前缀

示例:
    export NAIXUE_ACCOUNTS="abc123token"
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

SITE_NAME = '奈雪的茶'
ENV_KEY = 'NAIXUE_ACCOUNTS'
BASE = 'https://tm-web.pin-dao.cn'
INFO_URL = BASE + '/user/base-userinfo'
RECORD_URL = BASE + '/user/sign/records'
SIGN_URL = BASE + '/user/sign/save'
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
        if not line:
            continue
        if line.lower().startswith('bearer '):
            line = line[7:].strip()
        out.append(line)
    return [x for x in out if x]


def call(session, method, url, token, **kw):
    kw.setdefault('timeout', TIMEOUT)
    h = {
        'User-Agent': UA,
        'Content-Type': 'application/json',
        'Authorization': token,
    }
    kw.setdefault('headers', h)
    try:
        r = session.request(method, url, **kw)
        if r.status_code >= 400:
            return {'code': r.status_code, 'message': 'HTTP %d' % r.status_code}
        return r.json()
    except Exception as e:
        return {'code': -1, 'message': str(e)}


def is_ok(d):
    if not isinstance(d, dict):
        return False, ''
    if str(d.get('code')) in ('0', '200'):
        return True, d.get('message') or d.get('msg') or ''
    if d.get('success') is True:
        return True, d.get('message') or ''
    return False, d.get('message') or d.get('msg') or ''


def run_account(token, index):
    session = requests.Session()
    session.trust_env = False
    lines, ok = [], True
    try:
        now = datetime.now()
        first = now.replace(day=1)
        sign_date = first.strftime('%Y-%m-%d')
        start_date = now.strftime('%Y-%m-%d')

        # 1. 用户信息
        time.sleep(random.uniform(0.5, 1.5))
        info = call(session, 'GET', INFO_URL, token)
        g, m = is_ok(info)
        if not g:
            return False, '登录失效: %s（Authorization 可能过期）' % (m or '')
        d = info.get('data')
        if isinstance(d, dict):
            nm = d.get('nickName') or d.get('nickname') or d.get('mobile') or ''
            if nm:
                lines.append('用户: %s' % nm)

        # 2. 签到记录
        time.sleep(random.uniform(0.8, 1.5))
        rec = call(session, 'POST', RECORD_URL, token,
                   json={'signDate': sign_date, 'startDate': start_date})
        g2, m2 = is_ok(rec)
        sign_count = ''
        if g2:
            rd = rec.get('data')
            if isinstance(rd, dict):
                sign_count = rd.get('signCount') or ''
                if sign_count != '':
                    lines.append('本月已签: %s 天' % sign_count)
        else:
            lines.append('签到记录: %s' % (m2 or '查询失败'))

        # 3. 签到
        time.sleep(random.uniform(0.8, 1.5))
        sg = call(session, 'POST', SIGN_URL, token, json={})
        g3, m3 = is_ok(sg)
        if g3:
            lines.append('签到: 成功%s' % ((' ' + m3) if m3 else ''))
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
