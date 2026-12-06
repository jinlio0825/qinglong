# -*- coding: utf-8 -*-
"""
name: 同程旅行 签到+任务
cron: 50 9 * * *

同程旅行「领福利」小程序签到、任务领取。

功能:
1. 查询签到状态并自动签到 (POST /index/signIndex)
2. 拉取任务列表 (POST /task/taskList)
3. 开始任务 (POST /task/start)
4. 完成任务 (POST /task/finish)
5. 领取任务奖励 (POST /task/receive)

依赖: pip install requests

环境变量:
    LY_ACCOUNTS   必填, 多账号用 & 或 @ 分隔
        格式: phone#apptoken#device
        三个字段用 # 分隔

        phone      手机号
        apptoken   登录令牌
        device     设备标识

    获取方式:
        抓包同程旅行 App → 进入「领福利」→ 点击签到
        查看 https://app.17u.cn/welfarecenter/index/signIndex 请求头
        提取 phone、apptoken、device 三个值

示例:
    export LY_ACCOUNTS="13800138000#abc123#device-xyz"
"""

import os
import sys
import time
import random
import traceback
from datetime import datetime

try:
    import requests
except ImportError:
    print('缺少依赖: pip install requests')
    sys.exit(1)

SITE_NAME = '同程旅行'
ENV_KEY = 'LY_ACCOUNTS'
BASE = 'https://app.17u.cn/welfarecenter'
SIGN_URL = BASE + '/index/signIndex'
TASK_LIST_URL = BASE + '/task/taskList?version=11.0.7'
TASK_START_URL = BASE + '/task/start'
TASK_FINISH_URL = BASE + '/task/finish'
TASK_RECEIVE_URL = BASE + '/task/receive'
TIMEOUT = 30

UA = ('Mozilla/5.0 (iPhone; CPU iPhone OS 17_0_3 like Mac OS X) '
      'AppleWebKit/605.1.15 (KHTML, like Gecko) Mobile/15E148 '
      'TcTravel/11.0.0 tctype/wk')


def notify(title, content):
    try:
        from notify import send
        send(title, content)
    except Exception:
        print('[通知] 未加载 notify 模块，跳过')


def mask(s):
    s = str(s or '')
    return s[:4] + '****' if len(s) > 7 else '***'


def parse_accounts(raw):
    """phone#apptoken#device，多账号 & 或 @ 分隔"""
    out = []
    txt = raw.replace('@', '\n').replace('&', '\n')
    for line in txt.split('\n'):
        line = line.strip()
        if not line:
            continue
        p = line.split('#')
        if len(p) < 3:
            print('[跳过] 格式错误（需 phone#apptoken#device）: %s' % mask(line))
            continue
        out.append({'phone': p[0].strip(), 'token': p[1].strip(),
                    'device': p[2].strip()})
    return out


def headers_of(a):
    return {
        'accept': 'application/json, text/plain, */*',
        'phone': a['phone'],
        'channel': '1',
        'apptoken': a['token'],
        'sec-fetch-site': 'same-site',
        'accept-language': 'zh-CN,zh-Hans;q=0.9',
        'sec-fetch-mode': 'cors',
        'origin': 'https://m.17u.cn',
        'user-agent': UA,
        'referer': 'https://m.17u.cn/',
        'device': a['device'],
        'denc': 'br',
        'sv': '3',
        'secver': '4',
        'aenc': 'br',
        'Os-Type': '1',
        'sec-fetch-dest': 'empty',
        'content-type': 'application/json',
    }


def call(session, url, a, body=None):
    try:
        r = session.post(url, headers=headers_of(a), json=body or {},
                         timeout=TIMEOUT)
        if r.status_code >= 400:
            return {'code': r.status_code, 'msg': 'HTTP %d' % r.status_code}
        return r.json()
    except Exception as e:
        return {'code': -1, 'msg': str(e)}


def is_ok(d):
    if not isinstance(d, dict):
        return False
    for k in ('code', 'retcode', 'resultCode', 'status'):
        v = d.get(k)
        if str(v) in ('0', '200'):
            return True
        if v is True:
            return True
    return False


def msg_of(d):
    if not isinstance(d, dict):
        return str(d)[:100]
    return d.get('msg') or d.get('message') or d.get('errmsg') or ''


def run_account(a, index):
    session = requests.Session()
    session.trust_env = False
    lines, ok = [], True
    try:
        # 1. 签到
        time.sleep(random.uniform(0.6, 1.2))
        r = call(session, SIGN_URL, a, {})
        m = msg_of(r)
        if '失效' in str(m) or '登录' in str(m) or 'token' in str(m).lower():
            return False, 'token 失效: %s（需重新抓包）' % m
        if is_ok(r):
            gain = ''
            d = r.get('data')
            if isinstance(d, dict):
                gain = d.get('mileage') or d.get('integral') or d.get('score') or ''
            lines.append('签到: 成功%s' % ((' +%s' % gain) if gain != '' else ''))
        elif '已签' in str(m) or '重复' in str(m):
            lines.append('签到: 今日已签到')
        else:
            lines.append('签到: %s' % (m or '未知'))
            ok = False

        # 2. 任务列表
        time.sleep(random.uniform(0.8, 1.5))
        tl = call(session, TASK_LIST_URL, a, {})
        done, skip = 0, 0
        if is_ok(tl):
            tasks = tl.get('data') or {}
            if isinstance(tasks, dict):
                tasks = tasks.get('taskList') or tasks.get('list') or []
            for t in (tasks or [])[:15]:
                if not isinstance(t, dict):
                    continue
                code = t.get('taskCode') or t.get('code')
                tid = t.get('id')
                status = t.get('status')
                if not code:
                    continue
                # 待领奖
                if status in (2, '2', 'finish', 'complete') and tid:
                    time.sleep(random.uniform(1.2, 2))
                    rr = call(session, TASK_RECEIVE_URL, a, {'id': tid})
                    if is_ok(rr):
                        done += 1
                    else:
                        skip += 1
                    continue
                # 开始 + 完成
                time.sleep(random.uniform(1.2, 2))
                call(session, TASK_START_URL, a, {'taskCode': code})
                time.sleep(random.uniform(1.2, 2))
                fr = call(session, TASK_FINISH_URL, a, {'id': tid or code})
                if is_ok(fr):
                    done += 1
                else:
                    skip += 1
        lines.append('任务: 完成 %d / 跳过 %d' % (done, skip))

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
        block = '账号%d [%s]\n%s' % (i, mask(a['phone']), msg)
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
