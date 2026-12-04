# -*- coding: utf-8 -*-
"""
name: 极氪 Z-Green 签到+能量
cron: 5 8,21 * * *

极氪（Zeekr）Z-Green 绿色能量：签到、步数上报、领取能量球、领积分。

功能:
1. 每日签到 (POST /zeekrlife-mp-val/toc/v1/zgreen/center)
2. 步数上报 (POST /zeekrlife-mp-val/v1/walkData/initDayWalkData)
3. 查询不可领能量球 (GET /zeekrlife-mp-val/v1/carEnergy/getUncollectedBallsPageNew)
4. 领取能量球 (POST /zeekrlife-mp-val/v1/carEnergy/collectedAllEnergy)
5. 领取极氪积分 (POST /zeekrlife-mp-val/v1/carEnergy/collectIntegralZeekrBalls)

依赖: pip install requests

环境变量:
    ZEEKR_ACCOUNTS   必填, 多账号用换行或 & 分隔
        格式: token[#deviceId]
        token 必填，# 后为设备 ID（可选）

    可选:
    ZEEKR_APP_VERSION   默认 3.3.9
    ZEEKR_STEPS         每日上报步数，默认 12000

    获取方式:
        抓包极氪 App / Z-Green 小程序任一 api-gw-toc.zeekrlife.com 请求
        取请求头 Authorization 的值
        设备 ID 在请求头 device_id

签名说明:
    H5 签名 = SHA1( sort([SECRET, nonce, timestamp]).join('') )
    SECRET 为 App 内置常量，已内置本脚本。

示例:
    export ZEEKR_ACCOUNTS="eyJhbGciOi...#device-id-xxx"

注意:
    分时段场地（凌晨/早间/晚间）本质是同一套接口在不同时间跑，
    本脚本合并为一套，建议每天跑 2 次（早 8 点、晚 21 点）。
"""

import os
import sys
import time
import json
import base64
import hashlib
import random
import string
import traceback

try:
    import requests
except ImportError:
    print('缺少依赖: pip install requests')
    sys.exit(1)

SITE_NAME = '极氪'
ENV_KEY = 'ZEEKR_ACCOUNTS'
BASE = 'https://api-gw-toc.zeekrlife.com'
TIMEOUT = 25

# App 内置签名密钥（来自仓库 dist/zeekr.js）
SECRET = ('MIGfMA0GCSqGSIb3DQEBAQUAA4GNADCBiQKBgQCz09z6e9WOcNq+nUMX8Vq1Xe2EmJxu'
          'R3XbturefioF)E(Fl')
APP_VERSION = os.getenv('ZEEKR_APP_VERSION', '3.3.9')
STEPS = int(os.getenv('ZEEKR_STEPS', '12000') or 12000)
SUCCESS = '000000'

API = {
    'signIn': '/zeekrlife-mp-val/toc/v1/zgreen/center',
    'walkData': '/zeekrlife-mp-val/v1/walkData/initDayWalkData',
    'uncollected': '/zeekrlife-mp-val/v1/carEnergy/getUncollectedBallsPageNew',
    'claimWalk': '/zeekrlife-mp-val/v1/carEnergy/collectedAllEnergy',
    'claimIntegral': '/zeekrlife-mp-val/v1/carEnergy/collectIntegralZeekrBalls',
}
UA = ('Mozilla/5.0 (iPhone; CPU iPhone OS 18_7 like Mac OS X) '
      'AppleWebKit/605.1.15 (KHTML, like Gecko) zeekr_iOS_v' + APP_VERSION)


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
        if not p[0].strip():
            continue
        out.append({'token': p[0].strip(),
                    'deviceId': (p[1].strip() if len(p) > 1 else '')})
    return out


def sha1_hex(s):
    return hashlib.sha1(s.encode('utf-8')).hexdigest()


def rand_str(n):
    return ''.join(random.choices(string.ascii_letters + string.digits, k=n))


