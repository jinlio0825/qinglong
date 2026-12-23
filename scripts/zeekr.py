# -*- coding: utf-8 -*-
"""
name: 极氪 Z-Green 签到+能量
cron: 5 8,21 * * *

极氪（Zeekr）Z-Green 绿色能量：签到、步数上报、领取能量球、领积分。

功能:
1. 每日签到 (POST /zeekrlife-mp-val/toc/v1/zgreen/center)
2. 步数上报 (POST /zeekrlife-mp-val/v1/walkData/initDayWalkData)
3. 查询待领取奖励 (POST /zeekrlife-mp-val/v1/carEnergy/getUncollectedBallsPageNew)
4. 领取能量球 (POST /zeekrlife-mp-val/v1/carEnergy/collectedAllEnergy)
5. 领取极氪积分 (POST /zeekrlife-mp-val/v1/carEnergy/collectIntegralZeekrBalls)

依赖: pip install requests

环境变量:
    ZEEKR_ACCOUNTS   必填, 多账号用换行或 & 分隔
        格式: token[#deviceId]
        token 必填，# 后为设备 ID（可选）

    可选:
    ZEEKR_SAVE_ENERGY   1=按减碳2000g任务留球，默认关闭
    ZEEKR_MONTHLY       0=关闭月度极值、极分查询
    ZEEKR_APP_VERSION   默认 3.3.9
    ZEEKR_STEPS         每日上报步数，默认 12000

    获取方式:
        抓包极氪 App / Z-Green 小程序任一 api-gw-toc.zeekrlife.com 请求
        取请求头 Authorization 的值
        设备 ID 在请求头 device_id

签名说明:
    H5 签名 = SHA1( sort([SECRET, nonce, timestamp]).join('') )
    SECRET 为 App 内置常量，已内置本脚本。

示例:
    export ZEEKR_ACCOUNTS="eyJhbGciOi...#device-id-xxx"

注意:
    分时段场地（凌晨/早间/晚间）本质是同一套接口在不同时间跑，
    本脚本合并为一套，建议每天跑 2 次（早 8 点、晚 21 点）。
"""

import os
import sys
import time
import json
import base64
import hashlib
import random
import string
import traceback
from datetime import datetime, timedelta, timezone

try:
    import requests
except ImportError:
    print('缺少依赖: pip install requests')
    sys.exit(1)

SITE_NAME = '极氪'
ENV_KEY = 'ZEEKR_ACCOUNTS'
BASE = 'https://api-gw-toc.zeekrlife.com'
TIMEOUT = 25

# App 内置签名密钥（来自仓库 dist/zeekr.js）
SECRET = ('MIGfMA0GCSqGSIb3DQEBAQUAA4GNADCBiQKBgQCz09z6e9WOcNq+nUMX8Vq1Xe2EmJxu'
          'R3XbturefioF)E(Fl')
APP_VERSION = os.getenv('ZEEKR_APP_VERSION', '3.3.9')
STEPS = int(os.getenv('ZEEKR_STEPS', '12000') or 12000)
SUCCESS = '000000'

API = {
    'tasks': '/zeekrlife-mp-mkt/open/v1/taskProgress/taskMsg',
    'extreme': '/zeekrlife-mp-integral/v1/zeekr/toc/account/zgreen/zeekr/details',
    'points': '/zeekrlife-mp-integral/v2/integral/toc/zgreen/detail',
    'signIn': '/zeekrlife-mp-val/toc/v1/zgreen/center',
    'walkData': '/zeekrlife-mp-val/v1/walkData/initDayWalkData',
    'uncollected': '/zeekrlife-mp-val/v1/carEnergy/getUncollectedBallsPageNew',
    'claimWalk': '/zeekrlife-mp-val/v1/carEnergy/collectedAllEnergy',
    'claimIntegral': '/zeekrlife-mp-val/v1/carEnergy/collectIntegralZeekrBalls',
}
UA = ('Mozilla/5.0 (iPhone; CPU iPhone OS 18_7 like Mac OS X) '
      'AppleWebKit/605.1.15 (KHTML, like Gecko) zeekr_iOS_v' + APP_VERSION)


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
        if not line:
            continue
        p = line.split('#')
        if not p[0].strip():
            continue
        out.append({'token': p[0].strip(),
                    'deviceId': (p[1].strip() if len(p) > 1 else '')})
    return out


