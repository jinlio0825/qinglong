# -*- coding: utf-8 -*-
"""
name: 七彩虹商城 签到
cron: 10 10 * * *

七彩虹（Colorful）商城小程序签到得积分。

功能:
1. 用加密体换登录令牌 (POST /api/User/DecryptPhoneNumber)
   └─ 返回 Authorization(Bearer Token) 与 X-Authorization(RefreshToken)
2. 查询签到状态 (GET /api/User/IsSign)
3. 签到 (POST /api/User/Sign)
4. 查询签到天数 (GET /api/User/SignDays)

依赖: pip install requests

环境变量:
    COLORFUL_ACCOUNTS   必填, 多账号用换行分隔
        格式: 完整 JSON 串（含 OpenId / Iv / EncryptedData）
        例: {"OpenId":"xxx","Iv":"xxx","EncryptedData":"xxx"}

    获取方式:
        **退出登录后**再打开抓包，重新登录小程序
        抓 https://shop.skycolorful.com/api/User/DecryptPhoneNumber
        复制请求体的 JSON 全文

示例:
    export COLORFUL_ACCOUNTS='{"OpenId":"xxx","Iv":"xxx","EncryptedData":"xxx"}'

注意:
    该 JSON 是微信授权手机号的加密体，通常有效期较长，
    但换绑手机或长期不用可能失效，需重新抓取。
"""

import os
import sys
import json
import time
import random
import traceback

try:
    import requests
except ImportError:
    print('缺少依赖: pip install requests')
    sys.exit(1)

SITE_NAME = '七彩虹'
ENV_KEY = 'COLORFUL_ACCOUNTS'
BASE = 'https://shop.skycolorful.com'
LOGIN_URL = BASE + '/api/User/DecryptPhoneNumber'
REFRESH_URL = BASE + '/api/User/RefreshLoginTime'
INFO_URL = BASE + '/api/User/GetUserInfo'
ISSIGN_URL = BASE + '/api/User/IsSign'
SIGN_URL = BASE + '/api/User/Sign'
SIGNDAYS_URL = BASE + '/api/User/SignDays'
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
    return s[:6] + '***' if len(s) > 10 else '***'


def parse_accounts(raw):
    """每行一个 JSON 串"""
    out = []
    for line in raw.split('\n'):
        line = line.strip()
        if not line:
            continue
        try:
            obj = json.loads(line)
        except Exception:
            print('[跳过] JSON 解析失败: %s' % mask(line))
            continue
        if not isinstance(obj, dict) or not obj.get('EncryptedData'):
            print('[跳过] 缺 EncryptedData: %s' % mask(line))
            continue
        out.append(obj)
    return out


def base_headers():
    return {
        'User-Agent': UA,
        'Content-Type': 'application/json',
        'Accept': 'application/json, text/plain, */*',
        'Origin': 'https://shop.skycolorful.com',
        'Referer': 'https://shop.skycolorful.com/',
    }


def call(session, method, url, headers=None, **kw):
    kw.setdefault('timeout', TIMEOUT)
    kw.setdefault('headers', headers or base_headers())
    try:
        r = session.request(method, url, **kw)
        if r.status_code >= 400:
            return {'code': r.status_code, 'msg': 'HTTP %d' % r.status_code}
        return r.json()
    except Exception as e:
        return {'code': -1, 'msg': str(e)}


def is_ok(d):
    if not isinstance(d, dict):
        return False
    for k in ('code', 'Code', 'status', 'resultCode'):
        v = d.get(k)
        if str(v) in ('0', '200'):
            return True
    if d.get('success') is True or d.get('Success') is True:
        return True
    # 该站常见：返回 Data 且无错误字段
    if 'Data' in d and not d.get('Message'):
        return True
    return False


def msg_of(d):
    if not isinstance(d, dict):
        return str(d)[:100]
    return (d.get('msg') or d.get('Message') or d.get('message')
            or d.get('error') or '')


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