def build_headers(a):
    """H5 签名头：SHA1(sort([SECRET, nonce, timestamp]).join(''))"""
    ts = str(int(time.time() * 1000))
    nonce = rand_str(15)
    sign = sha1_hex(''.join(sorted([SECRET, nonce, ts])))
    return {
        'Content-Type': 'application/json',
        'Accept': 'application/json, text/plain, */*',
        'Accept-Language': 'zh-CN,zh-Hans;q=0.9',
        'Authorization': a['token'],
        'x_ca_key': 'H5-SIGN-SECRET-KEY',
        'x_ca_nonce': nonce,
        'x_ca_timestamp': ts,
        'x_ca_sign': sign,
        'WorkspaceId': 'prod',
        'Version': '2',
        'app_type': 'h5',
        'app_code': 'toc_h5_green_zeekrapp',
        'platform': '',
        'platform_h5': 'IOS',
        'risk_platform': 'h5',
        'riskTimeStamp': ts,
        'riskVersion': '1',
        'device_id': a.get('deviceId', ''),
        'x_gray_code': 'gray45',
        'AppId': 'ONEX97FB91F061405',
        'X-CORS-ONEX97FB91F061405-prod': '1',
        'Origin': 'https://activity-h5.zeekrlife.com',
        'Referer': 'https://activity-h5.zeekrlife.com/',
        'User-Agent': UA,
    }


def encode_step_secret(steps, layers=6):
    """步数字段编码：steps + '_salt' 后做 6 层 base64"""
    out = str(steps) + '_salt'
    for _ in range(layers):
        out = base64.b64encode(out.encode()).decode()
    return out


def call(session, method, path, a, body=None):
    url = BASE + path
    try:
        r = session.request(method, url,
                            headers=build_headers(a),
                            json=body if method != 'GET' else None,
                            params=None,
                            timeout=TIMEOUT)
        if r.status_code >= 400:
            return {'code': str(r.status_code), 'msg': 'HTTP %d' % r.status_code}
        return r.json()
    except Exception as e:
        return {'code': '-1', 'msg': str(e)}


def is_auth_dead(d):
    if not isinstance(d, dict):
        return False
    code = str(d.get('code'))
    if code in ('000009', '401', '403'):
        return True
    msg = str(d.get('msg') or d.get('message') or '')
    return bool(__import__('re').search(
        r'认证失败|未授权|授权失败|登录(?:已)?(?:失效|过期)|未登录|请重新登录',
        msg))


def run_account(a, index):
    session = requests.Session()
    session.trust_env = False
    lines, ok = [], True
    try:
        # 1. 签到
        time.sleep(random.uniform(0.5, 1.2))
        r = call(session, 'POST', API['signIn'], a, {})
        if is_auth_dead(r):
            return False, '认证失败: %s（token 可能过期）' % (
                r.get('msg') or r.get('code'))
        if str(r.get('code')) == SUCCESS:
            info = (r.get('data') or {}).get('signInZgreenInfo') or []
            today = next((x for x in info
                          if isinstance(x, dict)
                          and x.get('taskName') == '每日签到'), None)
            already = bool(today and today.get('taskStatus'))
            streak = next((x.get('taskName') for x in info
                           if isinstance(x, dict)
                           and str(x.get('taskName', '')).startswith('连续签到')), '')
            lines.append('签到: %s' % ('今日已签到' if already else '成功'))
            if streak:
                lines.append('  %s' % streak)
        else:
            lines.append('签到: 失败 %s' % (r.get('msg') or r.get('code')))
            ok = False

        # 2. 步数上报
        time.sleep(random.uniform(0.8, 1.5))
        wb = {'stepCounts': STEPS,
              'stepCountsSecret': encode_step_secret(STEPS),
              'sourceType': 20}
        w = call(session, 'POST', API['walkData'], a, wb)
        if str(w.get('code')) == SUCCESS:
            lines.append('步数: 已上报 %d 步' % STEPS)
        else:
            lines.append('步数: %s' % (w.get('msg') or '未上报'))

        # 3. 查能量球
        time.sleep(random.uniform(0.8, 1.5))
        uc = call(session, 'GET', API['uncollected'], a)
        balls = []
        if str(uc.get('code')) == SUCCESS:
            d = uc.get('data') or {}
            if isinstance(d, dict):
                balls = d.get('records') or d.get('list') or d.get('balls') or []
            elif isinstance(d, list):
                balls = d

        # 4. 领能量球
        got = 0
        for b in (balls or [])[:20]:
            if not isinstance(b, dict):
                continue
            bid = b.get('id')
            if not bid:
                continue
            time.sleep(random.uniform(0.8, 1.5))
            cr = call(session, 'POST', API['claimWalk'], a, {'energyIds': [bid]})
            if str(cr.get('code')) == SUCCESS:
                got += 1
        if balls:
            lines.append('能量球: 领取 %d/%d' % (got, len(balls)))

        # 5. 领积分
        time.sleep(random.uniform(0.8, 1.5))
        ic = call(session, 'POST', API['claimIntegral'], a, {'energyIds': []})
        if str(ic.get('code')) == SUCCESS:
            lines.append('积分: 已请求领取')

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
