# -*- coding: utf-8 -*-
"""
name: 九号出行 每日签到
cron: 0 9 * * *

九号出行（Segway-Ninebot）App 每日签到，连续签到有额外奖励。

功能:
1. 查询签到状态 (GET /portal/api/user-sign/v2/status)
   └─ 返回连续签到天数、今日是否已签
2. 未签则执行签到 (POST /portal/api/user-sign/v2/sign)

依赖: pip install requests

环境变量:
    NINEBOT_ACCOUNTS   必填, 多账号用换行或 & 分隔
        格式: deviceId#authorization#UserAgent
        三个字段用 # 分隔, 缺一不可

        deviceId      设备 ID, App 首次启动生成的 UUID
        authorization 登录令牌, 抓包请求头 Authorization 的值
        UserAgent     抓包时所用设备的 UA, 需与 authorization 配套

    获取方式:
        用抓包工具(如 HttpCanary/Stream)抓九号出行 App
        筛选任何 /portal/api/ 开头的请求，从请求头取
        Authorization 和 User-Agent；
        deviceId 在请求体里或 App 设置-关于 中可见

示例:
    export NINEBOT_ACCOUNTS="550e8400-e29b-41d4-a716-446655440000#eyJhbGciOi...#Mozilla/5.0 (Linux; Android 13)"

注意:
    authorization 有效期较长但非永久, 失效会返回 code!=0, 需重新抓包
"""

import os
import sys
import time
import random
import traceback
from datetime import datetime

try:
    import requests
    from urllib3.util.retry import Retry
    from requests.adapters import HTTPAdapter
except ImportError:
    print('缺少依赖: pip install requests')
    sys.exit(1)

SITE_NAME = '九号出行'
ENV_KEY = 'NINEBOT_ACCOUNTS'
BASE = 'https://cn-cbu-gateway.ninebot.com'
SIGN_URL = BASE + '/portal/api/user-sign/v2/sign'
STATUS_URL = BASE + '/portal/api/user-sign/v2/status'
TIMEOUT = (10, 30)
RETRY = 3


def notify(title, content):
    try:
        from notify import send
        send(title, content)
    except Exception:
        print('[通知] 未加载 notify 模块，跳过')


def mask(s):
    s = str(s or '')
    return s[:4] + '***' if len(s) > 6 else '***'


def make_session():
    """带重试策略的会话"""
    retry = Retry(
        total=RETRY,
        backoff_factor=1,
        status_forcelist=[408, 429, 500, 502, 503, 504],
        allowed_methods=['HEAD', 'GET', 'POST'],
    )
    s = requests.Session()
    s.mount('https://', HTTPAdapter(max_retries=retry))
    return s


def parse_accounts(raw):
    """解析 deviceId#authorization#ua"""
    out = []
    for line in raw.replace('&', '\n').split('\n'):
        line = line.strip()
        if not line:
            continue
        parts = line.split('#')
        if len(parts) < 3:
            print('[跳过] 格式错误（需 deviceId#authorization#ua）: %s' % mask(line))
            continue
        out.append({
            'deviceId': parts[0].strip(),
            'authorization': parts[1].strip(),
            # UA 里可能含 # 号，剩余部分全部拼回
            'ua': '#'.join(parts[2:]).strip(),
        })
    return out


def call(session, method, url, headers, **kw):
    """请求 + 随机延迟 + 异常兜底"""
    time.sleep(random.uniform(0.5, 1.5))
    try:
        r = session.request(method, url, headers=headers, timeout=TIMEOUT, **kw)
        r.raise_for_status()
        return r.json()
    except requests.exceptions.RequestException as e:
        return {'code': -1, 'msg': str(e)}


def run_account(acc, index):
    """返回 (是否成功, 多行描述)"""
    headers = {
        'Authorization': acc['authorization'],
        'language': 'zh',
        'User-Agent': acc['ua'],
        'Accept-Encoding': 'gzip, deflate',
        'Connection': 'keep-alive',
    }
    session = make_session()
    lines = []
    try:
        # 1. 查状态
        ts = int(datetime.now().timestamp() * 1000)
        st = call(session, 'GET', '%s?t=%d' % (STATUS_URL, ts), headers)

        if st.get('code') != 0:
            msg = st.get('msg') or str(st)
            return False, '登录校验失败: %s（authorization 可能已失效，需重新抓包）' % msg

        data = st.get('data') or {}
        days = data.get('consecutiveDays', '')
        signed = data.get('currentSignStatus') == 1
        lines.append('连续签到: %s 天' % days)
        lines.append('今日状态: %s' % ('已签到' if signed else '未签到'))

        if signed:
            return True, '\n'.join(lines)

        # 2. 签到
        res = call(session, 'POST', SIGN_URL, headers,
                   json={'deviceId': acc['deviceId']})
        if res.get('code') == 0:
            lines.append('签到结果: 成功 %s' % (res.get('msg') or ''))
            return True, '\n'.join(lines)
        else:
            lines.append('签到结果: 失败 %s' % (res.get('msg') or res))
            return False, '\n'.join(lines)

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
    for i, acc in enumerate(accounts, 1):
        ok, msg = run_account(acc, i)
        ok_cnt += 1 if ok else 0
        block = '账号%d [%s]\n%s' % (i, mask(acc['deviceId']), msg)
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
