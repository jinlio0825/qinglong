# -*- coding: utf-8 -*-
"""
name: 联想乐豆 签到+任务
cron: 20 10 * * *

联想会员（乐豆）App 每日签到与任务领奖。

流程:
    access_token -> ssoCheck 换 serviceToken -> 签到 -> 任务列表 -> 领奖

依赖: pip install requests pycryptodome

环境变量:
    LENOVO_ACCOUNTS   必填, 多账号用换行或 & 分隔
        格式: access_token
        获取方式: 抓包联想 App 任一 mmembership.lenovo.com.cn 请求，
                 取请求头 accesstoken 的值

示例:
    export LENOVO_ACCOUNTS="abc123token"

说明:
    signkey 是 RSA 加密的随机校验串，源码中失败时置空仍可继续，
    故本适配版做容错处理（加密失败不影响主流程）。
"""

import os
import sys
import time
import base64
import random
import traceback

try:
    import requests
except ImportError:
    print('缺少依赖: pip install requests')
    sys.exit(1)

try:
    from Crypto.PublicKey import RSA
    from Crypto.Cipher import PKCS1_v1_5
except ImportError:
    RSA = None
    PKCS1_v1_5 = None

SITE_NAME = '联想'
BASE = 'https://mmembership.lenovo.com.cn'
SSO_URL = BASE + '/member-center-api/v2/access/ssoCheck?lenovoId=&unionId=&clientId=2'
TASK_LIST_URL = BASE + '/member-hp-task-center/v1/task/getUserTaskList'
TIMEOUT = 20

PT = ['cD', 'BT', 'Uzn', 'Po', 'Luu', 'Yhc', 'Cj', 'FP', 'al', 'Tq']
HT = [
    'MFwwDQYJKoZIhvcNAQEBBQADSwAwSAJB',
    'L7qpP6mG6ZHdDKEIdTqQDo/WQ',
    '6NaWftXwOTHnnbnwUEX2/2jI4qALxRWMliYI80cszh6',
    'ySbap0KIljDCN',
    'w0CAwEAAQ==',
]

UA = ('Mozilla/5.0 (Linux; Android 10; MI 8 Lite Build/QKQ1.190910.002; wv) '
      'AppleWebKit/537.36 (KHTML, like Gecko) Version/4.0 '
      'Chrome/80.0.3987.99 Mobile Safari/537.36/lenovoofficialapp/')


def notify(title, content):
    try:
        from notify import send
        send(title, content)
    except Exception:
        print('[通知] 未加载 notify 模块，跳过')


def mask(s):
    s = str(s or '')
    return s[:6] + '***' if len(s) > 10 else '***'


def parse_accounts(raw):
    out = []
    for line in raw.replace('&', '\n').split('\n'):
        line = line.strip()
        if line:
            out.append(line)
    return out


def gen_signkey():
    """RSA 加密的随机校验串；失败返回空串（源码同款容错）"""
    if RSA is None or PKCS1_v1_5 is None:
        return ''
    key_str = ''
    for i, val in enumerate(HT):
        key_str += val + (['A', 'b', 'C', 'D', ''][i] if i < 5 else '')
    try:
        pub = RSA.import_key('-----BEGIN PUBLIC KEY-----\n%s\n-----END PUBLIC KEY-----'
                             % key_str)
        t = str(random.randint(0, 10 ** 8 - 1)).zfill(8)
        e = ''.join(PT[int(c)] for c in t)
        enc = PKCS1_v1_5.new(pub).encrypt(base64.b64encode(('%s:%s' % (t, e)).encode()))
        return base64.b64encode(enc).decode()
    except Exception:
        return ''


def base_headers(token, signkey='', servicetoken=''):
    h = {
        'User-Agent': UA + '10219183246/newversion/versioncode-1000112/',
        'accesstoken': token,
        'origin': 'https://mmembership.lenovo.com.cn',
        'servicetoken': servicetoken,
        'tenantid': '25',
        'clientid': '2',
        'x-requested-with': 'com.lenovo.club.app',
        'referer': 'https://mmembership.lenovo.com.cn/app?pmf_source=P0000005611M0002',
    }
    if signkey:
        h['signkey'] = signkey
    return h


