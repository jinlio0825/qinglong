# -*- coding: utf-8 -*-
"""
name: 得物星愿森林 浇水+任务
cron: 0 8,12,18,22 * * *

得物「星愿森林」自动浇水、领任务奖励、领气泡水滴。

功能:
1. 查询许愿树信息 (GET /hacking-tree/v1/user/target/info)
2. 领取气泡水滴 (GET /hacking-tree/v1/user/bubble/list)
3. 完成任务列表 (GET/POST /hacking-tree/v1/task/...)
4. 浇水 (POST /hacking-tree/v1/user/water)

依赖: pip install requests

环境变量（7 项必填 + 3 项可选，多账号用 & 分割）:
    DW_X_AUTH_TOKEN    必填, Bearer 开头（约 600 字符）
    DW_DU_TOKEN        必填（约 244 字符）
    DW_COOKIE_TOKEN    必填（约 244 字符，一般与 duToken 相同）
    DW_COOKIE          必填, 整条 Cookie 原样复制（约 995 字符）
    DW_DUDELIVERYID    必填（约 160 字符）
    DW_DUPRODUCTID     必填（约 64 字符）
    DW_SK              必填, 设备签名（约 92 字符，缺了 POST 会要验证码）

    DW_SHUMEI_ID       可选, 数美设备指纹（62 字符）
    DW_DEVICE_MODEL    可选, 设备型号，如 PJZ110
    DW_DUID            可选, 设备 ID（64 字符）

    获取方式:
        手机抓包 → 打开得物 App → 进入「星愿森林」→ 随便点几下
        → 找任意 dcdn-app-huoshan.dewu.com/hacking-tree/... 请求
        → 从请求头复制上述字段
        注意: 抓包里的 sks 不要配（属请求加密机制，单发必报 400）

注意:
    风控严格，任务之间需间隔 2.5 秒；高频会返回 485「请校验验证码」
"""

import os
import sys
import time
import json
import random
import hashlib
import secrets
import traceback

try:
    import requests
except ImportError:
    print('缺少依赖: pip install requests')
    sys.exit(1)

SITE_NAME = '得物星愿森林'
HOST = 'https://dcdn-app-huoshan.dewu.com'
SALT = '048a9c4943398714b356a696503d2d36'
TIMEOUT = 30

SLEEP_TASK = 2.5      # 领任务奖励间隔（最易触发 485）
SLEEP_NORMAL = 1.5    # 普通操作
SLEEP_SHORT = 1.0     # 轻量查询
MAX_WATER = 20        # 浇水最大次数

UA = ('Mozilla/5.0 (Linux; Android 13; PJZ110 Build/TP1A.220905.001) '
      'AppleWebKit/537.36 (KHTML, like Gecko) Chrome/119.0.0.0 '
      'Mobile Safari/537.36 MicroMessenger/8.0.49 NetType/WIFI '
      'Language/zh_CN miniProgram')


def notify(title, content):
    try:
        from notify import send
        send(title, content)
    except Exception:
        print('[通知] 未加载 notify 模块，跳过')


def mask(s):
    s = str(s or '')
    return s[:6] + '***' if len(s) > 10 else '***'


def dw_sign(params):
    """接口 sign：参数按键排序拼接 + 盐，取 MD5"""
    if not params:
        kv = ''
    else:
        kv = ''.join(str(k) + str(params[k]) for k in sorted(params.keys()))
    return hashlib.md5((kv + SALT).encode('utf-8')).hexdigest()


def gen_traceparent():
    return '00-%s-%s-01' % (secrets.token_hex(16), secrets.token_hex(8))


def load_accounts():
    """从独立环境变量加载多账号配置"""
    def get(k):
        return [x.strip() for x in (os.getenv(k) or '').split('&') if x.strip()]

    fields = {
        'token': get('DW_X_AUTH_TOKEN'),
        'duToken': get('DW_DU_TOKEN'),
        'cookieToken': get('DW_COOKIE_TOKEN'),
        'cookie': get('DW_COOKIE'),
        'deliveryId': get('DW_DUDELIVERYID'),
        'productId': get('DW_DUPRODUCTID'),
        'sk': get('DW_SK'),
        'shumeiId': get('DW_SHUMEI_ID'),
        'deviceModel': get('DW_DEVICE_MODEL'),
        'duid': get('DW_DUID'),
    }
    n = len(fields['token'])
    if n == 0:
        return [], '未配置 DW_X_AUTH_TOKEN'

    required = ['duToken', 'cookieToken', 'cookie', 'deliveryId', 'productId', 'sk']
    for r in required:
        if len(fields[r]) < n:
            return [], '环境变量 %s 数量不足（需要 %d 个）' % (r, n)

    out = []
    for i in range(n):
        a = {k: (v[i] if i < len(v) else '') for k, v in fields.items()}
        out.append(a)
    return out, None


