# -*- coding: utf-8 -*-
"""
name: 小黑盒 签到+H币
cron: 50 10 * * *

小黑盒（Heybox）每日签到。签到只认 App 签名，需借助外部 hkey 服务。

功能:
1. 解析 heybox_id（从 Cookie 的 pkey 提取）
2. 求 App 签名 (hkey 服务) → 签到 (/task/sign_v3/sign)
3. 查任务列表与 H 币余额

依赖: pip install requests

环境变量:
    XHH_ACCOUNTS   必填, 多账号用换行分隔
        格式: Cookie 完整串
        App 登录态示例：
            pkey=xxx; x_xhh_tokenid=xxx; imei=xxx;
            device_info=xxx; os_version=16; dw=411

    可选:
    XHH_HKEY_API   计算 App 签名的服务地址
                   默认 https://hkey.qcciii.com/hkey

示例:
    export XHH_ACCOUNTS="pkey=xxx; x_xhh_tokenid=xxx; imei=xxx; ..."

重要说明:
    小黑盒的签到**只认 App 签名**（hkey/_rnd），Web 通道本地算签名但签到会被拒。
    App 签名算法未在客户端实现，需调用第三方 hkey 服务
    （该服务只收到 heybox_id / imei / 路径 / 时间戳，收不到 Cookie）。
    因此本脚本依赖外部服务可用性 —— 这属于外部依赖，不是纯本地实现。
"""

import os
import sys
import time
import json
import random
import traceback

try:
    import requests
except ImportError:
    print('缺少依赖: pip install requests')
    sys.exit(1)

SITE_NAME = '小黑盒'
API = 'https://api.xiaoheihe.cn'
DEFAULT_HKEY = 'https://hkey.qcciii.com/hkey'
TIMEOUT = 25

APP_UA = ('Mozilla/5.0 AppleWebKit/537.36 (KHTML, like Gecko) '
          'Chrome/41.0.2272.118 Safari/537.36 ApiMaxJia/1.0')
APP_PROFILE = {
    'os_type': 'Android',
    'x_os_type': 'Android',
    'x_client_type': 'mobile',
    'x_app': 'heybox',
    'time_zone': 'Asia/Shanghai',
}


def notify(title, content):
    try:
        from notify import send
        send(title, content)
    except Exception:
        print('[通知] 未加载 notify 模块，跳过')


def mask(s):
    s = str(s or '')
    return s[:6] + '***' if len(s) > 10 else '***'


def parse_cookies(s):
    out = {}
    for item in s.split(';'):
        item = item.strip()
        if '=' in item:
            k, v = item.split('=', 1)
            out[k.strip()] = v.strip()
    return out


def parse_accounts(raw):
    out = []
    for line in raw.split('\n'):
        line = line.strip()
        if not line:
            continue
        c = parse_cookies(line)
        if not c.get('pkey'):
            print('[跳过] Cookie 缺 pkey: %s' % mask(line))
            continue
        out.append({'cookie': line, 'cookies': c})
    return out


def heybox_id_from_pkey(pkey):
    """从 pkey 解析 heybox_id（pkey 形如 xxx_<heybox_id>）"""
    if not pkey:
        return ''
    for sep in ('_', '-'):
        if sep in pkey:
            tail = pkey.rsplit(sep, 1)[-1]
            if tail.isdigit():
                return tail
    return ''


def request_hkey(session, api, path, ts, imei, heybox_id, os_version):
    """向 hkey 服务求 App 签名"""
    params = {
        'mode': 'request',
        'path': path,
        'time': ts,
        'imei': imei,
        'heybox_id': heybox_id,
        'os_version': os_version,
    }
    try:
        r = session.get(api, params=params, timeout=TIMEOUT)
        if r.status_code >= 400:
            return None, 'HTTP %d' % r.status_code
        d = r.json()
    except Exception as e:
        return None, '%s: %s' % (type(e).__name__, e)

    if d.get('status') != 'ok':
        return None, d.get('msg') or 'hkey 服务返回失败'
    return d.get('result') or {}, None