def call(session, method, url, headers, **kw):
    kw.setdefault('timeout', TIMEOUT)
    try:
        r = session.request(method, url, headers=headers, **kw)
        if r.status_code >= 400:
            return {'code': r.status_code, 'message': 'HTTP %d' % r.status_code}
        return r.json()
    except Exception as e:
        return {'code': -1, 'message': str(e)}


def is_ok(d):
    if not isinstance(d, dict):
        return False
    for k in ('code', 'status', 'resultCode'):
        v = d.get(k)
        if str(v) in ('0', '200'):
            return True
    if d.get('success') is True:
        return True
    return False


def msg_of(d):
    if not isinstance(d, dict):
        return str(d)[:100]
    return d.get('message') or d.get('msg') or d.get('errMsg') or ''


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


def run_account(token, index):
    session = requests.Session()
    session.trust_env = False
    lines, ok = [], True
    try:
        # 1. ssoCheck 换 serviceToken
        time.sleep(random.uniform(0.5, 1.2))
        h1 = base_headers(token, gen_signkey())
        r = call(session, 'POST', SSO_URL, h1)
        if not is_ok(r):
            return False, 'ssoCheck 失败: %s（access_token 可能过期）' % (
                msg_of(r) or str(r)[:80])

        service_token = dig(r, 'data', 'serviceToken')
        lenovo_id = dig(r, 'data', 'lenovoId') or ''
        if not service_token:
            return False, 'ssoCheck 未返回 serviceToken'
        lines.append('登录: 成功')

        # 2. 签到
        h2 = base_headers(token)
        h2['servicetoken'] = service_token
        h2.pop('signkey', None)
        time.sleep(random.uniform(0.8, 1.5))
        sign_url = (BASE + '/member-hp-task-center/v1/task/checkIn'
                    '?lenovoId=%s&OSType=10011' % lenovo_id)
        sg = call(session, 'POST', sign_url, h2)
        m = msg_of(sg)
        if is_ok(sg):
            gain = ''
            d = sg.get('data')
            if isinstance(d, dict):
                gain = d.get('points') or d.get('integral') or d.get('reward') or ''
            lines.append('签到: 成功%s' % ((' +%s' % gain) if gain != '' else ''))
        elif any(w in str(m) for w in ('已签', '重复', '已完成')):
            lines.append('签到: 今日已签到')
        else:
            lines.append('签到: %s' % (m or '未返回'))
            ok = False

        # 3. 任务列表
        time.sleep(random.uniform(0.8, 1.5))
        tl = call(session, 'GET', TASK_LIST_URL, h2)
        done, skip = 0, 0
        if is_ok(tl):
            tasks = tl.get('data') or []
            for t in (tasks or [])[:20]:
                if not isinstance(t, dict):
                    continue
                if t.get('taskState') != 0 or t.get('type') == 13:
                    skip += 1
                    continue
                tid = t.get('taskId')
                if not tid:
                    continue
                time.sleep(random.uniform(1.2, 2))
                call(session, 'GET',
                     '%s/member-hp-task-center/v1/checkin/selectTaskPrize'
                     '?taskId=%s&channelId=1' % (BASE, tid), h2)
                time.sleep(random.uniform(1, 1.6))
                fr = call(session, 'GET',
                          '%s/member-hp-task-center/v1/Task/userFinishTask'
                          '?taskId=%s&channelId=1&state=1' % (BASE, tid), h2)
                if is_ok(fr):
                    done += 1
                else:
                    skip += 1
        lines.append('任务: 完成 %d / 跳过 %d' % (done, skip))

        return ok, '\n'.join(lines)

    except Exception as e:
        return False, '异常 %s: %s' % (type(e).__name__, e)
    finally:
        session.close()


def main():
    raw = (os.getenv('LENOVO_ACCOUNTS') or '').strip()
    if not raw:
        print('未配置 LENOVO_ACCOUNTS，退出')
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
