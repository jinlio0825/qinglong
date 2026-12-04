# -*- coding: utf-8 -*-
"""金典 + 雀巢 + 美的会员 合并测试"""
import os
import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _testlib import load, chk, summary


def mock_mod(mod, resp):
    """返回 (orig_session, restore_fn)"""
    orig = mod.requests.Session

    class R:
        status_code = 200
        def __init__(s, d): s._d = d
        def json(s): return s._d

    class S:
        trust_env = True
        def request(s, method, url, **kw):
            for sub, d in resp:
                if sub in url:
                    return R(d)
            return R({'errcode': 200, 'status': False, 'code': -1, 'msg': 'no mock'})
        def close(s): pass
    mod.requests.Session = S
    return orig


def restore(mod, orig):
    mod.requests.Session = orig


# ============ 金典 ============
J = load('服务/sites/jindian.py', 'jindian')
print('== 金典：解析 ==')
chk('单账号', len(J.parse_accounts('tok1')) == 1)
chk('多账号换行', len(J.parse_accounts('t1\nt2')) == 2)
chk('多账号#分隔', len(J.parse_accounts('t1#t2')) == 2)
chk('多账号&分隔', len(J.parse_accounts('t1&t2')) == 2)

print('== 金典：业务 ==')
o = mock_mod(J, [
    ('user/info', {'status': True, 'data': {'nickName': '小明'}}),
    ('sign/status', {'status': True, 'data': {'signed': False}}),
    ('daily/sign', {'status': True, 'data': {'dailySign': {'bonusPoint': 10}}}),
])
try:
    ok, msg = J.run_account('tk', 1)
finally:
    restore(J, o)
chk('金典签到成功', ok, msg.replace('\n', ' / '))
chk('金典显示用户', '小明' in msg, msg.replace('\n', ' / '))
chk('金典显示加分', '+10' in msg, msg.replace('\n', ' / '))

o = mock_mod(J, [
    ('user/info', {'status': True, 'data': {}}),
    ('sign/status', {'status': True, 'data': {'signed': True}}),
])
try:
    ok, msg = J.run_account('tk', 1)
finally:
    restore(J, o)
chk('金典已签到提前返回', ok and '已签到' in msg, msg.replace('\n', ' / '))

o = mock_mod(J, [('user/info', {'status': False, 'message': 'token无效'})])
try:
    ok, msg = J.run_account('tk', 1)
finally:
    restore(J, o)
chk('金典token失效判失败', not ok, msg.replace('\n', ' / '))

# ============ 雀巢 ============
N = load('服务/sites/nestle.py', 'nestle')
print('\n== 雀巢：解析 ==')
chk('单账号', len(N.parse_accounts('tok1')) == 1)
chk('剥离 Bearer 前缀', N.parse_accounts('Bearer abc')[0] == 'abc',
    N.parse_accounts('Bearer abc'))
chk('多账号换行', len(N.parse_accounts('t1\nt2')) == 2)

print('== 雀巢：业务 ==')
o = mock_mod(N, [
    ('GetUserInfo', {'errcode': 200, 'data': {'nickName': 'u'}}),
    ('task/getlist', {'errcode': 200, 'data': [
        {'task_guid': 'g1', 'task_title': '每日签到'},
        {'task_guid': 'g2', 'task_title': '浏览商品'},
    ]}),
    ('task/add', {'errcode': 200, 'errmsg': '完成'}),
    ('getuserbalance', {'errcode': 200, 'data': {'balance': 500}}),
])
try:
    ok, msg = N.run_account('tk', 1)
finally:
    restore(N, o)
chk('雀巢整体成功', ok, msg.replace('\n', ' / '))
chk('雀巢任务数 2', '任务数: 2' in msg, msg.replace('\n', ' / '))
chk('雀巢完成 2 个', '2 成功' in msg, msg.replace('\n', ' / '))
chk('雀巢显示积分', '500' in msg, msg.replace('\n', ' / '))

o = mock_mod(N, [('GetUserInfo', {'errcode': 401, 'errmsg': '未授权'})])
try:
    ok, msg = N.run_account('tk', 1)
finally:
    restore(N, o)
chk('雀巢token失效判失败', not ok, msg.replace('\n', ' / '))

o = mock_mod(N, [
    ('GetUserInfo', {'errcode': 200}),
    ('task/getlist', {'errcode': 200, 'data': [{'task_guid': 'g1', 'task_title': 'A'}]}),
    ('task/add', {'errcode': 500, 'errmsg': '已达上限'}),
    ('getuserbalance', {'errcode': 200, 'data': {'balance': 1}}),
])
try:
    ok, msg = N.run_account('tk', 1)
finally:
    restore(N, o)
chk('雀巢单任务失败不影响整体', ok and '跳过' in msg, msg.replace('\n', ' / '))

# ============ 美的会员 ============
M = load('服务/sites/midea.py', 'midea')
print('\n== 美的：解析 ==')
chk('Cookie 含分号不切分',
    len(M.parse_accounts('a=1; b=2; c=3')) == 1,
    M.parse_accounts('a=1; b=2; c=3'))
chk('多账号换行', len(M.parse_accounts('a=1; b=2\nc=3; d=4')) == 2)

print('== 美的：业务 ==')
o = mock_mod(M, [
    ('getmucuserinfo', {'errcode': 0, 'data': {'nickName': '美粉'}}),
    ('create_daily_score', {'errcode': 0, 'data': {'score': 5}}),
    ('get_growth_status', {'errcode': 0, 'data': {'growthValue': 1200}}),
])
try:
    ok, msg = M.run_account('a=1; b=2', 1)
finally:
    restore(M, o)
chk('美的签到成功', ok, msg.replace('\n', ' / '))
chk('美的显示用户', '美粉' in msg, msg.replace('\n', ' / '))
chk('美的显示加分', '+5' in msg, msg.replace('\n', ' / '))
chk('美的显示成长值', '1200' in msg, msg.replace('\n', ' / '))

o = mock_mod(M, [
    ('getmucuserinfo', {'errcode': 0, 'data': {}}),
    ('create_daily_score', {'errcode': 1001, 'errmsg': '今日已签'}),
    ('get_growth_status', {'errcode': 0, 'data': {}}),
])
try:
    ok, msg = M.run_account('a=1', 1)
finally:
    restore(M, o)
chk('美的已签到不报错', ok and '已签' in msg, msg.replace('\n', ' / '))

o = mock_mod(M, [('getmucuserinfo', {'errcode': -1, 'errmsg': 'cookie过期'})])
try:
    ok, msg = M.run_account('a=1', 1)
finally:
    restore(M, o)
chk('美的Cookie失效判失败', not ok, msg.replace('\n', ' / '))

# ============ 主流程 ============
print('\n== 主流程 ==')
for mod, env, sample in ((J, 'JINDIAN_ACCOUNTS', 'tk'),
                         (N, 'NESTLE_ACCOUNTS', 'tk'),
                         (M, 'MIDEA_ACCOUNTS', 'a=1')):
    os.environ[env] = ''
    chk('%s 无配置返回0' % mod.SITE_NAME, mod.main() == 0)
    os.environ[env] = sample
    o_run = mod.run_account
    mod.run_account = lambda a, i: (True, 'ok')
    chk('%s 全成功返回0' % mod.SITE_NAME, mod.main() == 0)
    mod.run_account = lambda a, i: (False, 'bad')
    chk('%s 有失败返回1' % mod.SITE_NAME, mod.main() == 1)
    mod.run_account = o_run
    os.environ.pop(env, None)

sys.exit(summary())
