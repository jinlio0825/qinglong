# -*- coding: utf-8 -*-
"""
name: 林里 小程序签到
cron: 59 8 * * *
林里（企迈 qmai 平台）微信小程序每日签到。请求体用 AES-GCM 加密。

流程:
    YYB 取码 -> mini-app-login -> Qm-User-Token -> 查签到状态 -> 签到

依赖: pip install requests pycryptodome

环境变量:
    LINLI_ACCOUNTS     必填, 多账号用换行分隔
        格式: YYB地址@账号ref
        例: 10.0.0.1:8088@user1

    LINLI_STORE_ID     必填, 企迈门店 ID（小程序 app-config 的 ext.storeId）
    LINLI_ACTIVITY_ID  必填, 签到活动 ID（从签到页请求体抓取）

    可选:
    YYB_API_KEY        取码服务的 Bearer Token

    说明:
        - wx.login code 只解决登录；门店 ID 和活动 ID 是业务路由参数，无法由 code 推导
        - 活动 ID 可从「我的」页图片热区 linkType=newCheckIn 读取
        - 本脚本复用你已有的 YYB 取码服务（注册表 code_source=yyb）

示例:
    export LINLI_ACCOUNTS="10.0.0.1:8088@user1"
    export LINLI_STORE_ID="123456"
    export LINLI_ACTIVITY_ID="789012"

注意:
    若已有缓存 token 也可跳过取码，但本适配版走完整取码链路。
"""

import os
import sys
import time
import json
import base64
import random
import traceback
from dataclasses import dataclass

try:
    import requests
    from Crypto.Cipher import AES
except ImportError:
    print('缺少依赖: pip install requests pycryptodome')
    sys.exit(1)

SITE_NAME = '林里'
BASE = 'https://webapi.qmai.cn/web'
LOGIN_URL = BASE + '/account-center/oauth/mini-app-login'
SIGN_BASE = BASE + '/cmk-center/sign'
APPID = 'wx26c7aaacfa017719'
QM_KEY_RAW = 'mN6KpXq8Sv2WxYz9LdFcRgHjMnBvCtDxZaS3QwE5rT0yU7I4O1A'
QM_KEY_VERSION = '1.0.0'
TIMEOUT = 25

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


@dataclass
class YYBEntry:
    endpoint: str
    ref: str


def parse_accounts(raw):
    """格式：地址@账号ref"""
    out = []
    for line in raw.replace('&', '\n').split('\n'):
        line = line.strip()
        if not line:
            continue
        endpoint, sep, ref = line.rpartition('@')
        if not sep or not endpoint or not ref:
            print('[跳过] 格式错误（需 地址@账号ref）: %s' % mask(line))
            continue
        out.append(YYBEntry(endpoint=endpoint.rstrip('/'), ref=ref))
    return out


def b64relax(v):
    v = v.strip().replace('-', '+').replace('_', '/')
    return base64.b64decode(v + '=' * (-len(v) % 4))


def qm_key():
    return b64relax(QM_KEY_RAW)[:32].ljust(32, b'\x00')


def gcm_encrypt(plain, iv):
    c = AES.new(qm_key(), AES.MODE_GCM, nonce=iv)
    enc, tag = c.encrypt_and_digest(plain.encode())
    return base64.b64encode(enc + tag).decode()


def gcm_decrypt(payload, iv):
    raw = b64relax(payload)
    c = AES.new(qm_key(), AES.MODE_GCM, nonce=iv)
    return c.decrypt_and_verify(raw[:-16], raw[-16:]).decode()


def fetch_code(entry, appid=APPID):
    """向 YYB 取码服务请求 code"""
    endpoint = entry.endpoint
    if not endpoint.startswith(('http://', 'https://')):
        endpoint = 'http://' + endpoint
    headers = {'Content-Type': 'application/json'}
    key = (os.getenv('YYB_API_KEY') or os.getenv('YYB_PROTOCOL_TOKEN') or '').strip()
    if key:
        headers['Authorization'] = 'Bearer %s' % key

    s = requests.Session()
    s.trust_env = False
    for path in ('/wxapp/getCode', '/wx/code'):
        try:
            r = s.post(endpoint + path,
                       json={'ref': entry.ref, 'app_id': appid},
                       headers=headers, timeout=TIMEOUT)
            body = r.json()
            for k in ('code', 'wx_code', 'login_code'):
                v = body.get(k)
                if isinstance(v, str) and v and v not in ('0', 'null', 'invalid'):
                    return v
            d = body.get('data')
            if isinstance(d, dict):
                for k in ('code', 'wx_code', 'login_code'):
                    v = d.get(k)
                    if isinstance(v, str) and v:
                        return v
        except Exception:
            continue
    return None


def qm_headers(store_id, token=''):
    return {
        'Accept': 'v=1.0',
        'Content-Type': 'application/json',
        'xweb_xhr': '1',
        'Qm-From-Type': 'catering',
        'Qm-From': 'wechat',
        'scene': '1101',
        'store-id': store_id,
        'multi-store-id': '',
        'Accept-Language': 'zh-CN',
        'Qm-User-Token': token,
        'User-Agent': UA,
        'Referer': 'https://servicewechat.com/%s/0/page-frame.html' % APPID,
    }


