# -*- coding: utf-8 -*-
"""
name: WPS 天天领福利
cron: 15 9 * * *

WPS「天天领福利」活动：打卡领会员、签到、抽奖。

流程（三段式）:
1. 跨渠道发现活动入口 (POST tiance.wps.cn /market/activity)
2. 拉取活动页面信息 (GET personal-act.wps.cn /activity/page_info)
3. 执行组件动作 (POST /activity/component_action)
   └─ fragment_collect.sign_in  打卡签到
   └─ lottery.draw              抽奖

依赖: pip install requests

环境变量:
    WPS_ACCOUNTS   必填, 多账号用换行分隔
        格式: Cookie 完整字符串
        必须包含 csrf 或 act_csrf_token 字段，否则无法执行签到

    获取方式:
        浏览器登录 WPS 会员中心 -> 打开「天天领福利」页面
        -> F12 Network -> 任意 personal-act.wps.cn 请求
        -> 复制请求头 Cookie 完整值

示例:
    export WPS_ACCOUNTS="wps_sid=xxx; csrf=yyy; ..."

注意:
    该站活动结构会变化，若发现入口失败，可能是渠道码或页面结构更新。
"""

import os
import sys
import time
import random
import traceback
from urllib.parse import urlparse, parse_qs

try:
    import requests
except ImportError:
    print('缺少依赖: pip install requests')
    sys.exit(1)

SITE_NAME = 'WPS天天领福利'
ENV_KEY = 'WPS_ACCOUNTS'
MARKET_URL = 'https://tiance.wps.cn/dce/exec/api/market/activity'
PAGE_INFO_URL = 'https://personal-act.wps.cn/activity-rubik/activity/page_info'
ACTION_URL = 'https://personal-act.wps.cn/activity-rubik/activity/component_action'
TIMEOUT = 30

CHANNELS = [
    {'channel_code': 'AUTOPCHYZXYYHD3737', 'platform': 8, 'version': '0.0.0.0'},
    {'channel_code': 'HYGW5004,GWHD5002', 'version': '', 'platform': 8,
     'device': 1, 'hdid': '', 'filter_info': {}},
]
TARGET_POS = ('pc_nvc_activity_fuli',)
TARGET_TITLES = {'福利中心', '天天领福利'}

UA = ('Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 '
      '(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36')


def notify(title, content):
    try:
        from notify import send
        send(title, content)
    except Exception:
        print('[通知] 未加载 notify 模块，跳过')


def mask(s):
    s = str(s or '')
    return s[:8] + '***' if len(s) > 12 else '***'


def parse_accounts(raw):
    """每行一个完整 Cookie 串"""
    return [x.strip() for x in raw.split('\n') if x.strip()]


def parse_cookies(s):
    out = {}
    for item in s.split(';'):
        item = item.strip()
        if '=' in item:
            k, v = item.split('=', 1)
            out[k.strip()] = v.strip()
    return out


def base_headers(cookies):
    return {
        'User-Agent': UA,
        'Accept': 'application/json, text/plain, */*',
        'Content-Type': 'application/json',
        'origin': 'https://personal-act.wps.cn',
        'referer': 'https://personal-act.wps.cn/',
        'x-act-csrf-token': cookies.get('act_csrf_token') or cookies.get('csrf') or '',
    }


def req(session, method, url, cookies, **kw):
    kw.setdefault('timeout', TIMEOUT)
    kw.setdefault('headers', base_headers(cookies))
    kw.setdefault('cookies', cookies)
    try:
        r = session.request(method, url, **kw)
        if r.status_code >= 400:
            return None, 'HTTP %d' % r.status_code
        return r.json(), None
    except Exception as e:
        return None, '%s: %s' % (type(e).__name__, e)


def find_portals(node, out):
    """递归收集活动链接"""
    if isinstance(node, dict):
        for k, v in node.items():
            if k in ('link', 'url', 'jump_url') and isinstance(v, str) and 'http' in v:
                out.append(v)
            elif k in ('title', 'name') and isinstance(v, str):
                out.append({'__title__': v})
            else:
                find_portals(v, out)
    elif isinstance(node, list):
        for it in node:
            find_portals(it, out)


def discover_portal(session, cookies):
    """跨渠道发现「天天领福利」入口"""
    links, titles = [], []
    for ch in CHANNELS:
        d, err = req(session, 'POST', MARKET_URL, cookies, json=ch)
        if err or not isinstance(d, dict):
            continue
        if d.get('result') != 'ok':
            continue
        raw = []
        find_portals(d, raw)
        for it in raw:
            if isinstance(it, dict):
                titles.append(it.get('__title__', ''))
            elif 'http' in it:
                links.append(it)

    # 优先 position 命中
    for link in links:
        try:
            q = parse_qs(urlparse(link).query)
            pos = (q.get('position') or [''])[0]
            if pos in TARGET_POS:
                return link, None
        except Exception:
            continue
    # 次选 position 含 fuli
    for link in links:
        if 'fuli' in link:
            return link, None
    # 最后按标题命中
    if any(t in TARGET_TITLES for t in titles):
        return links[0] if links else '', None
    return '', '未发现活动入口（渠道码或页面结构可能已变）'


