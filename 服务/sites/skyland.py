# -*- coding: utf-8 -*-
"""
name: 森空岛 游戏签到
cron: 0 8 * * *

森空岛（鹰角网络）明日方舟 / 终末地每日签到。

流程:
1. token → grant code (as.hypergryph.com)
2. grant code → cred (zonai.skland.com)
3. 查绑定角色列表
4. 逐角色签到（明日方舟 / 终末地）

依赖: pip install requests

环境变量:
    SKLAND_ACCOUNTS   必填, 多账号用换行分隔
        格式: token#dId
        两个字段用 # 分隔

        token  森空岛登录令牌
        dId    设备 ID（数美设备指纹，抓包可得）

    获取方式:
        抓包森空岛 App 任一 as.hypergryph.com 请求
        取请求头 dId，以及登录后拿到的 token

示例:
    export SKLAND_ACCOUNTS="abc123token#device-id"

签名说明:
    timestamp = 服务器时间 - 2
    header_ca = {"platform":"3","timestamp":..,"dId":..,"vName":"1.0.0"}
    raw = path + body/query + timestamp + json(header_ca)
    sign = MD5( HMAC-SHA256(raw, token) )
    全部由脚本自动完成，只需提供 token 和 dId。
"""

import os
import sys
import json
import time
import hmac
import hashlib
import random
import traceback
from urllib import parse

try:
    import requests
except ImportError:
    print('缺少依赖: pip install requests')
    sys.exit(1)

SITE_NAME = '森空岛'
APP_CODE = '4ca99fa6b56cc2ba'
GRANT_URL = 'https://as.hypergryph.com/user/oauth2/v2/grant'
CRED_URL = 'https://zonai.skland.com/web/v1/user/auth/generate_cred_by_code'
BIND_URL = 'https://zonai.skland.com/api/v1/game/player/binding'
ATTEND_URL = 'https://zonai.skland.com/api/v1/game/attendance'
ENDFIELD_URL = 'https://zonai.skland.com/web/v1/game/endfield/attendance'
TIMEOUT = 25

UA = ('Mozilla/5.0 (Linux; Android 12; SM-A5560 Build/V417IR; wv) '
      'AppleWebKit/537.36 (KHTML, like Gecko) Version/4.0 '
      'Chrome/101.0.4951.61 Safari/537.36; SKLand/1.52.1')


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
        if not line:
            continue
        p = line.split('#')
        if len(p) < 2 or not p[0].strip() or not p[1].strip():
            print('[跳过] 格式错误（需 token#dId）: %s' % mask(line))
            continue
        out.append({'token': p[0].strip(), 'dId': p[1].strip()})
    return out


def make_sign(path, body_or_query, token, d_id):
    """生成 sign 与 header_ca"""
    ts = str(int(time.time()) - 2)
    header_ca = {'platform': '3', 'timestamp': ts,
                 'dId': d_id, 'vName': '1.0.0'}
    header_str = json.dumps(header_ca, separators=(',', ':'))
    raw = path + body_or_query + ts + header_str
    h = hmac.new(token.encode(), raw.encode(), hashlib.sha256).hexdigest()
    return hashlib.md5(h.encode()).hexdigest(), header_ca


def sign_headers(url, method, body, token, d_id, cred):
    parsed = parse.urlparse(url)
    if method.lower() == 'get':
        sign, ca = make_sign(parsed.path, parsed.query, token, d_id)
    else:
        bs = json.dumps(body) if body else ''
        sign, ca = make_sign(parsed.path, bs, token, d_id)
    return {
        'cred': cred,
        'User-Agent': UA,
        'Accept-Encoding': 'gzip',
        'Connection': 'close',
        'X-Requested-With': 'com.hypergryph.skland',
        'sign': sign,
        **ca,
    }


def call(session, method, url, **kw):
    kw.setdefault('timeout', TIMEOUT)
    try:
        r = session.request(method, url, **kw)
        if r.status_code >= 400:
            return {'status': -1, 'msg': 'HTTP %d' % r.status_code}
        return r.json()
    except Exception as e:
        return {'status': -1, 'msg': str(e)}


