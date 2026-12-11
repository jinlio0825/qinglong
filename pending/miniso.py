# -*- coding: utf-8 -*-
"""
name: 名创优品 潮玩签到
cron: 22 9 * * *
名创优品（MINISO）微信小程序潮玩签到。登录体用 AES-128-CBC 加密，
所有请求带 MD5 签名。

流程:
    YYB 取码 -> AES-128-CBC 登录换 skey/openid/unionid/uid
    -> 查签到任务详情 -> 领奖

依赖: pip install requests pycryptodome

环境变量:
    MINISO_ACCOUNTS   必填, 多账号用换行分隔
        格式: YYB地址@账号ref

    可选:
    YYB_API_KEY       取码服务 Bearer Token
    MINISO_ACTIVITY   签到活动 ID，默认 18
    MINISO_STORE_ID   门店 ID，默认 Z6XV

示例:
    export MINISO_ACCOUNTS="10.0.0.1:8088@user1"

签名说明:
    - 登录：signature = MD5(prefix + timestamp + '#' + nonce)（大写）
    - 业务：signature = MD5(sign_base + timestamp + nonce)
        其中 sign_base 对 GET 是请求路径，对 POST 是请求体 JSON
"""

import os
import sys
import json
import time
import random
import hashlib
import traceback
from dataclasses import dataclass
from urllib.parse import quote

try:
    import requests
    from Crypto.Cipher import AES
    from Crypto.Util.Padding import pad
except ImportError:
    print('缺少依赖: pip install requests pycryptodome')
    sys.exit(1)

SITE_NAME = '名创优品'
APPID = 'wx2a212470bade49bf'
AES_KEY_HEX = '0f9f8b1e791f754d2ded9dfb38a4b628'
AES_IV_HEX = '31323334353637383930313233343535'
SIGN_PREFIX = '#storeexpress1.0#ffe232&t%4df!67sx55eas#'
LOGIN_URL = 'https://cdn-storeexpress.miniso.com/wechat/login'
API = 'https://api-saas.miniso.com/task-manage-platform'
ACTIVITY_ID = int(os.getenv('MINISO_ACTIVITY', '18') or 18)
STORE_ID = os.getenv('MINISO_STORE_ID', 'Z6XV')
TIMEOUT = 30

UA = ('Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 '
      '(KHTML, like Gecko) Chrome/132.0.0.0 Safari/537.36 '
      'MicroMessenger/7.0.20.1781 NetType/WIFI '
      'MiniProgramEnv/Windows WindowsWechat XWEB/19339')


def notify(title, content):
    try:
        from notify import send
        send(title, content)
    except Exception:
        print('[通知] 未加载 notify 模块，跳过')


def mask(s):
    s = str(s or '')
    return s[:4] + '***' if len(s) > 6 else '***'


@dataclass
class Entry:
    endpoint: str
    ref: str


def parse_accounts(raw):
    out = []
    for line in raw.replace('&', '\n').split('\n'):
        line = line.strip()
        if not line:
            continue
        ep, sep, ref = line.rpartition('@')
        if not sep or not ep or not ref:
            print('[跳过] 格式错误（需 地址@账号ref）: %s' % mask(line))
            continue
        out.append(Entry(endpoint=ep.rstrip('/'), ref=ref))
    return out


def md5_upper(s):
    return hashlib.md5(s.encode('utf-8')).hexdigest().upper()


def rand_nonce(n=16):
    import string
    return ''.join(random.choices(string.ascii_letters + string.digits, k=n))


def encrypt_login(plain):
    key = bytes.fromhex(AES_KEY_HEX)
    iv = bytes.fromhex(AES_IV_HEX)
    return AES.new(key, AES.MODE_CBC, iv).encrypt(
        pad(plain.encode(), AES.block_size)).hex()


def fetch_code(entry, appid=APPID):
    ep = entry.endpoint
    if not ep.startswith(('http://', 'https://')):
        ep = 'http://' + ep
    h = {'Content-Type': 'application/json'}
    key = (os.getenv('YYB_API_KEY') or os.getenv('YYB_PROTOCOL_TOKEN') or '').strip()
    if key:
        h['Authorization'] = 'Bearer %s' % key

    s = requests.Session()
    s.trust_env = False
    for path in ('/wxapp/getCode', '/wx/code'):
        try:
            r = s.post(ep + path, json={'ref': entry.ref, 'app_id': appid},
                       headers=h, timeout=TIMEOUT)
            b = r.json()
            for k in ('code', 'wx_code', 'login_code'):
                v = b.get(k)
                if isinstance(v, str) and v and v not in ('0', 'null', 'invalid'):
                    return v
            d = b.get('data')
            if isinstance(d, dict):
                for k in ('code', 'wx_code', 'login_code'):
                    v = d.get(k)
                    if isinstance(v, str) and v:
                        return v
        except Exception:
            continue
    return None


def login_headers():
    ts = str(int(time.time() * 1000))
    nonce = rand_nonce()
    return {
        'content-type': 'application/json',
        'version': 'storeexpress1.0',
        'tenant-code': 'MINISO',
        'can-flash-send': 'false',
        'content-sceneid': '1027',
        'x-client-source': 'MINISO_WX_MINI',
        'content-longitude': '[object Undefined]',
        'content-latitude': '[object Undefined]',
        'content-weappcode': '',
        'content-appcode': '',
        'content-uid': '',
        'content-skey': '',
        'content-openid': '',
        'content-unionid': '',
        'content-pagetype': quote('首页'),
        'content-pagename': quote('首页'),
        'nonce': nonce,
        'time': ts,
        'signature': md5_upper('%s%s#%s' % (SIGN_PREFIX, ts, nonce)),
        'charset': 'utf-8',
        'referer': 'https://servicewechat.com/%s/1110/page-frame.html' % APPID,
        'user-agent': UA,
    }