def sha1_hex(s):
    return hashlib.sha1(s.encode('utf-8')).hexdigest()


def rand_str(n):
    return ''.join(random.choices(string.ascii_letters + string.digits, k=n))


def build_headers(a):
    """H5 签名头：SHA1(sort([SECRET, nonce, timestamp]).join(''))"""
    ts = str(int(time.time() * 1000))
    nonce = rand_str(15)
    sign = sha1_hex(''.join(sorted([SECRET, nonce, ts])))
    return {
        'Content-Type': 'application/json',
        'Accept': 'application/json, text/plain, */*',
        'Accept-Language': 'zh-CN,zh-Hans;q=0.9',
        'Authorization': a['token'],
        'x_ca_key': 'H5-SIGN-SECRET-KEY',
        'x_ca_nonce': nonce,
        'x_ca_timestamp': ts,
        'x_ca_sign': sign,
        'WorkspaceId': 'prod',
        'Version': '2',
        'app_type': 'h5',
        'app_code': 'toc_h5_green_zeekrapp',
        'platform': '',
        'platform_h5': 'IOS',
        'risk_platform': 'h5',
        'riskTimeStamp': ts,
        'riskVersion': '1',
        'device_id': a.get('deviceId', ''),
        'x_gray_code': 'gray45',
        'AppId': 'ONEX97FB91F061405',
        'X-CORS-ONEX97FB91F061405-prod': '1',
        'Origin': 'https://activity-h5.zeekrlife.com',
        'Referer': 'https://activity-h5.zeekrlife.com/',
        'User-Agent': UA,
    }


def encode_step_secret(steps, layers=6):
    """步数字段编码：steps + '_salt' 后做 6 层 base64"""
    out = str(steps) + '_salt'
    for _ in range(layers):
        out = base64.b64encode(out.encode()).decode()
    return out


def call(session, method, path, a, body=None, timeout=TIMEOUT):
    url = BASE + path
    try:
        r = session.request(method, url,
                            headers=build_headers(a),
                            json=body if method != 'GET' else None,
                            params=None,
                            timeout=timeout, allow_redirects=False)
        if r.status_code != 200:
            return {'code': str(r.status_code), 'msg': 'HTTP %d' % r.status_code}
        data = r.json()
        return data if isinstance(data, dict) else {'code': '-1', 'msg': '响应异常'}
    except requests.RequestException:
        return {'code': '-1', 'msg': '请求结果未知'}
    except ValueError:
        return {'code': '-1', 'msg': '响应异常'}


def is_auth_dead(d):
    if not isinstance(d, dict):
        return False
    code = str(d.get('code'))
    if code in ('000009', '401', '403'):
        return True
    msg = str(d.get('msg') or d.get('message') or '')
    return bool(__import__('re').search(
        r'认证失败|未授权|授权失败|登录(?:已)?(?:失效|过期)|未登录|请重新登录',
        msg))


def natural(value):
    text = str(value)
    if not text.isascii() or not text.isdecimal() or len(text) > 18:
        raise ValueError('无效数值')
    return int(text)


