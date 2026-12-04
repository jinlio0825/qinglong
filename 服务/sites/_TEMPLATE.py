# -*- coding: utf-8 -*-
"""
站点适配模板（87 站统一遵循此结构）
=====================================

name: <站点名> <活动类型>
cron: <定时规则>

<一句话说明这个脚本做什么>

功能:
1. <活动1> (<接口>)
2. <活动2> (<接口>)

依赖: pip install requests

环境变量:
    <SITE_ID>_ACCOUNTS   必填, 多账号用换行或 & 分隔
        格式: <凭据格式说明>
        <凭据获取方式: 抓包哪个页面/接口，取哪个字段>

示例:
    export <SITE_ID>_ACCOUNTS="xxx"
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

# ------------------------------------------------------------------
# 配置区
# ------------------------------------------------------------------
SITE_NAME = '<站点名>'
ENV_KEY = '<SITE_ID>_ACCOUNTS'
TIMEOUT = 20
RETRY = 2


# ------------------------------------------------------------------
# 通知（青龙内置，不存在则跳过）
# ------------------------------------------------------------------
def notify(title, content):
    try:
        from notify import send
        send(title, content)
    except Exception:
        print('[通知] 未加载 notify 模块，跳过')


# ------------------------------------------------------------------
# 工具
# ------------------------------------------------------------------
def mask(s):
    """脱敏：只保留前 4 位和后 4 位"""
    s = str(s or '')
    if len(s) <= 8:
        return s[:2] + '***'
    return s[:4] + '***' + s[-4:]


def new_session():
    s = requests.Session()
    s.trust_env = False
    return s


def request(session, method, url, **kw):
    """带重试的请求"""
    kw.setdefault('timeout', TIMEOUT)
    last = None
    for i in range(RETRY + 1):
        try:
            r = session.request(method, url, **kw)
            return r
        except Exception as e:
            last = e
            if i < RETRY:
                time.sleep(1 + i)
    raise last


# ------------------------------------------------------------------
# 单账号逻辑
# ------------------------------------------------------------------
def run_account(account, index):
    """返回 (是否成功, 结果描述)"""
    session = new_session()
    try:
        # TODO: 实现该站的具体签到逻辑
        # 1. 用 account 构造请求头/参数
        # 2. 调用签到接口
        # 3. 解析结果，判断成功/已签到/失败
        time.sleep(random.uniform(1, 3))   # 防风控
        return True, '待实现'
    except Exception as e:
        return False, '%s: %s' % (type(e).__name__, e)
    finally:
        session.close()


# ------------------------------------------------------------------
# 主流程
# ------------------------------------------------------------------
def main():
    raw = (os.getenv(ENV_KEY) or '').strip()
    if not raw:
        print('未配置环境变量 %s' % ENV_KEY)
        return 0

    accounts = [x.strip() for x in raw.replace('&', '\n').split('\n') if x.strip()]
    print('%s：共 %d 个账号' % (SITE_NAME, len(accounts)))

    lines = []
    ok_cnt = 0
    for i, acc in enumerate(accounts, 1):
        ok, msg = run_account(acc, i)
        if ok:
            ok_cnt += 1
        lines.append('账号%d [%s] %s' % (i, mask(acc), msg))
        print(lines[-1])

    summary = '%s：成功 %d/%d\n\n%s' % (SITE_NAME, ok_cnt, len(accounts), '\n'.join(lines))
    print('\n' + summary)
    notify(SITE_NAME, summary)
    return 0 if ok_cnt == len(accounts) else 1


if __name__ == '__main__':
    try:
        sys.exit(main())
    except Exception:
        traceback.print_exc()
        sys.exit(1)
