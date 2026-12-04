# -*- coding: utf-8 -*-
"""
name: 统一茄皇的家 第五期 种番茄
cron: 55 9 * * *

统一茄皇「种番茄」活动：登录、领任务奖励、偷好友能量。

功能:
1. 登录换取 token (POST /api/web/open/tomato/login)
2. 查询当前状态 (GET /api/web/member/tomato/home)
3. 拉取任务列表 (GET /api/web/member/tomato/tasks)
4. 完成任务领奖励 (POST /api/web/member/tomato/tasks/complete)
5. 偷好友能量 (GET /friends → /friends/{id}/home → POST /friends/steal)
6. 使用能量 (POST /api/web/member/tomato/energy/use)

依赖: pip install requests

环境变量:
    QH_ACCOUNTS   必填, 多账号用换行或 & 分隔
        格式: wid#openId
        两个字段用 # 分隔

        wid      活动用户标识
        openId   微信 openid

    获取方式:
        抓包「统一茄皇」小程序 种番茄 页面
        筛选 farmgames.ioutu.cn 域名请求
        从登录请求体取 wid 与 openId

示例:
    export QH_ACCOUNTS="12345#oABCdef"

注意:
    活动为分期限活动（当前为第五期），期号变化后接口路径可能需要调整。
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

SITE_NAME = '统一茄皇的家'
ENV_KEY = 'QH_ACCOUNTS'
BASE = 'https://farmgames.ioutu.cn'
LOGIN_URL = BASE + '/api/web/open/tomato/login'
HOME_URL = BASE + '/api/web/member/tomato/home'
TASKS_URL = BASE + '/api/web/member/tomato/tasks'
COMPLETE_URL = BASE + '/api/web/member/tomato/tasks/complete'
FRIENDS_URL = BASE + '/api/web/member/tomato/friends'
STEAL_URL = BASE + '/api/web/member/tomato/friends/steal'
ENERGY_URL = BASE + '/api/web/member/tomato/energy/use'
TIMEOUT = 25

UA = ('Mozilla/5.0 (Linux; Android 13; SM-G9910) AppleWebKit/537.36 '
      '(KHTML, like Gecko) Chrome/119.0.0.0 Mobile Safari/537.36 '
      'MicroMessenger/8.0.49 NetType/WIFI Language/zh_CN miniProgram')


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
        if len(p) < 2 or not p[0] or not p[1]:
            print('[跳过] 格式错误（需 wid#openId）: %s' % mask(line))
            continue
        out.append({'wid': p[0].strip(), 'openId': p[1].strip()})
    return out


def base_headers(token=None):
    h = {
        'User-Agent': UA,
        'Content-Type': 'application/json',
        'Accept': 'application/json, text/plain, */*',
        'Origin': 'https://farmgames.ioutu.cn',
        'Referer': 'https://farmgames.ioutu.cn/',
    }
    if token:
        h['Authorization'] = token
    return h


def call(session, method, url, token=None, **kw):
    kw.setdefault('timeout', TIMEOUT)
    kw.setdefault('headers', base_headers(token))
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
        if str(v) in ('0', '200'):
            return True
    if d.get('success') is True:
        return True
    return False


def msg_of(d):
    if not isinstance(d, dict):
        return str(d)[:100]
    return d.get('msg') or d.get('message') or d.get('desc') or ''


def run_account(a, index):
    session = requests.Session()
    session.trust_env = False
    lines, ok = [], True
    try:
        # 1. 登录
        time.sleep(random.uniform(0.5, 1.2))
        body = {'shareTomatoUserId': None, 'openId': a['openId'],
                'wid': a['wid'], 'queryCardStatus': True}
        lg = call(session, 'POST', LOGIN_URL, None, json=body)
        d = lg.get('data') or {} if isinstance(lg, dict) else {}
        token = d.get('token') if isinstance(d, dict) else None
        if not token:
            return False, '登录失败: %s（wid/openId 可能错误）' % (
                msg_of(lg) or '未返回 token')
        lines.append('登录: 成功')

        # 2. 当前状态
        time.sleep(random.uniform(0.8, 1.5))
        hm = call(session, 'GET', HOME_URL, token)
        if is_ok(hm):
            hd = hm.get('data') or {}
            energy = hd.get('energy') or hd.get('energyValue') or ''
            tomato = hd.get('tomatoNum') or hd.get('tomatoCount') or ''
            parts = []
            if tomato != '':
                parts.append('番茄 %s' % tomato)
            if energy != '':
                parts.append('能量 %s' % energy)
            if parts:
                lines.append('状态: ' + ' / '.join(parts))

        # 3. 任务列表
        time.sleep(random.uniform(0.8, 1.5))
        tl = call(session, 'GET', TASKS_URL, token)
        done, skip = 0, 0
        if is_ok(tl):
            tasks = tl.get('data') or []
            if isinstance(tasks, dict):
                tasks = tasks.get('list') or tasks.get('tasks') or []
            for t in (tasks or [])[:15]:
                if not isinstance(t, dict):
                    continue
                tid = t.get('taskId') or t.get('id')
                status = t.get('status')
                if not tid:
                    continue
                if status in (2, '2', 'done', 'finished'):
                    skip += 1
                    continue
                time.sleep(random.uniform(1.2, 2))
                rr = call(session, 'POST', COMPLETE_URL, token,
                          json={'taskId': tid})
                if is_ok(rr):
                    done += 1
                else:
                    skip += 1
        lines.append('任务: 完成 %d / 跳过 %d' % (done, skip))

        # 4. 偷能量
        time.sleep(random.uniform(1, 1.6))
        fr = call(session, 'GET', FRIENDS_URL + '?pageNum=1&pageSize=20', token)
        stolen = 0
        if is_ok(fr):
            friends = fr.get('data') or []
            if isinstance(friends, dict):
                friends = friends.get('list') or friends.get('records') or []
            for f in (friends or [])[:10]:
                if not isinstance(f, dict):
                    continue
                fid = f.get('userId') or f.get('friendUserId') or f.get('id')
                if not fid:
                    continue
                time.sleep(random.uniform(1, 1.6))
                call(session, 'GET', '%s/%s/home' % (FRIENDS_URL, fid), token)
                time.sleep(random.uniform(0.8, 1.4))
                sr = call(session, 'POST', STEAL_URL, token, json={'userId': fid})
                if is_ok(sr):
                    stolen += 1
        lines.append('偷能量: %d 次' % stolen)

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
        block = '账号%d [%s]\n%s' % (i, mask(a['wid']), msg)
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