def run_account(cred, index):
    session = requests.Session()
    session.trust_env = False
    lines, ok = [], True
    try:
        # 1. 换 token
        time.sleep(random.uniform(0.5, 1.2))
        lg = call(session, 'POST', LOGIN_URL, json=cred)
        token = dig(lg, 'Data', 'Token')
        refresh = dig(lg, 'Data', 'RefreshToken')
        if not token:
            return False, '登录失败: %s（加密体可能已失效，需重新抓包）' % (
                msg_of(lg) or '未返回 Token')

        h = base_headers()
        h['Authorization'] = 'Bearer %s' % token
        if refresh:
            h['X-Authorization'] = 'Bearer %s' % refresh
        lines.append('登录: 成功')
        lines.append('令牌: %s' % mask(token))

        # 2. 续期（源脚本行为）
        time.sleep(random.uniform(0.6, 1.2))
        call(session, 'POST', REFRESH_URL, h, json={'phone': ''})

        # 3. 用户信息
        time.sleep(random.uniform(0.6, 1.2))
        info = call(session, 'GET', INFO_URL, h)
        if is_ok(info):
            nick = dig(info, 'Data', 'NickName') or dig(info, 'Data', 'UserName')
            pts = dig(info, 'Data', 'Integral') or dig(info, 'Data', 'Points')
            bits = []
            if nick:
                bits.append(str(nick))
            if pts is not None:
                bits.append('积分 %s' % pts)
            if bits:
                lines.append('用户: ' + ' / '.join(bits))

        # 4. 签到状态
        time.sleep(random.uniform(0.6, 1.2))
        st = call(session, 'GET', ISSIGN_URL, h)
        signed = None
        if is_ok(st):
            v = dig(st, 'Data')
            if isinstance(v, bool):
                signed = v
            elif isinstance(v, (int, str)) and str(v) in ('0', '1', 'true', 'false'):
                signed = str(v) in ('1', 'true')
            elif isinstance(v, dict):
                signed = bool(v.get('IsSign') or v.get('isSign'))

        if signed is True:
            lines.append('今日状态: 已签到')
            return True, '\n'.join(lines)

        # 5. 签到
        time.sleep(random.uniform(0.8, 1.5))
        sg = call(session, 'POST', SIGN_URL, h, json={})
        m = msg_of(sg)
        if '已签' in str(m) or '重复' in str(m):
            lines.append('签到: 今日已签到')
        elif is_ok(sg):
            gain = dig(sg, 'Data')
            gain_txt = ''
            if isinstance(gain, (int, str)) and str(gain).strip() not in ('', 'None'):
                gain_txt = ' +%s' % gain
            lines.append('签到: 成功%s' % gain_txt)
        else:
            lines.append('签到: 失败 %s' % (m or sg))
            ok = False

        # 6. 签到天数
        time.sleep(random.uniform(0.6, 1.2))
        sd = call(session, 'GET', SIGNDAYS_URL, h)
        if is_ok(sd):
            d = sd.get('Data')
            if isinstance(d, dict):
                # 优先取明确的字段名，避免误用积分等数值
                n = (d.get('SignDays') or d.get('signDays')
                     or d.get('ContinuousDays') or d.get('continuousDays'))
                if n is None:
                    lst = d.get('List') or d.get('list')
                    n = len(lst) if isinstance(lst, list) else None
                if n is not None:
                    lines.append('连续签到: %s 天' % n)
            elif isinstance(d, list):
                lines.append('连续签到: %d 天' % len(d))
            elif isinstance(d, int) and d > 0:
                lines.append('连续签到: %d 天' % d)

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
    for i, cred in enumerate(accounts, 1):
        good, msg = run_account(cred, i)
        ok_cnt += 1 if good else 0
        block = '账号%d [%s]\n%s' % (i, mask(cred.get('OpenId', '')), msg)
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
