# -*- coding: utf-8 -*-
"""健达福利社 + 海天美味馆 合并测试"""
import os
import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _testlib import load, chk, summary

# ---------------- 健达 ----------------
K = load('服务/sites/kinder.py', 'kinder')
print('== 健达：账号解析 ==')
a = K.parse_accounts('tokA&projB')
chk('单账号', len(a) == 1 and a[0]['token'] == 'tokA' and a[0]['project'] == 'projB', a)
chk('多账号换行', len(K.parse_accounts('t1&p1\nt2&p2')) == 2)
chk('多账号#分隔', len(K.parse_accounts('t1&p1#t2&p2')) == 2)
chk('缺字段跳过', len(K.parse_accounts('onlytoken')) == 0)

print('== 健达：业务分支 ==')

def mock_session(mod, resp):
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
            return R({'code': -1, 'msg': 'no mock'})
        def close(s): pass
    mod.requests.Session = S
    return orig

ACC = K.parse_accounts('tk&pj')[0]
orig = mock_session(K, [
    ('signin/record/create', {'code': 0, 'msg': '签到成功'}),
    ('lottery/v1/record/create', {'code': 0, 'data': {'prizeName': '优惠券'}}),
    ('member/point/get', {'code': 0, 'data': {'point': 350}}),
])
try:
    ok, msg = K.run_account(ACC, 1)
finally:
    K.requests.Session = orig
chk('健达全成功', ok, msg.replace('\n', ' / '))
chk('健达显示奖品', '优惠券' in msg, msg.replace('\n', ' / '))
chk('健达显示积分', '350' in msg, msg.replace('\n', ' / '))

orig = mock_session(K, [('signin/record/create', {'code': 0, 'msg': '今日已签到'})])
try:
    ok, msg = K.run_account(ACC, 1)
finally:
    K.requests.Session = orig
chk('健达已签到判成功', ok, msg.replace('\n', ' / '))

orig = mock_session(K, [('signin/record/create', {'code': 401, 'msg': 'token失效'})])
try:
    ok, msg = K.run_account(ACC, 1)
finally:
    K.requests.Session = orig
chk('健达token失效判失败', not ok, msg.replace('\n', ' / '))

# ---------------- 海天 ----------------
H = load('服务/sites/haday.py', 'haday')
print('\n== 海天：账号解析 ==')
a = H.parse_accounts('authX&uuidY')
chk('单账号', len(a) == 1 and a[0]['auth'] == 'authX' and a[0]['uuid'] == 'uuidY', a)
chk('多账号换行', len(H.parse_accounts('a1&u1\na2&u2')) == 2)
chk('多账号#分隔', len(H.parse_accounts('a1&u1#a2&u2')) == 2)
chk('缺字段跳过', len(H.parse_accounts('onlyauth')) == 0)

print('== 海天：业务分支 ==')
ACC2 = H.parse_accounts('au&uu')[0]
orig = mock_session(H, [
    ('sign/activity/sign', {'code': 0, 'data': {'sign_day_num': 7}}),
    ('getLoginOpporturnity', {'code': 0}),
    ('activity/extract', {'code': 0, 'data': {'prizeName': '5元券'}}),
    ('activity/redeem', {'code': 0}),
    ('points/current', {'code': 0, 'data': {'points': 888}}),
])
try:
    ok, msg = H.run_account(ACC2, 1)
finally:
    H.requests.Session = orig
chk('海天全成功', ok, msg.replace('\n', ' / '))
chk('海天显示签到天数', '第7天' in msg, msg.replace('\n', ' / '))
chk('海天显示奖品', '5元券' in msg, msg.replace('\n', ' / '))
chk('海天显示积分', '888' in msg, msg.replace('\n', ' / '))

orig = mock_session(H, [('sign/activity/sign', {'code': 0, 'msg': '已签到'})])
try:
    ok, msg = H.run_account(ACC2, 1)
finally:
    H.requests.Session = orig
chk('海天已签到判成功', ok, msg.replace('\n', ' / '))

orig = mock_session(H, [('sign/activity/sign', {'code': 500, 'msg': '系统错误'})])
try:
    ok, msg = H.run_account(ACC2, 1)
finally:
    H.requests.Session = orig
chk('海天失败判失败', not ok, msg.replace('\n', ' / '))

# ---------------- 主流程 ----------------
print('\n== 主流程 ==')
for mod, env in ((K, 'KUMI_ACCOUNTS'), (H, 'HADAY_ACCOUNTS')):
    os.environ[env] = ''
    chk('%s 无配置返回0' % mod.SITE_NAME, mod.main() == 0)
    orig_run = mod.run_account
    os.environ[env] = 'x&y'
    mod.run_account = lambda a, i: (True, 'ok')
    chk('%s 全成功返回0' % mod.SITE_NAME, mod.main() == 0)
    mod.run_account = lambda a, i: (False, 'bad')
    chk('%s 有失败返回1' % mod.SITE_NAME, mod.main() == 1)
    mod.run_account = orig_run
    os.environ.pop(env, None)

sys.exit(summary())
