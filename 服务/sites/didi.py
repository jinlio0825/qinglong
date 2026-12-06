# -*- coding: utf-8 -*-
"""
name: 滴滴出行 全活动（福利中心+神券+会员权益）
cron: 40 9 * * *

滴滴出行完整任务集，一个脚本跑全部活动：

【福利中心】ut.xiaojukeji.com
1. 每日签到
2. 气泡领奖（自动扫气泡逐个领取）
3. 接任务（receiveTask）
4. 领任务奖励（taskReward）
5. 领阶梯奖励（taskProgressReward）
6. 报名瓜分（joinDivide）
7. 领瓜分奖励（divideReward）
8. 领券（coupon/bind）

【天天神券】ut.xiaojukeji.com/ut/janitor
9. 神券签到
10. 神券领券
11. 天降券
12. 神券抽奖

【会员权益】member.xiaojukeji.com
13. 查询权益列表
14. 领等级礼券（周周/月月）
15. 领通用权益
16. 行程意外险
17. 周三折上折

依赖: pip install requests

环境变量:
    DD_TOKENS   必填, 多账号用 & 分隔
        格式: token
        获取方式: App 打开「我的 → 福利中心」
                 抓 https://ut.xiaojukeji.com/ut/welfare/... 请求
                 复制请求体里的 token 字段（约 218 字符，以 = 结尾）

    可选:
    DD_CITY_ID        城市 ID，默认 1
    DD_SKIP=会员,神券   跳过指定模块（逗号分隔）

示例:
    export DD_TOKENS="token1&token2"

说明:
    - 登录态失效错误码各域名不同（ut=6001 / common=101 / member=1001）
    - 瓜分/秒杀类动作失败属正常（名额有限），不计入失败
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

SITE_NAME = '滴滴'
HOST_UT = 'https://ut.xiaojukeji.com'
HOST_MEMBER = 'https://member.xiaojukeji.com'
TIMEOUT = 25
CITY_ID = os.getenv('DD_CITY_ID', '1')

# 福利中心
API = {
    'sign': '/ut/welfare/api/action/dailySign',
    'bubble': '/ut/welfare/api/home/getBubble',
    'click_bubble': '/ut/welfare/api/action/clickBubble',
    'task_list': '/ut/welfare/api/home/getTaskList/v3',
    'receive_task': '/ut/welfare/api/action/receiveTask/v2',
    'task_reward': '/ut/welfare/api/action/taskReward',
    'progress_reward': '/ut/welfare/api/action/taskProgressReward',
    'coupon_bind': '/ut/welfare/api/action/coupon/bind',
    'divide_data': '/ut/welfare/api/home/divideData',
    'join_divide': '/ut/welfare/api/action/joinDivide',
    'divide_reward': '/ut/welfare/api/action/divideReward',
    # 神券
    'janitor_sign': '/ut/janitor/api/action/sign/do',
    'janitor_bind': '/ut/janitor/api/action/coupon/bind',
    'janitor_skyfall': '/ut/janitor/api/action/coupon/skyfall',
    'janitor_lottery': '/ut/janitor/api/action/lottery/doLottery',
}
# 会员权益
MEMBER_API = {
    'privileges': '/pios/mlMember/h5/privilegeLists',
    'level_gift': '/dmember/h5/receiveLevelGift',
    'bind_privilege': '/dmember/h5/bindPrivilege',
    'member_day': '/dmember/h5/receiveMemberDayDiscount',
    'receive_privilege': '/pios/mlMember/h5/receivePrivilege',
}
TOKEN_DEAD = {6001, 101, 1001, 20001, -10003, 103}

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
    return s[:6] + '***' if len(s) > 10 else '***'


def parse_accounts(raw):
    out = []
    for line in raw.replace('&', '\n').split('\n'):
        line = line.strip()
        if not line:
            continue
        if '#' in line:
            line = line.split('#', 1)[1].strip()
        if line:
            out.append(line)
    return out


def req(session, url, token, body=None, method='POST'):
    payload = dict(body or {})
    payload.setdefault('token', token)
    try:
        if method == 'GET':
            r = session.get(url, params=payload, timeout=TIMEOUT,
                            headers={'User-Agent': UA})
        else:
            r = session.post(url, json=payload, timeout=TIMEOUT,
                             headers={'User-Agent': UA,
                                      'Content-Type': 'application/json'})
        if r.status_code >= 400:
            return {'errno': r.status_code, 'errmsg': 'HTTP %d' % r.status_code}
        return r.json()
    except Exception as e:
        return {'errno': -1, 'errmsg': str(e)}


def code_of(d):
    if not isinstance(d, dict):
        return None
    return d.get('errno', d.get('code'))


def is_ok(d):
    c = code_of(d)
    if c is None:
        return isinstance(d, dict) and d.get('success') is True
    try:
        return int(c) == 0
    except Exception:
        return False


def is_dead(d):
    c = code_of(d)
    try:
        return int(c) in TOKEN_DEAD
    except Exception:
        return False


def msg_of(d):
    if not isinstance(d, dict):
        return str(d)[:100]
    return d.get('errmsg') or d.get('msg') or d.get('message') or ''


def dig(d, *keys, default=None):
    cur = d
    for k in keys:
        if isinstance(cur, dict):
            cur = cur.get(k)
        else:
            return default
        if cur is None:
            return default
    return cur


def must(d, token):
    """致命错误判定：登录失效直接抛"""
    if is_dead(d):
        raise RuntimeError('TOKEN_DEAD')


# ---------------- 各模块 ----------------

def do_sign(session, token, lines):
    d = req(session, HOST_UT + API['sign'], token)
    must(d, token)
    m = msg_of(d)
    if is_ok(d):
        lines.append('· 签到: 成功')
    elif '已签' in m or '重复' in m:
        lines.append('· 签到: 今日已签')
    else:
        lines.append('· 签到: %s' % (m or '失败'))


def do_bubble(session, token, lines):
    d = req(session, HOST_UT + API['bubble'], token)
    must(d, token)
    if not is_ok(d):
        lines.append('· 气泡: %s' % (msg_of(d) or '查询失败'))
        return
    lst = dig(d, 'data', 'bubbleList') or dig(d, 'data', 'list') or dig(d, 'data') or []
    if isinstance(lst, dict):
        lst = lst.get('list') or []
    got = 0
    for b in (lst or [])[:20]:
        if not isinstance(b, dict):
            continue
        bid = b.get('bubble_id') or b.get('id')
        if not bid:
            continue
        time.sleep(random.uniform(1, 1.8))
        r = req(session, HOST_UT + API['click_bubble'], token,
                {'bubble_id': bid})
        if is_ok(r):
            got += 1
    lines.append('· 气泡: 领取 %d 个' % got)


def do_tasks(session, token, lines):
    d = req(session, HOST_UT + API['task_list'], token)
    must(d, token)
    if not is_ok(d):
        lines.append('· 任务: %s' % (msg_of(d) or '查询失败'))
        return
    tasks = dig(d, 'data', 'taskList') or dig(d, 'data', 'list') or dig(d, 'data') or []
    if isinstance(tasks, dict):
        tasks = tasks.get('list') or []
    recv = reward = skip = 0
    for t in (tasks or [])[:20]:
        if not isinstance(t, dict):
            continue
        tid = t.get('task_id') or t.get('id')
        st = t.get('status') or t.get('task_status')
        if not tid:
            continue
        if st in ('not_enroll', 1):
            time.sleep(random.uniform(1.2, 2))
            req(session, HOST_UT + API['receive_task'], token, {'task_id': tid})
            recv += 1
        elif st in ('complete', 3):
            time.sleep(random.uniform(1.2, 2))
            r = req(session, HOST_UT + API['task_reward'], token, {'task_id': tid})
            if is_ok(r):
                reward += 1
            else:
                skip += 1
    # 阶梯奖励
    time.sleep(random.uniform(1, 1.6))
    req(session, HOST_UT + API['progress_reward'], token)
    lines.append('· 任务: 接 %d / 领奖 %d / 跳过 %d' % (recv, reward, skip))


def do_divide(session, token, lines):
    d = req(session, HOST_UT + API['divide_data'], token)
    if not is_ok(d):
        lines.append('· 瓜分: %s' % (msg_of(d) or '无活动'))
        return
    sessions = dig(d, 'data', 'divideList') or dig(d, 'data', 'list') or []
    if isinstance(sessions, dict):
        sessions = sessions.get('list') or []
    joined = got = 0
    for s in (sessions or [])[:5]:
        if not isinstance(s, dict):
            continue
        dk = s.get('date_key') or s.get('dateKey') or s.get('id')
        if not dk:
            continue
        time.sleep(random.uniform(1.2, 2))
        r = req(session, HOST_UT + API['join_divide'], token, {'date_key': dk})
        if is_ok(r):
            joined += 1
        time.sleep(random.uniform(1.2, 2))
        r2 = req(session, HOST_UT + API['divide_reward'], token, {'date_key': dk})
        if is_ok(r2):
            got += 1
    lines.append('· 瓜分: 报名 %d / 领奖 %d' % (joined, got))


def do_coupon(session, token, lines):
    r = req(session, HOST_UT + API['coupon_bind'], token)
    if is_ok(r):
        lines.append('· 领券: 成功')
    else:
        lines.append('· 领券: %s' % (msg_of(r) or '无可领'))


def do_janitor(session, token, lines):
    # 签到
    d = req(session, HOST_UT + API['janitor_sign'], token)
    m = msg_of(d)
    if is_ok(d):
        lines.append('· 神券签到: 成功')
    elif '已签' in m:
        lines.append('· 神券签到: 今日已签')
    else:
        lines.append('· 神券签到: %s' % (m or '跳过'))

    time.sleep(random.uniform(1, 1.6))
    r = req(session, HOST_UT + API['janitor_bind'], token)
    lines.append('· 神券领券: %s' % ('成功' if is_ok(r) else (msg_of(r) or '无可领')))

    time.sleep(random.uniform(1, 1.6))
    r2 = req(session, HOST_UT + API['janitor_skyfall'], token)
    lines.append('· 天降券: %s' % ('成功' if is_ok(r2) else (msg_of(r2) or '无')))

    time.sleep(random.uniform(1, 1.6))
    r3 = req(session, HOST_UT + API['janitor_lottery'], token)
    if is_ok(r3):
        prize = dig(r3, 'data', 'prize_name') or dig(r3, 'data', 'name') or ''
        lines.append('· 神券抽奖: 成功 %s' % prize)
    else:
        lines.append('· 神券抽奖: %s' % (msg_of(r3) or '无次数'))


def do_member(session, token, lines):
    # 权益列表
    p = req(session, HOST_MEMBER + MEMBER_API['privileges'], token,
            {'city_id': CITY_ID}, method='GET')
    items = []
    if is_ok(p):
        items = dig(p, 'data', 'priv_info_list') or dig(p, 'data', 'privileges') or []
        if isinstance(items, dict):
            items = items.get('list') or []
        lv = dig(p, 'data', 'current_level') or ''
        lines.append('· 会员权益: %d 项%s' % (len(items or []), (' V%s' % lv) if lv != '' else ''))
    else:
        lines.append('· 会员权益: %s' % (msg_of(p) or '查询失败'))
        return

    # 等级礼券
    time.sleep(random.uniform(1, 1.6))
    r = req(session, HOST_MEMBER + MEMBER_API['level_gift'], token,
            {'city_id': CITY_ID})
    lines.append('· 等级礼券: %s' % ('成功' if is_ok(r) else (msg_of(r) or '无')))

    # 逐个领权益
    got = 0
    for it in (items or [])[:10]:
        if not isinstance(it, dict):
            continue
        pid = (it.get('priv_id') or it.get('privId') or it.get('id'))
        name = it.get('priv_name') or it.get('name') or ''
        if not pid:
            continue
        if it.get('status') in (2, '2', 'received', 'finished'):
            continue
        time.sleep(random.uniform(1.2, 2))
        rr = req(session, HOST_MEMBER + MEMBER_API['receive_privilege'], token,
                 {'priv_id': pid, 'city_id': CITY_ID})
        if is_ok(rr):
            got += 1
    lines.append('· 领权益: %d 项' % got)

    # 行程意外险
    time.sleep(random.uniform(1, 1.6))
    ri = req(session, HOST_MEMBER + MEMBER_API['bind_privilege'], token,
             {'city_id': CITY_ID})
    lines.append('· 行程意外险: %s' % ('成功' if is_ok(ri) else (msg_of(ri) or '无')))

    # 周三折上折
    time.sleep(random.uniform(1, 1.6))
    rm = req(session, HOST_MEMBER + MEMBER_API['member_day'], token,
             {'city_id': CITY_ID})
    lines.append('· 周三折上折: %s' % ('成功' if is_ok(rm) else (msg_of(rm) or '非周三/无')))


def get_skip():
    """运行时读取 DD_SKIP，避免模块加载时固化"""
    return {x.strip() for x in (os.getenv('DD_SKIP') or '').split(',') if x.strip()}


def run_account(token, index):
    session = requests.Session()
    session.trust_env = False
    lines = []
    try:
        # 签到作探针，判断 token 是否有效
        d = req(session, HOST_UT + API['sign'], token)
        if is_dead(d):
            return False, '登录态失效（token 需重新抓包）'

        SKIP = get_skip()
        steps = [('气泡', lambda: do_bubble(session, token, lines))]
        steps.append(('任务', lambda: do_tasks(session, token, lines)))
        steps.append(('瓜分', lambda: do_divide(session, token, lines)))
        steps.append(('领券', lambda: do_coupon(session, token, lines)))
        if '神券' not in SKIP:
            steps.append(('神券', lambda: do_janitor(session, token, lines)))
        if '会员' not in SKIP:
            steps.append(('会员', lambda: do_member(session, token, lines)))

        # 首步签到结果已在上面拿到，这里只记录，不重复请求
        do_sign_record(d, lines)
        for name, fn in steps:
            try:
                fn()
            except RuntimeError as e:
                if 'TOKEN_DEAD' in str(e):
                    return False, '登录态失效（token 需重新抓包）\n' + '\n'.join(lines)
                raise
            except Exception as e:
                lines.append('· %s: 异常 %s' % (name, type(e).__name__))

        return True, '\n'.join(lines)

    except Exception as e:
        return False, '异常 %s: %s' % (type(e).__name__, e)
    finally:
        session.close()


def do_sign_record(d, lines):
    """记录首步签到结果（复用已发起的请求结果）

    注意：该站「今日已签到」时可能仍返回 errno=0，
    所以要先判文案，再判成功。
    """
    m = msg_of(d)
    if '已签' in m or '重复' in m:
        lines.append('· 签到: 今日已签')
    elif is_ok(d):
        lines.append('· 签到: 成功')
    else:
        lines.append('· 签到: %s' % (m or '失败'))


def main():
    raw = (os.getenv('DD_TOKENS') or '').strip()
    if not raw:
        print('未配置 DD_TOKENS，退出')
        return 0
    accounts = parse_accounts(raw)
    if not accounts:
        print('没有有效账号配置')
        return 1

    sk = get_skip()
    print('%s：共 %d 个账号（跳过模块：%s）\n'
          % (SITE_NAME, len(accounts), '、'.join(sk) if sk else '无'))

    results, ok_cnt = [], 0
    for i, tk in enumerate(accounts, 1):
        good, msg = run_account(tk, i)
        ok_cnt += 1 if good else 0
        block = '账号%d [%s]\n%s' % (i, mask(tk), msg)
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