def login_by_code(session, code):
    plain = json.dumps({'code': code, 'appid': APPID, 'isreturnuserinfo': 1},
                       separators=(',', ':'))
    r = session.post(LOGIN_URL, data=encrypt_login(plain),
                     headers=login_headers(), timeout=TIMEOUT)
    body = r.json()
    d = body.get('data') if isinstance(body, dict) else None
    if int(body.get('code') or 0) != 200 or not isinstance(d, dict) or not d.get('skey'):
        raise RuntimeError('登录失败: %s'
                           % (body.get('message') or body.get('msg') or '未返回 skey'))
    return {
        'skey': str(d.get('skey') or ''),
        'openid': str(d.get('openid') or ''),
        'unionid': str(d.get('unionid') or ''),
        'uid': str(d.get('uid') or ''),
        'storeId': STORE_ID,
    }


def biz_headers(auth, sign_base):
    ts = str(int(time.time() * 1000))
    nonce = rand_nonce()
    return {
        'Host': 'api-saas.miniso.com',
        'content-type': 'application/json',
        'version': 'storeexpress1.0',
        'tenant-code': 'MINISO',
        'tenant': 'MINISO',
        'x-mi-version': '5.1.64',
        'x-client-source': 'MINISO_WX_MINI',
        'content-weappcode': '52',
        'content-appcode': '51',
        'content-sceneid': '1256',
        'content-pagetype': quote('潮玩签到页面'),
        'content-pagename': quote('潮玩签到页面'),
        'x-mi-store-id': auth.get('storeId') or STORE_ID,
        'content-skey': auth.get('skey', ''),
        'content-openid': auth.get('openid', ''),
        'content-unionid': auth.get('unionid', ''),
        'content-uid': auth.get('uid', ''),
        'content-latitude': '[object Undefined]',
        'content-longitude': '[object Undefined]',
        'x-mi-city': '',
        'user-agent': UA,
        'accept': '*/*',
        'referer': 'https://servicewechat.com/%s/1084/page-frame.html' % APPID,
        'can-flash-send': 'true',
        'time': ts,
        'nonce': nonce,
        'signature': md5_upper(sign_base + ts + nonce),
    }


def api_get(session, path, sign_base, auth):
    r = session.get(API + path, headers=biz_headers(auth, sign_base),
                    timeout=TIMEOUT)
    return r.json()


def api_post(session, path, body, auth):
    payload = json.dumps(body, separators=(',', ':'))
    r = session.post(API + path, data=payload,
                     headers=biz_headers(auth, payload), timeout=TIMEOUT)
    return r.json()


def run_account(entry, index):
    session = requests.Session()
    session.trust_env = False
    lines, ok = [], True
    try:
        # 1. 取码
        time.sleep(random.uniform(0.5, 1.2))
        code = fetch_code(entry)
        if not code:
            return False, '取码失败（检查 YYB 服务地址与 ref）'
        lines.append('取码: 成功')

        # 2. 登录
        time.sleep(random.uniform(0.6, 1.2))
        auth = login_by_code(session, code)
        lines.append('登录: 成功')

        # 3. 签到详情
        time.sleep(random.uniform(0.8, 1.5))
        detail = api_get(session,
                         '/api/activity/signInTask/taskDetail?activityId=%d' % ACTIVITY_ID,
                         'signInTaskDetail%d' % ACTIVITY_ID, auth)
        if int(detail.get('code') or 0) != 200:
            msg = detail.get('message') or detail.get('msg') or ''
            if any(w in msg for w in ('登录', '未授权', 'skey', '失效')):
                return False, '登录态失效: %s' % msg
            return False, '签到详情失败: %s' % (msg or '未知错误')

        task = detail.get('data') or {}
        task_id = task.get('taskId')
        if task_id is None:
            return False, '签到任务不存在（activityId 可能已更新）'

        days = int(task.get('signInFinishDays') or 0)
        if int(task.get('todaySignInFinishFlag') or 0) == 1:
            lines.append('今日状态: 已签到（连续 %d 天）' % days)
            return True, '\n'.join(lines)
        lines.append('今日状态: 未签到（连续 %d 天）' % days)

        # 4. 领奖
        time.sleep(random.uniform(0.8, 1.5))
        res = api_post(session, '/api/activity/signInTask/award/receive',
                       {'activityId': str(ACTIVITY_ID), 'taskId': task_id}, auth)
        if int(res.get('code') or 0) == 200 and res.get('success') is not False:
            lines.append('签到: 成功（连续 %d 天）' % (days + 1))
        else:
            msg = str(res.get('message') or res.get('msg') or '')
            if any(w in msg for w in ('已签', '签到过', '重复', '已完成', '已领取')):
                lines.append('签到: 今日已签到')
            else:
                lines.append('签到: 失败 %s' % (msg or '未知错误'))
                ok = False

        return ok, '\n'.join(lines)

    except Exception as e:
        return False, '异常 %s: %s' % (type(e).__name__, e)
    finally:
        session.close()


def main():
    raw = (os.getenv('MINISO_ACCOUNTS') or '').strip()
    if not raw:
        print('未配置 MINISO_ACCOUNTS，退出')
        return 0
    accounts = parse_accounts(raw)
    if not accounts:
        print('没有有效账号配置')
        return 1

    print('%s：共 %d 个账号（活动 %d）\n' % (SITE_NAME, len(accounts), ACTIVITY_ID))
    results, ok_cnt = [], 0
    for i, e in enumerate(accounts, 1):
        good, msg = run_account(e, i)
        ok_cnt += 1 if good else 0
        block = '账号%d [%s]\n%s' % (i, mask(e.ref), msg)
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