def encrypted_post(session, url, store_id, token, payload):
    """AES-GCM 加密请求体后 POST

    真实协议（对照源脚本 qm_encrypted_post）：
      - 请求体：{"payload": <base64(iv||ciphertext||tag)>}
      - 请求头：QM-Encrypt-Meta = base64({"version","timestamp","iv"})
      - 响应体若含 payload 字段，则用响应头 QM-Encrypt-Meta 里的 iv 解密
    """
    iv = os.urandom(12)
    obj = dict(payload)
    obj.setdefault('appid', APPID)

    meta = base64.b64encode(json.dumps({
        'version': QM_KEY_VERSION,
        'timestamp': int(time.time() * 1000),
        'iv': base64.b64encode(iv).decode(),
    }, separators=(',', ':')).encode()).decode()

    headers = qm_headers(store_id, token)
    headers['QM-Encrypt-Meta'] = meta

    r = session.post(url,
                     json={'payload': gcm_encrypt(
                         json.dumps(obj, separators=(',', ':')), iv)},
                     headers=headers, timeout=TIMEOUT)
    if r.status_code >= 400:
        raise RuntimeError('HTTP %d' % r.status_code)
    try:
        body = r.json()
    except Exception:
        raise RuntimeError('返回非 JSON（可能被网关拦截）')

    # 响应加密时按响应头里的 iv 解密
    if isinstance(body, dict) and isinstance(body.get('payload'), str):
        hdr = {k.lower(): v for k, v in r.headers.items()}
        rmeta = hdr.get('qm-encrypt-meta')
        if not rmeta:
            raise RuntimeError('响应已加密但缺 QM-Encrypt-Meta')
        meta_obj = json.loads(b64relax(rmeta).decode())
        return json.loads(gcm_decrypt(body['payload'],
                                      b64relax(meta_obj['iv'])))
    return body


def login_by_code(session, store_id, code):
    resp = encrypted_post(session, LOGIN_URL, store_id or '0', '',
                          {'code': code, 'eVersion': '1.0'})
    # token 可能在顶层，也可能在 data 里，两种都兼容
    token = resp.get('token') or resp.get('QmUserToken') or resp.get('userToken')
    if not token:
        d = resp.get('data')
        if isinstance(d, dict):
            token = d.get('token') or d.get('QmUserToken') or d.get('userToken')
    if not token:
        raise RuntimeError('登录未返回 token: %s'
                           % (resp.get('message') or str(resp)[:100]))
    return token


def qm_post(session, path, store_id, token, payload):
    return encrypted_post(session, SIGN_BASE + path, store_id, token, payload)


def run_account(entry, store_id, activity_id, index):
    session = requests.Session()
    session.trust_env = False
    lines, ok = [], True
    try:
        # 1. 取码
        time.sleep(random.uniform(0.5, 1.2))
        code = fetch_code(entry)
        if not code:
            return False, '取码失败（检查 YYB 服务地址与账号 ref）'
        lines.append('取码: 成功')

        # 2. 登录
        time.sleep(random.uniform(0.6, 1.2))
        token = login_by_code(session, store_id, code)
        lines.append('登录: 成功')

        # 3. 查状态
        time.sleep(random.uniform(0.8, 1.5))
        stats = qm_post(session, '/userSignStatistics', store_id, token,
                        {'activityId': activity_id, 'storeId': store_id})
        if stats.get('status') is not True:
            return False, '状态查询失败: %s' % (
                stats.get('message') or str(stats)[:100])

        data = stats.get('data') or {}
        if int(data.get('signStatus') or 0) == 1:
            lines.append('今日状态: 已签到（连续 %s 天）'
                         % data.get('signDays', '?'))
            return True, '\n'.join(lines)
        lines.append('今日状态: 未签到')

        # 4. 签到
        time.sleep(random.uniform(0.8, 1.5))
        res = qm_post(session, '/takePartInSign', store_id, token,
                      {'activityId': activity_id, 'storeId': store_id})
        msg = str(res.get('message') or res.get('msg') or '')
        if res.get('status') is True:
            lines.append('签到: 成功 %s' % msg)
        elif '已签' in msg or '重复' in msg:
            lines.append('签到: 今日已签到')
        else:
            lines.append('签到: 失败 %s' % (msg or str(res)[:100]))
            ok = False

        return ok, '\n'.join(lines)

    except Exception as e:
        return False, '异常 %s: %s' % (type(e).__name__, e)
    finally:
        session.close()


def main():
    raw = (os.getenv('LINLI_ACCOUNTS') or '').strip()
    if not raw:
        print('未配置 LINLI_ACCOUNTS，退出')
        return 0

    store_id = (os.getenv('LINLI_STORE_ID') or '').strip()
    activity_id = (os.getenv('LINLI_ACTIVITY_ID') or '').strip()
    missing = []
    if not store_id:
        missing.append('LINLI_STORE_ID')
    if not activity_id:
        missing.append('LINLI_ACTIVITY_ID')
    if missing:
        print('缺少必需配置: %s' % ', '.join(missing))
        return 1

    accounts = parse_accounts(raw)
    if not accounts:
        print('没有有效账号配置')
        return 1

    print('%s：共 %d 个账号\n' % (SITE_NAME, len(accounts)))
    results, ok_cnt = [], 0
    for i, e in enumerate(accounts, 1):
        good, msg = run_account(e, store_id, activity_id, i)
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