def headers_of(a):
    return {
        'User-Agent': UA,
        'x-auth-token': a['token'],
        'duToken': a['duToken'],
        'cookieToken': a['cookieToken'],
        'Cookie': a['cookie'],
        'dudeliveryid': a['deliveryId'],
        'duproductid': a['productId'],
        'sk': a['sk'],
        'traceparent': gen_traceparent(),
        'Accept': 'application/json, text/plain, */*',
        'Content-Type': 'application/json',
        'Origin': 'https://m.dewu.com',
        'Referer': 'https://m.dewu.com/',
    }


def call(session, method, path, a, params=None, body=None):
    """统一请求：自动附加 sign；GET 拼 query，POST 合并进 body"""
    params = dict(params or {})
    h = headers_of(a)

    if method.upper() == 'GET':
        params['sign'] = dw_sign(params)
        url = HOST + path
        try:
            r = session.get(url, params=params, headers=h, timeout=TIMEOUT)
            if r.status_code >= 400:
                return {'code': r.status_code, 'msg': 'HTTP %d' % r.status_code}
            return r.json()
        except Exception as e:
            return {'code': -1, 'msg': str(e)}
    else:
        payload = dict(body or {})
        payload['sign'] = dw_sign(payload)
        url = HOST + path
        try:
            r = session.post(url, json=payload, headers=h, timeout=TIMEOUT)
            if r.status_code >= 400:
                return {'code': r.status_code, 'msg': 'HTTP %d' % r.status_code}
            return r.json()
        except Exception as e:
            return {'code': -1, 'msg': str(e)}


def dig(obj, *keys, default=None):
    cur = obj
    for k in keys:
        if isinstance(cur, dict):
            cur = cur.get(k)
        else:
            return default
        if cur is None:
            return default
    return cur


def run_account(a, index):
    """返回 (是否成功, 多行描述)"""
    session = requests.Session()
    session.trust_env = False
    lines, ok = [], True
    try:
        # 1. 树信息（校验凭据）
        time.sleep(random.uniform(0.5, 1.2))
        info = call(session, 'GET', '/hacking-tree/v1/user/target/info', a)
        if str(info.get('code')) != '200':
            msg = info.get('msg') or ''
            if '485' in str(info.get('code')) or '验证码' in str(msg):
                return False, '触发风控（485），建议降低频率或稍后重试'
            return False, '凭据失效: %s（x-auth-token 可能过期）' % (msg or info.get('code'))

        name = dig(info, 'data', 'name', default='')
        level = dig(info, 'data', 'level', default='')
        water = dig(info, 'data', 'dailyExtra', 'totalDroplet', default=0)
        lines.append('许愿树: %s Lv.%s' % (name or '-', level or '-'))
        if water:
            lines.append('当前水滴: %s' % water)

        # 2. 气泡水滴
        time.sleep(SLEEP_SHORT)
        bub = call(session, 'GET', '/hacking-tree/v1/user/bubble/list', a)
        got = 0
        if str(bub.get('code')) == '200':
            lst = dig(bub, 'data', 'list', default=[]) or []
            for b in lst[:50]:
                bid = dig(b, 'id', default=None)
                if not bid:
                    continue
                time.sleep(SLEEP_SHORT)
                r = call(session, 'POST', '/hacking-tree/v1/user/bubble/receive',
                         a, body={'bubbleId': bid})
                if str(r.get('code')) == '200':
                    got += 1
                else:
                    break
        lines.append('气泡水滴: 领取 %d 个' % got)

        # 3. 任务列表
        time.sleep(SLEEP_NORMAL)
        tl = call(session, 'GET', '/hacking-tree/v1/task/list', a)
        done, skip = 0, 0
        if str(tl.get('code')) == '200':
            tasks = dig(tl, 'data', 'list', default=[]) or []
            for t in tasks[:15]:
                tid = dig(t, 'id', default=None) or dig(t, 'taskId', default=None)
                title = dig(t, 'title', default='') or dig(t, 'name', default='') or str(tid)
                if not tid:
                    continue
                status = dig(t, 'status', default=0)
                if status in (2, '2', 'finished', 'done'):
                    skip += 1
                    continue
                time.sleep(SLEEP_TASK)
                r = call(session, 'POST', '/hacking-tree/v1/task/finish',
                         a, body={'taskId': tid})
                if str(r.get('code')) == '200':
                    done += 1
                    lines.append('  任务[%s] 完成' % title)
                else:
                    skip += 1
                    lines.append('  任务[%s] 跳过: %s' % (title, r.get('msg') or r.get('code')))
        lines.append('任务: %d 完成 / %d 跳过' % (done, skip))

        # 4. 浇水
        watered = 0
        for _ in range(MAX_WATER):
            time.sleep(SLEEP_NORMAL)
            r = call(session, 'POST', '/hacking-tree/v1/user/water', a,
                     body={'amount': 40})
            if str(r.get('code')) != '200':
                break
            watered += 1
        if watered:
            lines.append('浇水: %d 次' % watered)

        return True, '\n'.join(lines)

    except Exception as e:
        return False, '异常 %s: %s' % (type(e).__name__, e)
    finally:
        session.close()


def main():
    accounts, err = load_accounts()
    if err:
        print(err)
        if '未配置' in err:
            return 0
        return 1
    if not accounts:
        print('未配置任何账号，退出')
        return 0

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
