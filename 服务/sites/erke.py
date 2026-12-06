# -*- coding: utf-8 -*-
"""
name: 鸿星尔克会员 签到+积分
cron: 15 10 * * *

鸿星尔克（ERKE）会员小程序签到得积分，并查询积分明细。

功能:
1. 查询积分明细 (GET /integral_record.json)
2. 会员签到 (POST /sign/member_sign.json)

依赖: pip install requests

环境变量:
    ERKE_ACCOUNTS   必填, 多账号用换行分隔
        格式: memberId#enterpriseId#unionid#openid#wxOpenid
        五个字段用 # 分隔

        memberId      会员 ID
        enterpriseId  企业 ID（同时用作请求头 sign）
        unionid       微信 unionid
        openid        微信 openid
        wxOpenid      微信 wxOpenid（通常与 openid 相同）

    获取方式:
        抓包「鸿星尔克」会员小程序 hope.demogic.com 任一请求
        从请求体取上述字段，参考请求体里的 memberId / enterpriseId 等

签名说明:
    timestamp = GMT+8 "YYYY-MM-DD HH:MM:SS"
    transId   = appid + timestamp
    sign_str  = timestamp=..transId=..secret=damogic8888random=..memberId=..
    sign      = MD5(sign_str)
    （secret 为 App 内置常量，已内置本脚本）

示例:
    export ERKE_ACCOUNTS="12345#ent001#union001#open001#wxopen001"
"""

import os
import sys
import time
import json
import random
import hashlib
import traceback
from datetime import datetime, timezone, timedelta

try:
    import requests
except ImportError:
    print('缺少依赖: pip install requests')
    sys.exit(1)

SITE_NAME = '鸿星尔克'
BASE = 'https://hope.demogic.com/gic-wx-app'
APPID = 'wxa1f1fa3785a47c7d'
SECRET = 'damogic8888'
TIMEOUT = 30
TZ8 = timezone(timedelta(hours=8))

UA = ('Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 '
      '(KHTML, like Gecko) Chrome/132.0.0.0 Safari/537.36 '
      'MicroMessenger/7.0.20.1781 NetType/WIFI '
      'MiniProgramEnv/Windows WindowsWechat XWEB/17071')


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
    out = []
    for line in raw.replace('&', '\n').split('\n'):
        line = line.strip()
        if not line:
            continue
        p = line.split('#')
        if len(p) < 5:
            print('[跳过] 字段不足（需 5 段）: %s' % mask(line))
            continue
        out.append({
            'memberId': p[0].strip(),
            'enterpriseId': p[1].strip(),
            'unionid': p[2].strip(),
            'openid': p[3].strip(),
            'wxOpenid': p[4].strip(),
        })
    return out


def gmt8_time():
    """GMT+8 时间，格式 'YYYY-MM-DD HH:MM:SS'"""
    return datetime.now(TZ8).strftime('%Y-%m-%d %H:%M:%S')


def calc_sign(appid, member_id, timestamp=None):
    """计算签到签名"""
    ts = timestamp or gmt8_time()
    rnd = random.randint(0, 9999999)
    trans_id = appid + ts
    s = ('timestamp=%s' % ts + 'transId=%s' % trans_id +
         'secret=%s' % SECRET + 'random=%s' % rnd +
         'memberId=%s' % member_id)
    return {
        'sign': hashlib.md5(s.encode()).hexdigest(),
        'timestamp': ts,
        'transId': trans_id,
        'random': rnd,
    }


def headers_of(a, sign_value=None, json_body=False):
    h = {
        'User-Agent': UA,
        'Pragma': 'no-cache',
        'Cache-Control': 'no-cache',
        'sign': sign_value or a['enterpriseId'],
        'channelEntrance': 'wx_app',
        'xweb_xhr': '1',
        'Sec-Fetch-Site': 'cross-site',
        'Sec-Fetch-Mode': 'cors',
        'Sec-Fetch-Dest': 'empty',
        'Referer': 'https://servicewechat.com/%s/85/page-frame.html' % APPID,
        'Accept-Language': 'zh-CN,zh;q=0.9',
        'Content-Type': ('application/json;charset=UTF-8' if json_body
                         else 'application/x-www-form-urlencoded'),
    }
    return h


def call(session, method, url, a, **kw):
    kw.setdefault('timeout', TIMEOUT)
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
    for k in ('code', 'status', 'resultCode'):
        v = d.get(k)
        if str(v) in ('0', '200', '20000'):
            return True
    if d.get('success') is True:
        return True
    return False


def msg_of(d):
    if not isinstance(d, dict):
        return str(d)[:100]
    return (d.get('msg') or d.get('message') or d.get('errMsg')
            or d.get('error') or '')


def run_account(a, index):
    session = requests.Session()
    session.trust_env = False
    lines, ok = [], True
    try:
        # 1. 积分明细（兼作凭据校验）
        time.sleep(random.uniform(0.5, 1.2))
        ig = call(session, 'GET',
                  BASE + '/integral_record.json?currentPage=1&pageSize=5',
                  a, headers=headers_of(a))
        if is_ok(ig):
            d = ig.get('data') or ig.get('result')
            pts = ''
            if isinstance(d, dict):
                pts = (d.get('integral') or d.get('totalIntegral')
                       or d.get('usableIntegral') or '')
            if pts != '':
                lines.append('当前积分: %s' % pts)
            else:
                lines.append('凭据: 有效')
        else:
            m = msg_of(ig)
            if any(w in str(m) for w in ('登录', '失效', '未授权', 'token')):
                return False, '凭据失效: %s（需重新抓包）' % m
            lines.append('积分查询: %s' % (m or '未返回'))

        # 2. 签到
        time.sleep(random.uniform(0.8, 1.5))
        sd = calc_sign(APPID, a['memberId'])
        body = {
            'source': 'wxapp',
            'memberId': a['memberId'],
            'cliqueId': '-1',
            'cliqueMemberId': '-1',
            'useClique': 0,
            'enterpriseId': a['enterpriseId'],
            'unionid': a['unionid'],
            'openid': a['openid'],
            'wxOpenid': a['wxOpenid'],
            'sign': sd['sign'],
            'random': sd['random'],
            'appid': APPID,
            'transId': sd['transId'],
            'timestamp': sd['timestamp'],
            'gicWxaVersion': '3.9.56',
            'launchOptions': json.dumps({
                'path': 'pages/authorize/authorize', 'query': {},
                'scene': 1101, 'referrerInfo': {}, 'apiCategory': 'default',
            }, separators=(',', ':')),
        }
        r = call(session, 'POST', BASE + '/sign/member_sign.json', a,
                 headers=headers_of(a, json_body=True), json=body)
        m = msg_of(r)
        if is_ok(r):
            gain = ''
            d = r.get('data') or r.get('result')
            if isinstance(d, dict):
                gain = d.get('integral') or d.get('reward') or d.get('points') or ''
            lines.append('签到: 成功%s' % ((' +%s 积分' % gain) if gain != '' else ''))
        elif any(w in str(m) for w in ('已签', '重复', '已完成')):
            lines.append('签到: 今日已签到')
        else:
            lines.append('签到: 失败 %s' % (m or '未知'))
            ok = False

        return ok, '\n'.join(lines)

    except Exception as e:
        return False, '异常 %s: %s' % (type(e).__name__, e)
    finally:
        session.close()


def main():
    raw = (os.getenv('ERKE_ACCOUNTS') or '').strip()
    if not raw:
        print('未配置 ERKE_ACCOUNTS，退出')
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
        block = '账号%d [%s]\n%s' % (i, mask(a['memberId']), msg)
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
