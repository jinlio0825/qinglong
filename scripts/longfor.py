# -*- coding: utf-8 -*-
"""
name: 龙湖天街 签到+抽奖
cron: 30 10 * * *

龙湖天街（龙湖会员）小程序每日签到得成长值，并参与抽奖。

功能:
1. 签到 (POST /lmarketing-task-api-mvc-prod/openapi/task/v1/signature/clock)
2. 领取抽奖机会 (POST .../lottery/sign)
3. 抽奖 (POST .../lottery/luck)

依赖: pip install requests

环境变量:
    LONGHU_ACCOUNTS   必填, 多账号用换行或 & 分隔
        格式: token
        获取方式: 抓包「龙湖天街」小程序
                 https://gw2c-hw-open.longfor.com 下任意请求
                 取请求头 token 的值

示例:
    export LONGHU_ACCOUNTS="8b465xxxxxxxxxxxxxxxxx"

说明:
    原脚本作者注明「号黑了没跑过，解密版放出，有能力的自行改」。
    本适配版按源码逻辑复刻，活动号与 API Key 均已内置。
    若接口返回结构变化，可能需重新抓包核对活动号。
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

SITE_NAME = '龙湖天街'
BASE = 'https://gw2c-hw-open.longfor.com'
CLOCK_URL = BASE + '/lmarketing-task-api-mvc-prod/openapi/task/v1/signature/clock'
LOT_SIGN_URL = BASE + '/lmarketing-task-api-mvc-prod/openapi/task/v1/lottery/sign'
LOT_LUCK_URL = BASE + '/lmarketing-task-api-mvc-prod/openapi/task/v1/lottery/luck'
USER_URL = BASE + '/riyuehu-miniapp-prod/service/ryh/user/info'
TIMEOUT = 25

API_KEY = 'c06753f1-3e68-437d-b592-b94656ea5517'
BU_CODE = 'C20400'
DX_RISK_SOURCE = 5
DX_RISK_CAPTCHA_TOKEN = 'undefined'
CHANNEL = 'C2'
ACTIVITY_SIGN = '11111111111686241863606037740000'
ACTIVITY_LOTTERY = '11111111111725156856102879310000'
OK_CODE = '0000'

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
    out = []
    for line in raw.replace('&', '\n').split('\n'):
        line = line.strip()
        if line:
            out.append(line)
    return out


def headers_of(token, use_token=True):
    h = {
        'User-Agent': UA,
        'Content-Type': 'application/json',
        'Accept-Language': 'zh-CN,zh;q=0.9',
        'X-Gaia-Api-Key': API_KEY,
        'X-LF-Bu-Code': BU_CODE,
        'X-LF-DXRisk-Source': str(DX_RISK_SOURCE),
        'X-LF-DXRisk-Captcha-Token': DX_RISK_CAPTCHA_TOKEN,
        'X-LF-Channel': CHANNEL,
    }
    if use_token:
        h['X-LF-UserToken'] = token
    return h


def call(session, method, url, headers, **kw):
    kw.setdefault('timeout', TIMEOUT)
    try:
        r = session.request(method, url, headers=headers, **kw)
        if r.status_code >= 400:
            return {'code': str(r.status_code), 'msg': 'HTTP %d' % r.status_code}
        return r.json()
    except Exception as e:
        return {'code': '-1', 'msg': str(e)}


def msg_of(d):
    if not isinstance(d, dict):
        return str(d)[:100]
    return (d.get('msg') or d.get('message') or d.get('desc')
            or d.get('errorMsg') or '')


def run_account(token, index):
    session = requests.Session()
    session.trust_env = False
    lines, ok = [], True
    try:
        # 1. 用户信息（校验 token）
        time.sleep(random.uniform(0.5, 1.2))
        h = headers_of(token, use_token=False)
        h['X-LF-UserToken'] = token
        ui = call(session, 'POST', USER_URL, h, json={})
        if str(ui.get('code')) not in (OK_CODE, '0', '200'):
            m = msg_of(ui)
            if any(w in str(m) for w in ('登录', 'token', '失效', '未授权')):
                return False, '登录失效: %s（token 需重新抓包）' % m
            lines.append('用户信息: %s' % (m or '未返回'))
        else:
            d = ui.get('data') or {}
            nick = d.get('nickName') or d.get('name') or ''
            if nick:
                lines.append('用户: %s' % nick)

        # 2. 签到
        time.sleep(random.uniform(0.8, 1.5))
        sg = call(session, 'POST', CLOCK_URL, headers_of(token),
                  json={'activity_no': ACTIVITY_SIGN})
        m = msg_of(sg)
        if str(sg.get('code')) == OK_CODE:
            d = sg.get('data') or {}
            if d.get('is_popup') == 1:
                gain = ''
                info = d.get('reward_info') or []
                if info and isinstance(info[0], dict):
                    gain = info[0].get('reward_num') or ''
                lines.append('签到: 成功%s' % ((' 成长值+%s' % gain) if gain != '' else ''))
            else:
                lines.append('签到: 今日已签到')
        elif any(w in str(m) for w in ('已签', '重复')):
            lines.append('签到: 今日已签到')
        else:
            lines.append('签到: 失败 %s' % (m or sg.get('code')))
            ok = False

        # 3. 领抽奖机会
        time.sleep(random.uniform(0.8, 1.5))
        ls = call(session, 'POST', LOT_SIGN_URL, headers_of(token),
                  json={'activity_no': ACTIVITY_LOTTERY})
        if str(ls.get('code')) == OK_CODE:
            lines.append('抽奖机会: 已领取')

        # 4. 抽奖
        time.sleep(random.uniform(1, 1.6))
        lk = call(session, 'POST', LOT_LUCK_URL, headers_of(token),
                  json={'activity_no': ACTIVITY_LOTTERY})
        if str(lk.get('code')) == OK_CODE:
            d = lk.get('data') or {}
            prize = ''
            info = d.get('reward_info') or []
            if info and isinstance(info[0], dict):
                prize = info[0].get('reward_name') or info[0].get('name') or ''
            lines.append('抽奖: 成功 %s' % prize)
        else:
            lines.append('抽奖: %s' % (msg_of(lk) or '无次数'))

        return ok, '\n'.join(lines)

    except Exception as e:
        return False, '异常 %s: %s' % (type(e).__name__, e)
    finally:
        session.close()


def main():
    raw = (os.getenv('LONGHU_ACCOUNTS') or '').strip()
    if not raw:
        print('未配置 LONGHU_ACCOUNTS，退出')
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