def run_account(a, index):
    session = requests.Session()
    session.trust_env = False
    lines, ok = [], True
    token, d_id = a['token'], a['dId']
    try:
        base_h = {
            'User-Agent': UA,
            'Accept-Encoding': 'gzip',
            'Connection': 'close',
            'dId': d_id,
            'X-Requested-With': 'com.hypergryph.skland',
        }

        # 1. grant code
        time.sleep(random.uniform(0.5, 1.2))
        g = call(session, 'POST', GRANT_URL,
                 headers=base_h,
                 json={'appCode': APP_CODE, 'token': token, 'type': 0})
        if g.get('status') != 0:
            return False, '获取 grant code 失败: %s（token 可能失效）' % (
                g.get('msg') or g.get('message') or '未知')
        grant_code = (g.get('data') or {}).get('code')
        if not grant_code:
            return False, 'grant code 为空'

        # 2. cred
        time.sleep(random.uniform(0.6, 1.2))
        c = call(session, 'POST', CRED_URL, headers=base_h,
                 json={'code': grant_code, 'kind': 1})
        if c.get('code') != 0:
            return False, '获取 cred 失败: %s' % (
                c.get('message') or c.get('msg') or '未知')
        cred_data = c.get('data') or {}
        cred = cred_data.get('cred') or cred_data.get('token')
        if not cred:
            return False, 'cred 为空'
        lines.append('登录: 成功')

        # 3. 绑定角色
        time.sleep(random.uniform(0.8, 1.5))
        bh = sign_headers(BIND_URL, 'get', None, token, d_id, cred)
        b = call(session, 'GET', BIND_URL, headers=bh)
        if b.get('code') != 0:
            msg = b.get('message') or ''
            if '未登录' in msg:
                return False, '登录失效: %s（需重新获取 token）' % msg
            return False, '获取角色列表失败: %s' % (msg or '未知')

        app_list = (b.get('data') or {}).get('list') or []
        chars = []
        for app in app_list:
            for ch in (app.get('bindingList') or []):
                if not ch.get('uid'):
                    continue
                chars.append({
                    'uid': ch.get('uid'),
                    'gameId': ch.get('gameId') or app.get('appCode'),
                    'nickName': ch.get('nickName') or '',
                    'gameName': app.get('appName') or '明日方舟',
                    'channelName': ch.get('channelName') or '',
                })
        if not chars:
            return False, '未找到绑定角色（请先在森空岛绑定游戏账号）'
        lines.append('角色: %d 个' % len(chars))

        # 4. 逐角色签到
        done, skip = 0, 0
        for ch in chars:
            time.sleep(random.uniform(1, 1.8))
            body = {'gameId': ch['gameId'], 'uid': ch['uid']}
            h = sign_headers(ATTEND_URL, 'post', body, token, d_id, cred)
            r = call(session, 'POST', ATTEND_URL, headers=h, json=body)
            name = '[%s] %s' % (ch['gameName'], ch['nickName'] or ch['uid'])
            if r.get('code') == 0:
                awards = (r.get('data') or {}).get('awards') or []
                txt = ''.join('%sx%s' % (a.get('resource', {}).get('name', ''),
                                         a.get('count', 1)) for a in awards)
                lines.append('  %s 成功 %s' % (name, txt))
                done += 1
            else:
                m = r.get('message') or ''
                if any(w in m for w in ('已签', '重复', '已完成')):
                    lines.append('  %s 今日已签' % name)
                    done += 1
                else:
                    lines.append('  %s 失败: %s' % (name, m or '未知'))
                    skip += 1
                    ok = False

        # 5. 终末地（存在角色时尝试）
        try:
            time.sleep(random.uniform(1, 1.6))
            eh = sign_headers(ENDFIELD_URL, 'post', None, token, d_id, cred)
            eh['Content-Type'] = 'application/json'
            e = call(session, 'POST', ENDFIELD_URL, headers=eh, json={})
            if e.get('code') == 0:
                lines.append('  终末地: 签到成功')
        except Exception:
            pass

        lines.insert(1, '签到: %d 成功 / %d 跳过' % (done, skip))
        return ok, '\n'.join(lines)

    except Exception as e:
        return False, '异常 %s: %s' % (type(e).__name__, e)
    finally:
        session.close()


def main():
    raw = (os.getenv('SKLAND_ACCOUNTS') or '').strip()
    if not raw:
        print('未配置 SKLAND_ACCOUNTS，退出')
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
