# -*- coding: utf-8 -*-
"""
name: 微信读书 阅读奖励领取
cron: 30 9 * * *

微信读书每日阅读时长奖励自动领取（体验卡或书币）。

功能:
1. 探测本周阅读奖励状态 (POST /weekly/exchange，isExchangeAward=0)
2. 逐个领取可领奖励 (POST /weekly/exchange，isExchangeAward=1)
3. 查询体验卡余额 (GET /pay/memberCardSummary)

依赖: pip install requests

环境变量:
    WEREAD_ACCOUNTS   必填, 多账号用换行分隔
        格式: wr_vid#wr_skey
        两个字段用 # 分隔

        wr_vid    用户 ID
        wr_skey   登录密钥

    获取方式:
        浏览器打开 weread.qq.com 并登录
        F12 → Application → Cookies
        取 wr_vid 与 wr_skey 两个值

    可选:
    WEREAD_PREFER_COIN   设为 2 优先领书币，默认 1 优先领体验卡

示例:
    export WEREAD_ACCOUNTS="123456#abcdefg"

注意:
    wr_skey 会过期，失效时返回 401，需重新从浏览器取。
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

SITE_NAME = '微信读书'
ENV_KEY = 'WEREAD_ACCOUNTS'
API = 'https://i.weread.qq.com'
PF = 'wechat'
TIMEOUT = 25
BASEVER = '8.2.6.20'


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
    """wr_vid#wr_skey"""
    out = []
    for line in raw.replace('&', '\n').split('\n'):
        line = line.strip()
        if not line:
            continue
        p = line.split('#')
        if len(p) < 2:
            print('[跳过] 格式错误（需 vid#skey）: %s' % mask(line))
            continue
        out.append({'vid': p[0].strip(), 'skey': p[1].strip()})
    return out


def headers_of(a):
    return {
        'User-Agent': 'WeRead/8.2.6 (iPhone; iOS 16.6; Scale/3.00)',
        'Content-Type': 'application/json',
        'Accept': '*/*',
        'basever': BASEVER,
        'channelid': 'AppStore',
        'v': BASEVER,
        'vid': str(a['vid']),
        'skey': a['skey'],
    }


def call(session, method, url, a, **kw):
    kw.setdefault('timeout', TIMEOUT)
    kw.setdefault('headers', headers_of(a))
    try:
        r = session.request(method, url, **kw)
        return r.status_code, r
    except Exception as e:
        return None, e


def run_account(a, index):
    session = requests.Session()
    session.trust_env = False
    lines, ok = [], True
    prefer_coin = os.getenv('WEREAD_PREFER_COIN', '') == '2'
    choice_type = 2 if prefer_coin else 1

    try:
        # 1. 探测（isExchangeAward=0）
        time.sleep(random.uniform(0.5, 1.2))
        body = {'awardLevelId': 0, 'unread': 1, 'isExchangeAward': 0,
                'pf': PF, 'awardChoiceType': 0}
        st, resp = call(session, 'POST', API + '/weekly/exchange', a, json=body)

        if st is None:
            return False, '请求异常: %s' % resp
        if st in (401, 499):
            return False, '鉴权失败 HTTP %d（wr_skey 已过期，需重新从浏览器获取）' % st
        if st != 200:
            return False, '探测失败 HTTP %d' % st

        try:
            data = resp.json()
        except Exception:
            return False, '返回非 JSON'

        read_min = int((data.get('readingTime') or 0) / 60)
        read_day = data.get('readingDay') or 0
        lines.append('阅读时长: %d 分钟 / 连续 %s 天' % (read_min, read_day))

        awards = []
        for x in (data.get('readtimeAwards') or []):
            x['_type'] = '时长'
            awards.append(x)
        for x in (data.get('readdayAwards') or []):
            x['_type'] = '天数'
            awards.append(x)

        pending = [x for x in awards if x.get('awardStatus') == 1]
        lines.append('待领奖励: %d 个' % len(pending))

        if not pending:
            return True, '\n'.join(lines)

        # 2. 逐个领取
        got_cards, got_coins, failed = 0, 0, 0
        for item in pending:
            level = item.get('awardLevelId')
            desc = item.get('awardLevelDesc') or ('档位%s' % level)
            choices = item.get('awardChoices') or []
            choice = next((c for c in choices if c.get('choiceType') == choice_type),
                          choices[0] if choices else {})
            gain = choice.get('awardNum', 1)
            gain_type = choice.get('choiceType', choice_type)
            name = ('%d天体验卡' % gain) if gain_type == 1 else ('%d书币' % gain)

            time.sleep(random.uniform(0.8, 1.5))
            ex = {'unread': 1, 'awardChoiceType': choice_type,
                  'awardLevelId': level, 'isExchangeAward': 1, 'pf': PF}
            st2, resp2 = call(session, 'POST', API + '/weekly/exchange', a, json=ex)
            if st2 != 200:
                failed += 1
                lines.append('  %s[%s] 失败 HTTP %s' % (item['_type'], desc, st2))
                continue
            try:
                d2 = resp2.json()
            except Exception:
                d2 = {}
            bad = d2.get('errcode') or d2.get('errCode') or (d2.get('succ') == 0)
            if bad:
                failed += 1
                lines.append('  %s[%s] 失败: %s'
                             % (item['_type'], desc,
                                d2.get('errmsg') or d2.get('errMsg') or ''))
                continue
            if gain_type == 1:
                got_cards += gain
            else:
                got_coins += gain
            lines.append('  %s[%s] 领取 +%s' % (item['_type'], desc, name))

        lines.append('领取结果: 体验卡+%d天 / 书币+%d / 失败%d'
                     % (got_cards, got_coins, failed))
        if failed:
            ok = False

        # 3. 余额
        time.sleep(random.uniform(0.5, 1.2))
        st3, resp3 = call(session, 'GET', API +
                          '/pay/memberCardSummary?pf=%s&sn=1&source=profile' % PF, a)
        if st3 == 200:
            try:
                d3 = resp3.json()
                days = d3.get('remainDays') or d3.get('cardDays') or ''
                if days != '':
                    lines.append('体验卡余额: %s 天' % days)
            except Exception:
                pass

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
        block = '账号%d [%s]\n%s' % (i, mask(a['vid']), msg)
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
