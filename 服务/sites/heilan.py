# -*- coding: utf-8 -*-
"""
name: 海澜之家 游戏签到
cron: 35 10 * * *

海澜之家小程序「游戏」模块：登录、签到领电力、领取今日电力与任务奖励。

功能:
1. 授权登录 (POST /server/api/authorized-login) 用 union_id 换 Bearer token
2. 查询签到状态 (POST /server/api/day-list)
3. 签到 (POST /server/api/day-sign)
4. 领取今日电力 (POST /server/api/user/get-today-water)
5. 领取任务电力 (POST /server/api/task/receive-task-water)

依赖: pip install requests

环境变量:
    HLZJ_ACCOUNTS   必填, 多账号用换行或 & 分隔
        格式: union_id
        获取方式:
            进入海澜之家小程序「游戏」模块
            抓 https://gmdevpro.hlzjppgl.cn/server/api/authorized-login
            请求体里的 union_id 值（oHds- 开头）

示例:
    export HLZJ_ACCOUNTS="oHds-xxxxxxxxxxx"

说明:
    原标注「客户端凭据」有误，实际只需一个 union_id，登录 token 脚本自动换取。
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

SITE_NAME = '海澜之家'
BASE = 'https://gmdevpro.hlzjppgl.cn'
LOGIN_URL = BASE + '/server/api/authorized-login'
DAY_LIST_URL = BASE + '/server/api/day-list'
SIGN_URL = BASE + '/server/api/day-sign'
WATER_URL = BASE + '/server/api/user/get-today-water'
TASK_WATER_URL = BASE + '/server/api/task/receive-task-water'
TIMEOUT = 25

UA = ('Mozilla/5.0 (Linux; Android 13; SM-G9910) AppleWebKit/537.36 '
      '(KHTML, like Gecko) Chrome/119.0.0.0 Mobile Safari/537.36 '
      'MicroMessenger/8.0.49 NetType/WIFI Language/zh_CN miniProgram')
OK_CODE = 200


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


def headers_of(union_id, token=None):
    h = {
        'User-Agent': UA,
        'Content-Type': 'application/json',
        'Accept': 'application/json, text/plain, */*',
        'Host': 'gmdevpro.hlzjppgl.cn',
        'Origin': BASE,
    }
    if token:
        h['Authorization'] = 'Bearer %s' % token
        h['Referer'] = '%s/?token=%s&timestamp=%d' % (
            BASE, union_id, int(time.time() * 1000))
    return h


def call(session, url, headers, body=None):
    try:
        r = session.post(url, headers=headers, json=body or {}, timeout=TIMEOUT)
        if r.status_code >= 400:
            return {'code': r.status_code, 'message': 'HTTP %d' % r.status_code}
        return r.json()
    except Exception as e:
        return {'code': -1, 'message': str(e)}


def msg_of(d):
    if not isinstance(d, dict):
        return str(d)[:100]
    return d.get('message') or d.get('msg') or d.get('error') or ''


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


def run_account(union_id, index):
    session = requests.Session()
    session.trust_env = False
    lines, ok = [], True
    try:
        # 1. 授权登录
        time.sleep(random.uniform(0.5, 1.2))
        lg = call(session, LOGIN_URL, headers_of(union_id),
                  {'union_id': union_id})
        token = dig(lg, 'data', 'token')
        if not token:
            return False, '登录失败: %s（union_id 可能失效）' % (
                msg_of(lg) or '未返回 token')
        lines.append('登录: 成功')

        h = headers_of(union_id, token)

        # 2. 签到状态
        time.sleep(random.uniform(0.8, 1.5))
        dl = call(session, DAY_LIST_URL, h)
        signed = None
        if str(dl.get('code')) == str(OK_CODE):
            signed = bool(dig(dl, 'data', 'day_sign_status'))
            if signed:
                lines.append('今日状态: 已签到')
            else:
                lines.append('今日状态: 未签到')

        # 3. 签到
        if signed is not True:
            time.sleep(random.uniform(0.8, 1.5))
            sg = call(session, SIGN_URL, h)
            m = msg_of(sg)
            if str(sg.get('code')) == str(OK_CODE):
                water = dig(sg, 'data', 'water_num') or ''
                days = dig(sg, 'data', 'day_sign_list', 'day_num') or ''
                lines.append('签到: 成功%s%s'
                             % ((' 电力+%s' % water) if water != '' else '',
                                (' 连续%s天' % days) if days != '' else ''))
            elif any(w in str(m) for w in ('已签', '重复')):
                lines.append('签到: 今日已签到')
            else:
                lines.append('签到: 失败 %s' % (m or sg.get('code')))
                ok = False

        # 4. 今日电力
        time.sleep(random.uniform(0.8, 1.5))
        w = call(session, WATER_URL, h)
        if str(w.get('code')) == str(OK_CODE):
            n = dig(w, 'data', 'water_num') or dig(w, 'data')
            lines.append('今日电力: 已领取%s' % ((' +%s' % n) if isinstance(n, (int, str)) and str(n) else ''))

        # 5. 任务电力
        time.sleep(random.uniform(0.8, 1.5))
        tw = call(session, TASK_WATER_URL, h)
        if str(tw.get('code')) == str(OK_CODE):
            n2 = dig(tw, 'data', 'water_num')
            lines.append('任务电力: 已领取%s' % ((' +%s' % n2) if n2 else ''))

        return ok, '\n'.join(lines)

    except Exception as e:
        return False, '异常 %s: %s' % (type(e).__name__, e)
    finally:
        session.close()


def main():
    raw = (os.getenv('HLZJ_ACCOUNTS') or '').strip()
    if not raw:
        print('未配置 HLZJ_ACCOUNTS，退出')
        return 0
    accounts = parse_accounts(raw)
    if not accounts:
        print('没有有效账号配置')
        return 1

    print('%s：共 %d 个账号\n' % (SITE_NAME, len(accounts)))
    results, ok_cnt = [], 0
    for i, uid in enumerate(accounts, 1):
        good, msg = run_account(uid, i)
        ok_cnt += 1 if good else 0
        block = '账号%d [%s]\n%s' % (i, mask(uid), msg)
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