def monthly(session, account, kind):
    """仅累计当月入账；分页漂移或不完整时不输出部分总额。"""
    month = datetime.now(timezone(timedelta(hours=8))).strftime('%Y-%m')
    extreme = kind == 'extreme'
    deadline = time.monotonic() + 15

    def page(n):
        budget = deadline - time.monotonic()
        if budget <= 0:
            raise ValueError('查询超时')
        body = {'pageSize': 20, 'pageNum' if extreme else 'pageNo': n}
        resp = call(session, 'POST', API[kind], account, body, timeout=min(5, budget))
        if resp.get('code') != SUCCESS:
            raise ValueError('查询失败')
        data = resp['data']['page'] if extreme else resp['data']
        rows = data['list']
        total, pages = natural(data['total']), natural(data['pages'])
        if not isinstance(rows, list) or pages > 100 or (total and pages != (total+19)//20):
            raise ValueError('分页异常')
        return total, pages, rows

    first = page(1)
    total, pages, initial = first
    rows = list(initial)
    for n in range(2, pages + 1):
        size, count, items = page(n)
        if (size, count) != (total, pages):
            raise ValueError('明细变动')
        rows.extend(items)
    if len(rows) != total or (pages > 1 and page(1) != first):
        raise ValueError('流水不完整')
    income = 0
    for row in rows:
        date = datetime.fromisoformat(row['businessTime'].replace('Z', '+00:00'))
        if date.tzinfo:
            date = date.astimezone(timezone(timedelta(hours=8)))
        if date.strftime('%Y-%m') != month:
            continue
        flow = row['flowType'] if extreme else row['flowType']['code']
        if str(flow) == '1':
            income += natural(row['zeekrValue' if extreme else 'integralValue'])
    return income


def select_energy(items, tasks):
    matches = [t for t in tasks if t.get('name') == '减碳2000g']
    if len(matches) != 1:
        raise ValueError('减碳状态未知')
    state = matches[0]['taskTakeDTO']
    limit = natural(state['maxCompleteLimit'])
    if not limit:
        raise ValueError('任务上限未知')
    if natural(state['currentComplete']) >= limit:
        return []
    # 只选能达到 2000g 且超出最少的一组，避免重复选同一颗球。
    paths = {0: []}
    best = None
    for item in items:
        value = natural(item['val'])
        for subtotal, chosen in list(paths.items()):
            amount = subtotal + value
            if amount < 2000:
                paths.setdefault(amount, chosen + [item])
            elif best is None or amount < best[0]:
                best = amount, chosen + [item]
    return best[1] if best else []


def reward_list(session, account):
    try:
        part = account['token'].split('.')[1]
        sub = json.loads(base64.urlsafe_b64decode(part + '==='))['sub']
        if isinstance(sub, str):
            sub = json.loads(sub)
        uid = sub.get('accountId') or sub['accountInfoDTO']['accountId']
        if not str(uid).isdigit():
            raise ValueError('无效账号')
    except (ValueError, KeyError, IndexError, TypeError, AttributeError):
        # 保留旧版非 JWT 会话的查询入口。
        resp = call(session, 'GET', API['uncollected'], account)
    else:
        resp = call(session, 'POST', API['uncollected'], account, {'accountId': str(uid)})
    if resp.get('code') != SUCCESS:
        return None
    data = resp.get('data')
    legacy = not isinstance(data, dict) or 'uncollectedVal' not in data
    if isinstance(data, dict):
        data = next((data[k] for k in ('uncollectedVal','records','list','balls') if k in data), None)
    if not isinstance(data, list):
        return None
    rewards = {}
    for row in data:
        if not isinstance(row, dict):
            return None
        if row.get('sceneCode') == 'SIGN_CONTINUOUS_7_LOTTERY':
            continue
        kind = row.get('valDefineCode', 'CARBON_VALUE' if legacy else None)
        if not kind:
            return None
        if kind not in ('CARBON_VALUE', 'ZEEKR_VALUE'):
            continue
        if not row.get('id') or not isinstance(row['id'], (str, int)):
            return None
        rewards.setdefault((kind, str(row['id'])), row)
    return rewards, legacy


def collect_rewards(session, account, lines):
    result = reward_list(session, account)
    if result is None:
        lines.append('待领奖励查询失败，未提交领取')
        return False
    rewards, legacy = result
    if not rewards:
        lines.append('暂无待领奖励')
    ok = True
    for kind, action, name in [('CARBON_VALUE','claimWalk','能量球'), ('ZEEKR_VALUE','claimIntegral','极值')]:
        items = [v for (k, _), v in rewards.items() if k == kind]
        if not items:
            continue
        if kind == 'CARBON_VALUE' and os.getenv('ZEEKR_SAVE_ENERGY') == '1':
            tasks = call(session, 'POST', API['tasks'], account, {
                'activityRecord': 'medal_compose_task_manage', 'optional': {'fetchTaskTakeAndReachTimesInfo': True}})
            try:
                if tasks.get('code') != SUCCESS:
                    raise ValueError('无任务')
                items = select_energy(items, tasks['data']['taskReachMsgList'])
            except (KeyError, TypeError, ValueError, AttributeError):
                lines.append('减碳任务或能量数值不明，未领取能量球')
                ok = False
                continue
            if not items:
                lines.append('减碳已完成或不足 2000g，本轮保留能量球')
                continue
        if len(items) > 20:
            if kind == 'CARBON_VALUE' and os.getenv('ZEEKR_SAVE_ENERGY') == '1':
                lines.append('达到减碳门槛需要超过 20 个球，本轮保留，避免只领取部分')
                continue
            lines.append(f'{name}本轮最多领取 20 个，剩余 {len(items)-20} 个待下次查询')
            items = items[:20]
        confirmed = 0
        for item in items:
            time.sleep(random.uniform(0.8, 1.5))
            reply = call(session, 'POST', API[action], account, {'energyIds': [item['id']]})
            if reply.get('code') == SUCCESS:
                confirmed += 1
            else:
                ok = False
                if is_auth_dead(reply):
                    lines.append('领取时登录失效，已停止')
                    return False
                fresh = reward_list(session, account)
                state = ('复查失败' if fresh is None else '仍待领取' if (kind,str(item['id'])) in fresh[0] else '已不在待领列表')
                lines.append(f'{name}回执异常，{state}，不重复提交')
                break
        lines.append(f'{name}: 领取 {confirmed}/{len(items)}（按回执）')
    # 旧接口只返回步行球，积分使用原有的独立领取入口。
    if legacy and ok and not any(kind == 'ZEEKR_VALUE' for kind, _ in rewards):
        receipt = call(session, 'POST', API['claimIntegral'], account, {'energyIds': []})
        if receipt.get('code') != SUCCESS:
            lines.append('积分: 领取未确认，不重试')
            return False
        lines.append('积分: 已请求领取，到账以明细为准')
    return ok


def run_account(a, index):
    session = requests.Session()
    session.trust_env = False
    lines, ok = [], True
    try:
        # 1. 签到
        time.sleep(random.uniform(0.5, 1.2))
        r = call(session, 'POST', API['signIn'], a, {})
        if is_auth_dead(r):
            return False, '认证失败: %s（token 可能过期）' % (
                r.get('msg') or r.get('code'))
        if str(r.get('code')) == SUCCESS:
            info = (r.get('data') or {}).get('signInZgreenInfo') or []
            today = next((x for x in info
                          if isinstance(x, dict)
                          and x.get('taskName') == '每日签到'), None)
            already = bool(today and today.get('taskStatus'))
            streak = next((x.get('taskName') for x in info
                           if isinstance(x, dict)
                           and str(x.get('taskName', '')).startswith('连续签到')), '')
            lines.append('签到: %s' % ('今日已签到' if already else '成功'))
            if streak:
                lines.append('  %s' % streak)
        else:
            lines.append('签到: 失败 %s' % (r.get('msg') or r.get('code')))
            ok = False

        # 2. 步数上报
        time.sleep(random.uniform(0.8, 1.5))
        wb = {'stepCounts': STEPS,
              'stepCountsSecret': encode_step_secret(STEPS),
              'sourceType': 20}
        w = call(session, 'POST', API['walkData'], a, wb)
        if str(w.get('code')) == SUCCESS:
            lines.append('步数: 已上报 %d 步' % STEPS)
        else:
            lines.append('步数: %s' % (w.get('msg') or '未上报'))

        if not collect_rewards(session, a, lines):
            ok = False
        if os.getenv('ZEEKR_MONTHLY', '1') != '0':
            for kind, label in [('extreme', '极值'), ('points', '极分')]:
                try:
                    total = monthly(session, a, kind)
                    lines.append(f'本月{label}入账: {total}')
                except (ValueError, KeyError, TypeError, AttributeError):
                    lines.append(f'本月{label}明细未确认')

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
        block = '账号%d [%s]\n%s' % (i, mask(a['token']), msg)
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
