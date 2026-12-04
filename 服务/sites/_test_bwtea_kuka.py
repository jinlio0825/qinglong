# -*- coding: utf-8 -*-
"""霸王茶姬 + 顾家家居 合并测试"""
import os
import sys
from datetime import datetime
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
            return R({'code': -1, 'msg': 'no mock'})
        def close(s): pass
    mod.requests.Session = S
    return orig


# ===== 霸王茶姬 =====
B = load('服务/sites/bwtea.py', 'bwtea')
print('== 霸王茶姬：解析 ==')
a = B.parse_accounts('tokA#uidB')
chk('单账号', len(a) == 1 and a[0]['token'] == 'tokA' and a[0]['uid'] == 'uidB', a)
chk('多账号换行', len(B.parse_accounts('t1#u1\nt2#u2')) == 2)
chk('缺字段跳过', len(B.parse_accounts('onlytoken')) == 0)

print('== 霸王茶姬：业务 ==')
ACC = B.parse_accounts('tk#uid')[0]
TODAY = datetime.now().strftime('%Y-%m-%d')

o = mock_mod(B, [
    ('customer-center', {'code': 0, 'data': {'nickName': '茶友'}}),
    ('sign/detail', {'code': 0, 'data': {'signInDateList': []}}),
    ('sign/signIn', {'code': 0, 'data': {'integral': 3}}),
])
try:
    ok, msg = B.run_account(ACC, 1)
finally:
    B.requests.Session = o
chk('霸王茶姬签到成功', ok, msg.replace('\n', ' / '))
chk('显示用户', '茶友' in msg, msg.replace('\n', ' / '))
chk('显示积分', '+3' in msg, msg.replace('\n', ' / '))

# 今天已签 -> 提前返回
o = mock_mod(B, [
    ('customer-center', {'code': 0, 'data': {}}),
    ('sign/detail', {'code': 0, 'data': {'signInDateList': [TODAY]}}),
])
try:
    ok, msg = B.run_account(ACC, 1)
finally:
    B.requests.Session = o
chk('今日已签提前返回', ok and '已签到' in msg, msg.replace('\n', ' / '))

o = mock_mod(B, [('customer-center', {'code': 401, 'msg': 'token失效'})])
try:
    ok, msg = B.run_account(ACC, 1)
finally:
    B.requests.Session = o
chk('token失效判失败', not ok, msg.replace('\n', ' / '))

# ===== 主流程 =====
print('\n== 主流程 ==')
for mod, env, sample in ((B, 'BWTEA_ACCOUNTS', 't#u'),):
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
