# -*- coding: utf-8 -*-
"""
name: 爱奇艺 签到+抽奖+权益
cron: 40 10 * * *

爱奇艺 VIP 每日任务：摇一摇抽奖、等级权益领取、白金抽奖。

功能:
1. 查询会员信息 (GET serv.vip.iqiyi.com/vipgrowth/query.action)
2. 每天摇一摇抽奖 (GET act.vip.iqiyi.com/shake-api/lottery，循环到次数用完)
3. 领取 V7 等级权益 (POST act.vip.iqiyi.com/level-right/receive)
4. 白金抽奖：领次数 (giveTimes) + 抽奖 (lotto/lottery)

依赖: pip install requests

环境变量:
    IQIYI_ACCOUNTS   必填, 多账号用换行分隔
        格式: Cookie 完整串（必须含 P00001，建议含 P00002/P00003）
        获取方式: 浏览器登录 iqiyi.com
                 F12 → Application → Cookies → 复制整条 Cookie

示例:
    export IQIYI_ACCOUNTS="P00001=xxx; P00002=yyy; P00003=zzz; ..."

注意:
    - P00001 是核心鉴权字段，缺失则全部接口失败
    - P00002 是用户信息（URL 编码的 JSON），用于显示昵称
    - 该站风控较轻，但抽奖有频率限制，脚本内置 3 秒间隔
"""

import os
import sys
import json
import time
import random
import traceback
from urllib.parse import unquote

try:
    import requests
except ImportError:
    print('缺少依赖: pip install requests')
    sys.exit(1)

SITE_NAME = '爱奇艺'
TIMEOUT = 25

GROWTH_URL = 'http://serv.vip.iqiyi.com/vipgrowth/query.action'
SHAKE_URL = 'https://act.vip.iqiyi.com/shake-api/lottery'
LEVEL_URL = 'https://act.vip.iqiyi.com/level-right/receive'
DRAW_URL = 'https://iface2.iqiyi.com/aggregate/3.0/lottery_activity'
GIVE_URL = 'https://pcell.iqiyi.com/lotto/giveTimes'
LOTTO_URL = 'https://pcell.iqiyi.com/lotto/lottery'

SHAKE_ACT = '0k9GkUcjqqj4tne8'
LOTTO_ACT = 'bcf9d354bc9f677c'
LEVEL_CODE = 'k8sj74234c683f'

UA = ('Mozilla/5.0 (Linux; Android 8.0.0; FRD-AL10) AppleWebKit/537.36 '
      '(KHTML, like Gecko) Chrome/119.0.0.0 Mobile Safari/537.36')


def notify(title, content):
    try:
        from notify import send
        send(title, content)
    except Exception:
        print('[通知] 未加载 notify 模块，跳过')


def mask(s):
    s = str(s or '')
    return s[:6] + '***' if len(s) > 10 else '***'


def parse_cookie(cookie):
    """从 Cookie 串提取关键字段"""
    def get(key):
        for part in cookie.split(';'):
            part = part.strip()
            if part.startswith(key + '='):
                return part.split('=', 1)[1]
        return ''
    return {
        'P00001': get('P00001'),
        'P00002': get('P00002'),
        'P00003': get('P00003'),
        'dfp': get('__dfp'),
        'qyid': get('QC005'),
    }


def parse_accounts(raw):
    out = []
    for line in raw.split('\n'):
        line = line.strip()
        if not line:
            continue
        c = parse_cookie(line)
        if not c['P00001']:
            print('[跳过] Cookie 缺 P00001: %s' % mask(line))
            continue
        out.append({'cookie': line, **c})
    return out


def call(session, method, url, **kw):
    kw.setdefault('timeout', TIMEOUT)
    kw.setdefault('headers', {'User-Agent': UA})
    try:
        r = session.request(method, url, **kw)
        if r.status_code >= 400:
            return {'code': r.status_code, 'msg': 'HTTP %d' % r.status_code}
        return r.json()
    except Exception as e:
        return {'code': -1, 'msg': str(e)}


