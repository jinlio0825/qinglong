# -*- coding: utf-8 -*-
"""嘉立创 + 奈雪的茶 合并测试"""
import os
import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _testlib import load, chk, summary


def mock_mod(mod, resp):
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
            return R({'code': -1, 'message': 'no mock', 'msg': 'no mock'})
        def close(s): pass
    mod.requests.Session = S
    return orig


# ===== 嘉立创 =====
J = load('服务/sites/jlc.py', 'jlc')
print('== 嘉立创：解析 ==')
a = J.parse_accounts('tokA#secB')
chk('单账号', len(a) == 1 and a[0]['token'] == 'tokA' and a[0]['secret'] == 'secB', a)
chk('多账号换行', len(J.parse_accounts('t1#s1\nt2#s2')) == 2)
chk('多账号&分隔', len(J.parse_accounts('t1#s1&t2#s2')) == 2)
chk('缺字段跳过', len(J.parse_accounts('onlytoken')) == 0)

print('== 嘉立创：业务 ==')
ACC = J.parse_accounts('tk#sc')[0]
o = mock_mod(J, [
    ('selectPersonalInfo', {'code': 0, 'data': {'nickName': '工程师'}}),
    ('getCurrentUserSignInConfig', {'code': 0, 'data': {}}),
    ('signIn', {'code': 0, 'data': {'integral': 5}}),
    ('receiveVoucher', {'code': 0}),
])
try:
    ok, msg = J.run_account(ACC, 1)
finally:
    J.requests.Session = o
chk('嘉立创全成功', ok, msg.replace('\n', ' / '))
chk('嘉立创显示用户', '工程师' in msg, msg.replace('\n', ' / '))
chk('嘉立创显示积分', '+5' in msg, msg.replace('\n', ' / '))
chk('嘉立创显示领券', '领券: 成功' in msg, msg.replace('\n', ' / '))

o = mock_mod(J, [
    ('selectPersonalInfo', {'code': 0, 'data': {}}),
    ('signIn', {'code': 400, 'message': '今日已签到'}),
    ('receiveVoucher', {'code': 400, 'message': '无券'}),
])
try:
    ok, msg = J.run_account(ACC, 1)
finally:
    J.requests.Session = o
chk('嘉立创已签到不判失败', ok, msg.replace('\n', ' / '))

o = mock_mod(J, [('selectPersonalInfo', {'code': 401, 'message': 'token失效'})])
try:
    ok, msg = J.run_account(ACC, 1)
finally:
    J.requests.Session = o
chk('嘉立创token失效判失败', not ok, msg.replace('\n', ' / '))

# ===== 奈雪 =====
N = load('服务/sites/naixue.py', 'naixue')
print('\n== 奈雪：解析 ==')
chk('单账号', len(N.parse_accounts('tok1')) == 1)
chk('剥离 Bearer', N.parse_accounts('Bearer abc')[0] == 'abc')
chk('多账号换行', len(N.parse_accounts('t1\nt2')) == 2)
chk('多账号#分隔', len(N.parse_accounts('t1#t2')) == 2)

print('== 奈雪：业务 ==')
o = mock_mod(N, [
    ('base-userinfo', {'code': 0, 'data': {'nickName': '奶茶控'}}),
    ('sign/records', {'code': 0, 'data': {'signCount': 8}}),
    ('sign/save', {'code': 0, 'message': '签到成功'}),
])
try:
    ok, msg = N.run_account('tk', 1)
finally:
    N.requests.Session = o
chk('奈雪全成功', ok, msg.replace('\n', ' / '))
chk('奈雪显示用户', '奶茶控' in msg, msg.replace('\n', ' / '))
chk('奈雪显示已签天数', '8 天' in msg, msg.replace('\n', ' / '))

o = mock_mod(N, [
    ('base-userinfo', {'code': 0, 'data': {}}),
    ('sign/records', {'code': 0, 'data': {}}),
    ('sign/save', {'code': 400, 'message': '今日已签到'}),
])
try:
    ok, msg = N.run_account('tk', 1)
finally:
    N.requests.Session = o
chk('奈雪已签到判成功', ok and '已签' in msg, msg.replace('\n', ' / '))

o = mock_mod(N, [('base-userinfo', {'code': 401, 'message': '未授权'})])
try:
    ok, msg = N.run_account('tk', 1)
finally:
    N.requests.Session = o
chk('奈雪token失效判失败', not ok, msg.replace('\n', ' / '))

# ===== 主流程 =====
print('\n== 主流程 ==')
for mod, env, sample in ((J, 'JLC_ACCOUNTS', 't#s'), (N, 'NAIXUE_ACCOUNTS', 'tk')):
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
