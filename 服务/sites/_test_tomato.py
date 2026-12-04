# -*- coding: utf-8 -*-
"""统一茄皇测试"""
import os
import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _testlib import load, chk, summary

M = load('服务/sites/tomato_king.py', 'qh')

print('== 账号解析 ==')
a = M.parse_accounts('wid1#open1')
chk('单账号', len(a) == 1 and a[0]['wid'] == 'wid1' and a[0]['openId'] == 'open1', a)
chk('& 分隔', len(M.parse_accounts('w1#o1&w2#o2')) == 2)
chk('换行分隔', len(M.parse_accounts('w1#o1\nw2#o2')) == 2)
chk('缺字段跳过', len(M.parse_accounts('onlywid')) == 0)
chk('空字段跳过', len(M.parse_accounts('#o1')) == 0)

print('== headers ==')
h = M.base_headers('tok123')
chk('带 token', h['Authorization'] == 'tok123')
chk('无 token 时不带', 'Authorization' not in M.base_headers())

print('== 业务分支（mock）==')

def mock_mod(handlers):
    orig = M.requests.Session

    class R:
        status_code = 200
        def __init__(s, d): s._d = d
        def json(s): return s._d

    class S:
        trust_env = True
        def request(s, method, url, **kw):
            for sub, d in handlers:
                if sub in url:
                    return R(d)
            return R({'code': 0, 'data': {}})
        def close(s): pass
    M.requests.Session = S
    return orig

ACC = M.parse_accounts('w1#o1')[0]

# 全成功
o = mock_mod([
    ('tomato/login', {'code': 0, 'data': {'token': 'tk', 'tomatoUserId': 'u1'}}),
    ('tomato/home', {'code': 0, 'data': {'tomatoNum': 5, 'energy': 100}}),
    ('tomato/tasks', {'code': 0, 'data': [
        {'taskId': 't1', 'status': 0},
        {'taskId': 't2', 'status': 2},
    ]}),
    ('tasks/complete', {'code': 0}),
    ('tomato/friends', {'code': 0, 'data': [{'userId': 'f1'}]}),
    ('friends/steal', {'code': 0}),
])
try:
    ok, msg = M.run_account(ACC, 1)
finally:
    M.requests.Session = o
chk('全成功', ok, msg.replace('\n', ' / '))
chk('登录成功', '登录: 成功' in msg, msg.replace('\n', ' / '))
chk('显示状态', '番茄 5' in msg and '能量 100' in msg, msg.replace('\n', ' / '))
chk('任务完成 1 跳过 1', '完成 1' in msg and '跳过 1' in msg, msg.replace('\n', ' / '))
chk('偷能量 1 次', '偷能量: 1 次' in msg, msg.replace('\n', ' / '))

# 登录失败
o = mock_mod([('tomato/login', {'code': 400, 'msg': 'openId 无效'})])
try:
    ok, msg = M.run_account(ACC, 1)
finally:
    M.requests.Session = o
chk('登录失败判失败', not ok, msg)
chk('提示 wid/openId', 'wid' in msg or 'openId' in msg, msg)

# 无 token 返回
o = mock_mod([('tomato/login', {'code': 0, 'data': {}})])
try:
    ok, msg = M.run_account(ACC, 1)
finally:
    M.requests.Session = o
chk('无 token 明确报错', not ok and '未返回 token' in msg, msg)

# 无好友
o = mock_mod([
    ('tomato/login', {'code': 0, 'data': {'token': 'tk'}}),
    ('tomato/home', {'code': 0, 'data': {}}),
    ('tomato/tasks', {'code': 0, 'data': []}),
    ('tomato/friends', {'code': 0, 'data': []}),
])
try:
    ok, msg = M.run_account(ACC, 1)
finally:
    M.requests.Session = o
chk('无好友正常返回', ok, msg.replace('\n', ' / '))
chk('偷能量 0 次', '偷能量: 0 次' in msg, msg.replace('\n', ' / '))

print('== 主流程 ==')
os.environ['QH_ACCOUNTS'] = ''
chk('无配置返回 0', M.main() == 0)

os.environ['QH_ACCOUNTS'] = 'w1#o1'
o_run = M.run_account
M.run_account = lambda a, i: (True, 'ok')
chk('全成功返回 0', M.main() == 0)
M.run_account = lambda a, i: (False, 'bad')
chk('有失败返回 1', M.main() == 1)
M.run_account = o_run
os.environ.pop('QH_ACCOUNTS', None)

sys.exit(summary())