def extract_activity(link):
    """从活动链接提取 activity_number / page_number"""
    try:
        q = parse_qs(urlparse(link).query)
        path = urlparse(link).path
        seg = [s for s in path.split('/') if s]
        act = (q.get('activity_number') or q.get('activityNumber') or [''])[0]
        page = (q.get('page_number') or q.get('pageNumber') or [''])[0]
        if not act and seg:
            act = seg[-1] if seg[-1].isdigit() else ''
        return act, page
    except Exception:
        return '', ''


def get_page_info(session, cookies, link, act, page):
    params = {}
    if act:
        params['activity_number'] = act
    if page:
        params['page_number'] = page
    d, err = req(session, 'GET', PAGE_INFO_URL, cookies, params=params)
    if err or not isinstance(d, dict):
        return None, err or '返回异常'
    if d.get('result') != 'ok':
        return None, d.get('message') or d.get('msg') or '页面信息获取失败'
    return d.get('data') or {}, None


def collect_components(node, out):
    """收集组件信息（含 component_number / node_id）"""
    if isinstance(node, dict):
        cn = node.get('component_number')
        nid = node.get('component_node_id') or node.get('node_id')
        if cn and nid:
            out.append({'number': cn, 'node_id': nid,
                        'type': node.get('component_type'),
                        'title': node.get('title') or node.get('name') or ''})
        for v in node.values():
            collect_components(v, out)
    elif isinstance(node, list):
        for it in node:
            collect_components(it, out)


def do_sign(session, cookies, link, act, page, comp):
    """执行签到动作"""
    csrf = cookies.get('act_csrf_token') or cookies.get('csrf')
    if not csrf:
        return False, 'Cookie 缺 csrf，无法签到'

    payload = {
        'component_uniq_number': {
            'activity_number': act,
            'page_number': page,
            'component_number': comp['number'],
            'component_node_id': comp['node_id'],
            'filter_params': {},
        },
        'component_type': 42,
        'component_action': 'fragment_collect.sign_in',
        'fragment_collect': {
            'sign_date': time.strftime('%Y-%m-%d'),
            'series_id': '',
            'is_new_sign_series': False,
        },
    }
    h = base_headers(cookies)
    h['referer'] = link
    d, err = req(session, 'POST', ACTION_URL, cookies, json=payload, headers=h)
    if err:
        return False, err
    if not isinstance(d, dict):
        return False, '返回异常'
    if d.get('result') != 'ok':
        msg = d.get('message') or d.get('msg') or ''
        if '已签' in str(msg) or '重复' in str(msg):
            return True, '今日已签到'
        return False, msg or '动作失败'

    fc = (d.get('data') or {}).get('fragment_collect') or {}
    if fc.get('success'):
        return True, fc.get('reason') or '签到成功'
    if fc:
        return False, fc.get('reason') or '签到未成功'
    return True, '已提交'


def run_account(cookie_str, index):
    session = requests.Session()
    session.trust_env = False
    cookies = parse_cookies(cookie_str)
    lines, ok = [], True
    try:
        if not cookies:
            return False, 'Cookie 解析失败'

        # 1. 发现入口
        time.sleep(random.uniform(0.5, 1.2))
        link, err = discover_portal(session, cookies)
        if err:
            return False, err
        lines.append('入口: %s' % link[:60])

        act, page = extract_activity(link)

        # 2. 页面信息
        time.sleep(random.uniform(0.6, 1.2))
        info, err2 = get_page_info(session, cookies, link, act, page)
        if err2:
            lines.append('页面信息: %s' % err2)
        else:
            if not act:
                act = str(info.get('activity_number') or '')
            if not page:
                page = str(info.get('page_number') or '')
            comps = []
            collect_components(info, comps)
            lines.append('组件数: %d' % len(comps))

            # 3. 找签到组件并执行
            sign_comp = None
            for c in comps:
                if str(c.get('type')) == '42' or '签' in str(c.get('title')):
                    sign_comp = c
                    break
            if sign_comp:
                time.sleep(random.uniform(0.8, 1.5))
                good, msg = do_sign(session, cookies, link, act, page, sign_comp)
                lines.append('签到: %s' % msg)
                ok = good or '已签' in str(msg)
            else:
                lines.append('签到: 未找到签到组件（活动结构可能已变）')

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
    for i, ck in enumerate(accounts, 1):
        good, msg = run_account(ck, i)
        ok_cnt += 1 if good else 0
        block = '账号%d [%s]\n%s' % (i, mask(ck), msg)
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
