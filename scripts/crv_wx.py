# -*- coding: utf-8 -*-
"""
name: 华润通 微信版签到
cron: 40 9 * * *

华润通积分签到（答题签到），请求体经 AES-CBC 加密、AES 密钥经 RSA-OAEP 包裹，
签名用 HMAC-MD5，全部在本脚本内实现，无外部依赖（除 pycryptodome）。

功能:
1. 答题签到 (POST /api/points/saveQuestionSignin)
   └─ 请求加密: 参数排序 → HMAC-MD5 签名 → AES-CBC 加密 → RSA-OAEP 包裹密钥

依赖: pip install requests pycryptodome

环境变量:
    CRV_WX_ACCOUNTS   必填, 多账号用换行分隔
        格式: token
        获取方式: 抓包「华润通」小程序签到页，
                 从请求体的解密内容中取 token 字段；
                 或在 Cookie 中找 token

    可选:
    CRV_WX_ANSWER     答题结果, 默认 1（源脚本默认值）

示例:
    export CRV_WX_ACCOUNTS="abc123token"
"""

import os
import sys
import time
import json
import hmac
import base64
import random
import hashlib
import traceback
from urllib.parse import quote

try:
    import requests
    from Crypto.Cipher import AES, PKCS1_OAEP
    from Crypto.PublicKey import RSA
except ImportError:
    print('缺少依赖: pip install requests pycryptodome')
    sys.exit(1)

SITE_NAME = '华润通微信版'
ENV_KEY = 'CRV_WX_ACCOUNTS'
HOST = 'https://mid.huaruntong.cn'
API_PATH = '/api/points/saveQuestionSignin'
TIMEOUT = 20

SECRET = os.getenv('HUARUNTONG_SECRET', '')  # 接口签名密钥，需自行抓包填入
PUB_KEY = """-----BEGIN PUBLIC KEY-----
MIGfMA0GCSqGSIb3DQEBAQUAA4GNADCBiQKBgQDuAiqDmvn9Rf15o21qkDxN0rUf
ZsX6rVBrtfgY6tamN2Yn+1D3eHZJuKNlucyqeBr6nmfN2srYAX+oyCXr5vWwFclj
PuWh8aSASqyk7MfbAv5Q4VqYS7lsYUQRdw4plZG0NASDeBvHWi3lsHjGfNb7iUvg
rk312EDfBHtRgDvB0QIDAQAB
-----END PUBLIC KEY-----"""
APP_ID = 'API_AUTH_WEB'
UA = ('Mozilla/5.0 (iPhone; CPU iPhone OS 16_6 like Mac OS X) '
      'AppleWebKit/605.1.15 (KHTML, like Gecko) Version/16.6 '
      'Mobile/15E148 Safari/604.1')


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
        if line:
            out.append(line.split('#')[0].strip())
    return [x for x in out if x]


def pkcs7_pad(data, block=16):
    n = block - (len(data) % block)
    return data + bytes([n] * n)


def encrypt_payload(params, api_path):
    """参数 → 签名 → AES 加密 → RSA 包裹密钥"""
    params = dict(params)
    params['apiPath'] = quote(api_path, safe='')
    params['appId'] = APP_ID
    params['timestamp'] = int(time.time() * 1000)

    # HMAC-MD5 签名：键排序后 k=v 用 & 拼接
    parts = []
    for k, v in params.items():
        if v is None:
            continue
        if isinstance(v, (dict, list)):
            v = json.dumps(v, separators=(',', ':'))
        parts.append('%s=%s' % (k, v))
    sign_str = '&'.join(sorted(parts))
    params['signature'] = hmac.new(SECRET.encode(), sign_str.encode(),
                                   hashlib.md5).hexdigest()

    # AES-CBC（IV 全 0）
    aes_key = os.urandom(16)
    cipher = AES.new(aes_key, AES.MODE_CBC, b'\x00' * 16)
    plain = json.dumps(params, separators=(',', ':')).encode()
    data_b64 = base64.b64encode(cipher.encrypt(pkcs7_pad(plain))).decode()

    # RSA-OAEP 包裹 AES 密钥
    rsa = RSA.import_key(PUB_KEY)
    key_b64 = base64.b64encode(PKCS1_OAEP.new(rsa).encrypt(aes_key)).decode()

    return {'key': key_b64, 'data': data_b64}


def headers_of():
    return {
        'User-Agent': UA,
        'Accept': 'application/json, text/plain, */*',
        'Content-Type': 'application/json;charset=UTF-8',
        'X-HRT-MID-NEWRISK': 'newRisk',
        'X-Hrt-Mid-Appid': APP_ID,
        'Origin': 'https://cloud.huaruntong.cn',
        'Referer': 'https://cloud.huaruntong.cn/',
    }


def run_account(token, index):
    session = requests.Session()
    session.trust_env = False
    try:
        answer = int(os.getenv('CRV_WX_ANSWER', '1') or 1)
        payload = {
            'answerResult': answer,
            'channelId': 'APP',
            'merchantCode': '1641000001532',
            'storeCode': 'qiandaosonjifen',
            'sysId': 'T0000001',
            'transactionUuid': '',
            'inviteCode': '',
            'token': token,
        }
        body = encrypt_payload(payload, API_PATH)

        time.sleep(random.uniform(0.5, 1.5))
        r = session.post(HOST + API_PATH, json=body, headers=headers_of(),
                         timeout=TIMEOUT)
        if r.status_code >= 400:
            return False, 'HTTP %d' % r.status_code
        try:
            data = r.json()
        except Exception:
            return False, '返回非 JSON（可能 token 失效）'

        ok = (data.get('success') is True
              or str(data.get('code')) in ('0', '200')
              or data.get('resultCode') in (0, '0', 200, '200'))
        msg = (data.get('message') or data.get('msg') or data.get('error') or '')

        if ok:
            gain = ''
            d = data.get('data')
            if isinstance(d, dict):
                gain = d.get('points') or d.get('integral') or ''
            return True, '签到成功 %s%s' % (msg, (' +%s积分' % gain) if gain else '')

        if '已签' in str(msg) or '重复' in str(msg):
            return True, '已签到 %s' % msg
        return False, '签到失败 %s' % (msg or str(data)[:120])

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
        block = '账号%d [%s] %s' % (i, mask(tk), msg)
        results.append(block)
        print(block)

    summary = '%s：成功 %d/%d\n\n%s' % (SITE_NAME, ok_cnt, len(accounts),
                                        '\n'.join(results))
    print('\n' + summary)
    notify(SITE_NAME, summary)
    return 0 if ok_cnt == len(accounts) else 1


if __name__ == '__main__':
    try:
        sys.exit(main())
    except Exception:
        traceback.print_exc()
        sys.exit(1)
