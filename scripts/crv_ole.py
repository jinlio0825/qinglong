# -*- coding: utf-8 -*-
"""
name: 华润通 Ole 签到
cron: 10 9 * * *

华润通旗下 Ole 精品超市小程序每日签到，签到得积分。

功能:
1. 门店签到 (POST /vgdt-fea-app-member/front_api/member_sign)

依赖: pip install requests

环境变量:
    CRV_OLE_ACCOUNTS   必填, 多账号用换行分隔
        格式: session_id#device_name#unique#oleWxOpenId#shopCode
        五个字段用 # 分隔，缺一不可（shopCode 可留空用默认 205368）

        session_id    会话 ID, 抓包请求头 sessionId
        device_name   设备名称, 通常是手机号, 抓包请求头 Device-Name
        unique        唯一标识, 抓包请求头 unique
        oleWxOpenId   微信 openid, 抓包请求头 oleWxOpenId
        shopCode      门店编码, 抓包请求头 shopCode

    获取方式:
        抓包「Ole」小程序任一 /vgdt_app_api/ 请求，
        从请求头复制上述 5 个字段。
        sessionId 有效期有限，失效后需重新抓包。

示例:
    export CRV_OLE_ACCOUNTS="abc123#13800138000#uuid-xxx#oXYZ123#205368"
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

SITE_NAME = '华润通Ole'
ENV_KEY = 'CRV_OLE_ACCOUNTS'
BASE = 'https://ole-app.crvole.com.cn/vgdt_app_api/v1'
SIGN_PATH = '/vgdt-fea-app-member/front_api/member_sign'
TIMEOUT = 20
DEFAULT_SHOP = '205368'
DEFAULT_CITY = 'c_region_11122'

UA = ('Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 '
      '(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36 '
      'MicroMessenger/7.0.20.1781(0x6700143B) NetType/WIFI '
      'MiniProgramEnv/Mac MacWechat/3.8.7 UnifiedPCMacWechat XWEB/13910')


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
    """session_id#device_name#unique#oleWxOpenId[#shopCode]"""
    out = []
    for line in raw.replace('&', '\n').split('\n'):
        line = line.strip()
        if not line:
            continue
        p = line.split('#')
        if len(p) < 4:
            print('[跳过] 字段不足（需 4~5 段）: %s' % mask(line))
            continue
        out.append({
            'session_id': p[0].strip(),
            'device_name': p[1].strip(),
            'unique': p[2].strip(),
            'oleWxOpenId': p[3].strip(),
            'shopCode': (p[4].strip() if len(p) > 4 and p[4].strip() else DEFAULT_SHOP),
        })
    return out


def headers_of(a):
    return {
        'User-Agent': UA,
        'Content-Type': 'application/json',
        'Tenant-Channel': 'OLE',
        'cityId': DEFAULT_CITY,
        'oleWxOpenId': a['oleWxOpenId'],
        'Tenant': 'VGDT',
        'sessionId': a['session_id'],
        'Device-Name': a['device_name'],
        'unique': a['unique'],
        'channel': 'wxmini',
        'shopCode': a['shopCode'],
        'os': 'ios',
        'appVersion': '1.10.17',
        'Referer': 'https://servicewechat.com/wx6c61aaeba1551439/93/page-frame.html',
        'Accept-Language': 'zh-CN,zh;q=0.9',
    }


def run_account(a, index):
    """返回 (是否成功, 描述)"""
    url = BASE + SIGN_PATH
    payload = {'enter_shop_code': a['shopCode']}
    session = requests.Session()
    session.trust_env = False
    try:
        time.sleep(random.uniform(0.5, 1.5))
        r = session.post(url, json=payload, headers=headers_of(a), timeout=TIMEOUT)
        if r.status_code >= 400:
            return False, 'HTTP %d' % r.status_code
        try:
            data = r.json()
        except Exception:
            return False, '返回非 JSON（可能 sessionId 失效）'

        # 兼容多种返回约定
        if isinstance(data, dict):
            ok = (data.get('success') is True
                  or data.get('code') in (0, 200, '0', '200')
                  or data.get('resultCode') in (0, '0', 200, '200'))
            msg = (data.get('message') or data.get('msg') or data.get('error') or '')
            if ok:
                return True, '签到成功 %s' % msg
            # 已签到视为正常
            if '已签' in str(msg) or '重复' in str(msg):
                return True, '已签到 %s' % msg
            return False, '签到失败 %s' % (msg or str(data)[:120])
        return False, '返回格式异常'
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
        block = '账号%d [%s] %s' % (i, mask(a['device_name']), msg)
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