def nickname_of(p00002):
    """P00002 是 URL 编码的 JSON"""
    try:
        obj = json.loads(unquote(p00002, encoding='utf-8'))
        nk = obj.get('nickname') or ''
        un = obj.get('user_name') or ''
        return nk or (un[:3] + '****' if len(un) > 7 else un)
    except Exception:
        return ''


def do_shake(session, p00001, max_round=15):
    """摇一摇抽奖，循环到次数用完"""
    awards = []
    for i in range(max_round):
        if i:
            time.sleep(3)
        params = {
            'P00001': p00001,
            'lotteryType': '0',
            'actCode': SHAKE_ACT,
            'extendParams': json.dumps({
                'appIds': 'iqiyi_pt_vip_iphone_video_autorenew_12m_348yuan_v2',
                'supportSk2Identity': True,
                'testMode': '0',
                'iosSystemVersion': '17.4',
                'bundleId': 'com.qiyi.iphone',
            }, separators=(',', ':')),
        }
        r = call(session, 'GET', SHAKE_URL, params=params)
        if r.get('code') == 'A00000':
            title = (r.get('data') or {}).get('title')
            if title:
                awards.append(title)
            continue
        if '次数用完' in str(r.get('msg')):
            break
        break
    return awards


def do_lotto(session, p00001):
    """白金抽奖：先领次数，再抽 5 次"""
    for code in ('browseWeb', 'browseWeb', 'bookingMovie'):
        call(session, 'GET', GIVE_URL, params={
            'actCode': LOTTO_ACT, 'timesCode': code, 'P00001': p00001})
        time.sleep(0.5)

    gifts = []
    for _ in range(5):
        time.sleep(1)
        r = call(session, 'GET', LOTTO_URL, params={
            'actCode': LOTTO_ACT, 'P00001': p00001})
        name = ((r.get('data') or {}).get('giftName') or '')
        if name and '未中奖' not in name:
            gifts.append(name)
    return gifts


def run_account(a, index):
    session = requests.Session()
    session.trust_env = False
    lines, ok = [], True
    p1 = a['P00001']
    try:
        nick = nickname_of(a['P00002'])
        if nick:
            lines.append('用户: %s' % nick)

        # 1. 会员信息
        time.sleep(random.uniform(0.5, 1.2))
        gi = call(session, 'GET', GROWTH_URL, params={'P00001': p1})
        if gi.get('code') not in ('A00000', '', None) and not isinstance(gi.get('data'), dict):
            lines.append('会员信息: %s' % (gi.get('msg') or '未返回'))
        else:
            d = gi.get('data') or {}
            level = d.get('level') or ''
            if level != '':
                lines.append('会员等级: V%s' % level)

        # 2. 摇一摇
        shake = do_shake(session, p1)
        lines.append('摇一摇: %s' % ('、'.join(shake) if shake else '无中奖'))

        # 3. 等级权益
        time.sleep(random.uniform(0.8, 1.5))
        lr = call(session, 'POST', LEVEL_URL,
                  data={'code': LEVEL_CODE, 'P00001': p1})
        lines.append('等级权益: %s' % (lr.get('msg') or '未返回'))

        # 4. 白金抽奖
        gifts = do_lotto(session, p1)
        lines.append('白金抽奖: %s' % ('、'.join(gifts) if gifts else '未中奖'))

        return ok, '\n'.join(lines)

    except Exception as e:
        return False, '异常 %s: %s' % (type(e).__name__, e)
    finally:
        session.close()


def main():
    raw = (os.getenv('IQIYI_ACCOUNTS') or '').strip()
    if not raw:
        print('未配置 IQIYI_ACCOUNTS，退出')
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
        block = '账号%d [%s]\n%s' % (i, mask(a['P00001']), msg)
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