def run_account(a, index):
    session = requests.Session()
    session.trust_env = False
    session.cookies.update(a['cookies'])
    session.headers.update({'User-Agent': APP_UA})

    ck = a['cookies']
    heybox_id = ck.get('heybox_id') or heybox_id_from_pkey(ck.get('pkey', ''))
    imei = ck.get('imei') or ('0' * 15)
    os_version = ck.get('os_version') or '14'
    hkey_api = os.getenv('XHH_HKEY_API', DEFAULT_HKEY)

    lines, ok = [], True
    try:
        if not heybox_id:
            return False, '无法从 pkey 解析 heybox_id（请检查 Cookie 格式）'
        lines.append('heybox_id: %s' % mask(heybox_id))

        # 1. 求 App 签名
        path = '/task/sign_v3/sign'
        ts = int(time.time())
        res, err = request_hkey(session, hkey_api, path, ts, imei,
                                heybox_id, os_version)
        if err:
            return False, 'hkey 服务不可用: %s（小黑盒签到依赖此外部服务）' % err

        hkey = res.get('hkey') or ''
        rnd = res.get('_rnd') or ''
        if not hkey or not rnd:
            return False, 'hkey 服务返回缺少签名字段: %s' % str(res)[:100]

        # 2. 签到
        query = {
            **APP_PROFILE,
            'heybox_id': heybox_id,
            'imei': imei,
            'nonce': ''.join(random.choices(
                'abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789',
                k=32)),
            'hkey': hkey,
            '_rnd': rnd,
            'version': str(res.get('version') or ''),
            'build': str(res.get('build') or ''),
            '_time': str(res.get('time') or ts),
        }
        query = {k: v for k, v in query.items() if v}

        time.sleep(random.uniform(0.5, 1.2))
        try:
            r = session.get(API + path, params=query, timeout=TIMEOUT)
            d = r.json() if r.status_code < 400 else {}
        except Exception as e:
            return False, '签到请求异常: %s' % type(e).__name__

        status = d.get('status')
        msg = d.get('msg') or ''
        if status == 'ok':
            gain = ''
            result = d.get('result') or {}
            if isinstance(result, dict):
                gain = (result.get('sign_award') or result.get('award')
                        or result.get('desc') or '')
            lines.append('签到: 成功%s' % ((' %s' % gain) if gain else ''))
        elif any(w in str(msg) for w in ('已签', '重复', '已完成')):
            lines.append('签到: 今日已签到')
        else:
            lines.append('签到: 失败 %s' % (msg or str(d)[:100]))
            ok = False

        # 3. 任务列表 / H 币
        time.sleep(random.uniform(0.8, 1.5))
        try:
            ts2 = int(time.time())
            res2, err2 = request_hkey(session, hkey_api, '/task/list_v2/',
                                      ts2, imei, heybox_id, os_version)
            if not err2:
                q2 = {
                    **APP_PROFILE,
                    'heybox_id': heybox_id,
                    'imei': imei,
                    'nonce': ''.join(random.choices(
                        'abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789',
                        k=32)),
                    'hkey': res2.get('hkey') or '',
                    '_rnd': res2.get('_rnd') or '',
                    'version': str(res2.get('version') or ''),
                    'build': str(res2.get('build') or ''),
                    '_time': str(res2.get('time') or ts2),
                }
                q2 = {k: v for k, v in q2.items() if v}
                r2 = session.get(API + '/task/list_v2/', params=q2, timeout=TIMEOUT)
                d2 = r2.json() if r2.status_code < 400 else {}
                if d2.get('status') == 'ok':
                    rr = d2.get('result') or {}
                    user = rr.get('user') or {}
                    un = user.get('username') or ''
                    coin = user.get('coin') or user.get('h_coin') or ''
                    bits = []
                    if un:
                        bits.append(str(un))
                    if coin != '':
                        bits.append('H币 %s' % coin)
                    if bits:
                        lines.append('用户: ' + ' / '.join(bits))
        except Exception:
            pass

        return ok, '\n'.join(lines)

    except Exception as e:
        return False, '异常 %s: %s' % (type(e).__name__, e)
    finally:
        session.close()


def main():
    raw = (os.getenv('XHH_ACCOUNTS') or '').strip()
    if not raw:
        print('未配置 XHH_ACCOUNTS，退出')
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
        block = '账号%d [%s]\n%s' % (i, mask(a['cookies'].get('pkey', '')), msg)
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
