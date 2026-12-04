# -*- coding: utf-8 -*-
"""
name: 香蕉视频 签到
cron: 45 10 * * *

香蕉视频 App 每日签到得金币。账号密码登录，无需扫码。

功能:
1. 账号密码登录 (POST /login) → 取 X-Cookie-Auth
2. 查询用户信息 (GET /ucp/index)
3. 每日签到 (POST /ucp/task/sign)

依赖: pip install requests

环境变量:
    BANANA_ACCOUNTS   必填, 多账号用换行或 & 分隔
        格式: 手机号#密码
        两个字段用 # 分隔

示例:
    export BANANA_ACCOUNTS="18888888888#mypassword"

说明:
    - 原标注「扫码」有误，实际是手机号+密码登录
    - 脚本只做登录 + 签到 + 用户信息，不含收藏/下载/观影等任务
      （那些涉及内容浏览，风险与收益不匹配，故不实现）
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

SITE_NAME = '香蕉视频'
BASE = 'https://mgcrjh.ipajx0.cc'
LOGIN_URL = BASE + '/login'
INFO_URL = BASE + '/ucp/index'
SIGN_URL = BASE + '/ucp/task/sign'
TIMEOUT = 25

UA = ('Mozilla/5.0 (Linux; Android 13; SM-G9910) AppleWebKit/537.36 '
      '(KHTML, like Gecko) Chrome/119.0.0.0 Mobile Safari/537.36')


def notify(title, content):
    try:
        from notify import send
        send(title, content)
    except Exception:
        print('[通知] 未加载 notify 模块，跳过')


def mask(s):
    s = str(s or '')
    return s[:4] + '****' if len(s) > 7 else '***'


def parse_accounts(raw):
    out = []
    for line in raw.replace('&', '\n').split('\n'):
        line = line.strip()
        if not line:
            continue
        p = line.split('#')
        if len(p) < 2 or not p[0].strip() or not p[1].strip():
            print('[跳过] 格式错误（需 手机号#密码）: %s' % mask(line))
            continue
        out.append({'phone': p[0].strip(), 'pwd': p[1].strip()})
    return out


def base_headers():
    return {
        'User-Agent': UA,
        'Accept': 'application/json, text/plain, */*',
    }


def call(session, method, url, headers, **kw):
    kw.setdefault('timeout', TIMEOUT)
    try:
        r = session.request(method, url, headers=headers, **kw)
        if r.status_code >= 400:
            return {'retcode': r.status_code, 'errmsg': 'HTTP %d' % r.status_code}
        return r.json()
    except Exception as e:
        return {'retcode': -1, 'errmsg': str(e)}


def dig(d, *keys, default=None):
    cur = d
    for k in keys:
        if isinstance(cur, dict):
            cur = cur.get(k)
        else:
            return default
        if cur is None:
            return default
    return cur


def run_account(a, index):
    session = requests.Session()
    session.trust_env = False
    h = base_headers()
    lines, ok = [], True
    try:
        # 1. 登录
        time.sleep(random.uniform(0.5, 1.2))
        form = 'logintype=0&mobiprefix=86&mobi=%s&password=%s' % (
            a['phone'], a['pwd'])
        h['Content-Type'] = 'application/x-www-form-urlencoded'
        lg = call(session, 'POST', LOGIN_URL, h, data=form)
        if str(lg.get('retcode')) != '0':
            return False, '登录失败: %s（账号密码可能错误）' % (
                lg.get('errmsg') or lg.get('msg') or '未知')
        auth = dig(lg, 'data', 'xxx_api_auth')
        if not auth:
            return False, '登录未返回认证信息'
        h['X-Cookie-Auth'] = auth
        h['Content-Type'] = 'application/json'
        lines.append('登录: 成功')

        # 2. 用户信息
        time.sleep(random.uniform(0.6, 1.2))
        ui = call(session, 'GET', INFO_URL, h)
        if str(ui.get('retcode')) == '0':
            nick = dig(ui, 'data', 'user', 'username') or ''
            coin = dig(ui, 'data', 'user', 'coin') or ''
            bits = []
            if nick:
                bits.append(str(nick))
            if coin != '':
                bits.append('金币 %s' % coin)
            if bits:
                lines.append('用户: ' + ' / '.join(bits))

        # 3. 签到
        time.sleep(random.uniform(0.8, 1.5))
        sg = call(session, 'POST', SIGN_URL, h, json={})
        m = sg.get('errmsg') or sg.get('msg') or ''
        if str(sg.get('retcode')) == '0':
            gain = dig(sg, 'data', 'taskdone') or ''
            lines.append('签到: 成功%s' % ((' 金币+%s' % gain) if gain != '' else ''))
        elif any(w in str(m) for w in ('已签', '重复', '已完成')):
            lines.append('签到: 今日已签到')
        else:
            lines.append('签到: 失败 %s' % (m or '未知'))
            ok = False

        return ok, '\n'.join(lines)

    except Exception as e:
        return False, '异常 %s: %s' % (type(e).__name__, e)
    finally:
        session.close()


def main():
    raw = (os.getenv('BANANA_ACCOUNTS') or '').strip()
    if not raw:
        print('未配置 BANANA_ACCOUNTS，退出')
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
        block = '账号%d [%s]\n%s' % (i, mask(a['phone']), msg)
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
