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
    WEREAD_FLIP         1=周二使用可用翻牌次数，每次运行最多一次
    WEREAD_SHELF        1=周五同步本期已领取的限免书，不邀请或兑换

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
from datetime import datetime, timedelta, timezone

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
    accounts = {}
    for line in raw.replace('&', '\n').split('\n'):
        line = line.strip()
        if not line:
            continue
        vid, _, skey = (v.strip() for v in line.partition('#'))
        if not vid or not skey or any(not v.isascii() or not v.isprintable() or ';' in v for v in (vid, skey)):
            print('[跳过] 格式错误（需 vid#skey）')
            continue
        accounts[vid] = {'vid': vid, 'skey': skey}
    return list(accounts.values())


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
        r = session.request(method, url, allow_redirects=False, **kw)
        return r.status_code, r
    except Exception as e:
        return None, e


def weekly_json(session, a, method, url, **kw):
    status, response = call(session, method, url, a, **kw)
    if status != 200:
        raise ValueError('未确认请求结果')
    data = response.json()
    if not isinstance(data, dict) or any(str(data.get(k, 0)) != '0' for k in ('errcode', 'errCode')):
        raise ValueError('活动返回异常')
    return data


def flip_once(session, a):
    base = 'https://weread.qq.com/flip-card-game/api/'
    headers = {'Cookie': f"wr_vid={a['vid']}; wr_skey={a['skey']}",
               'Referer': 'https://weread.qq.com/flip-card-game', 'Accept': 'application/json'}
    params = {'pf': 'ios', 'platform': 'ios_html'}

    def query():
        return weekly_json(session, a, 'GET', base + 'flipCardList', headers=headers, params=params)

    data = query()
    left = data.get('remainingCount')
    if type(left) is not int or left < 0:
        raise ValueError('次数未知')
    if not left:
        return '本周暂无翻牌次数'
    history, cards = data.get('flipList'), data.get('cardList')
    if not isinstance(history, list) or not isinstance(cards, list):
        raise ValueError('牌面未知')
    used = {x.get('cardIndex') for x in cards + history if isinstance(x, dict)}
    used.update(x for x in history if type(x) is int)
    options = data.get('initialList') or cards
    index = next((i for i, item in enumerate(options) if isinstance(item, dict)
                  and item.get('status') == 0 and i not in used), None)
    if index is None or len(history) >= 6:
        return '未找到可翻的牌，跳过'
    weekly_json(session, a, 'GET', base + 'flipCardFlip', headers=headers,
                params=dict(params, cardIndex=index, giftIndex=len(history)))
    after = query().get('remainingCount')
    if type(after) is not int or after != left - 1:
        raise ValueError('次数未确认')
    return f'已使用一次翻牌机会，剩余 {after} 次，奖品以客户端为准'


def sync_received(session, a, day):
    vol = (day - timedelta(days=(day.weekday() - 3) % 7)).strftime('%Y%m%d')
    data = weekly_json(session, a, 'GET', API + '/free/library/list',
                       params={'count': 120, 'receiveStatus': 1, 'type': 'book', 'vol': vol})
    books = data.get('books', data.get('data', data.get('items')))
    if not isinstance(books, list) or str(data.get('vol', vol)) != vol:
        raise ValueError('限免期次未确认')
    received = set()
    for item in books:
        book = item.get('bookInfo') or item.get('book') or item
        bid = book.get('bookId') or book.get('id')
        if bid and str(item.get('received', book.get('received'))) == '1':
            received.add(str(bid))
    if not received:
        return '本期未发现已领取的限免书'

    def shelf():
        result = weekly_json(session, a, 'GET', API + '/shelf/sync',
                             params={'synckey': 0, 'onlyBookid': 1})
        items = result.get('books', result.get('bookIds'))
        if not isinstance(items, list):
            raise ValueError('书架不明')
        return {str((x.get('bookId') or x.get('id')) if isinstance(x, dict) else x) for x in items}

    missing = received - shelf()
    if not missing:
        return '已领取限免书均在架'
    weekly_json(session, a, 'POST', API + '/shelf/syncbook',
                json={'bookIds': sorted(missing), 'albumIds': []})
    if missing - shelf():
        raise ValueError('书架同步待确认')
    return f'已确认入架 {len(missing)} 本已领取的限免书'


def weekly(session, a, lines):
    day = datetime.now(timezone(timedelta(hours=8))).date()
    try:
        if day.weekday() == 1 and os.getenv('WEREAD_FLIP') == '1':
            lines.append(flip_once(session, a))
        if day.weekday() == 4 and os.getenv('WEREAD_SHELF') == '1':
            lines.append(sync_received(session, a, day))
        return True
    except (ValueError, TypeError, AttributeError):
        lines.append('周活动结果未确认，请检查登录状态和活动页，本轮不重试')
        return False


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
            return False, '阅读奖励查询异常'
        if st in (401, 499):
            return False, '鉴权失败 HTTP %d（wr_skey 已过期，需重新从浏览器获取）' % st
        if st != 200:
            return False, '探测失败 HTTP %d' % st

        try:
            data = resp.json()
        except Exception:
            return False, '返回非 JSON'

        if not isinstance(data, dict) or data.get('errcode') or data.get('errCode'):
            return False, '阅读奖励查询失败，请核对登录状态'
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

        pending = []
        seen = set()
        for item in awards:
            level = item.get('awardLevelId')
            if item.get('awardStatus') != 1 or str(level) in seen:
                continue
            if not level:
                lines.append('奖励档位缺失，跳过')
                ok = False
                continue
            seen.add(str(level))
            pending.append(item)
        lines.append('待领奖励: %d 个' % len(pending))

        if not pending:
            return weekly(session, a, lines) and ok, '\n'.join(lines)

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
            ex = {'unread': 1, 'awardChoiceType': gain_type,
                  'awardLevelId': level, 'isExchangeAward': 1, 'pf': PF}
            st2, resp2 = call(session, 'POST', API + '/weekly/exchange', a, json=ex)
            if st2 != 200:
                failed += 1
                lines.append('  %s[%s] 失败 HTTP %s' % (item['_type'], desc, st2))
                continue
            try:
                d2 = resp2.json()
            except Exception:
                d2 = None
            if not isinstance(d2, dict) or not d2:
                failed += 1
                lines.append('  奖励回执缺失，待确认')
                continue
            bad = any(str(d2.get(k, 0)) != '0' for k in ('errcode', 'errCode'))
            if not bad and d2.get('succ') not in (1, True, '1'):
                failed += 1
                lines.append('  奖励到账未确认，本轮不重试')
                continue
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

        return weekly(session, a, lines) and ok, '\n'.join(lines)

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
