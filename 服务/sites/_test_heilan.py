# -*- coding: utf-8 -*-
"""海澜之家测试"""
import os
import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _testlib import load, chk, summary

M = load('服务/sites/heilan.py', 'heilan')

print('== 账号解析 ==')
chk('单 union_id', len(M.parse_accounts('oHds-abc')) == 1)
chk('& 分隔', len(M.parse_accounts('u1&u2')) == 2)
chk('换行分隔', len(M.parse_accounts('u1\nu2')) == 2)
chk('空行跳过', len(M.parse_accounts('u1\n\n')) == 1)

print('== headers ==')
h = M.headers_of('UID')
chk('无 token 时不含 Authorization', 'Authorization' not in h)
chk('含 token 时带上', 'Authorization' in M.headers_of('UID', 'TK'))
chk('Bearer 格式', M.headers_of('UID', 'TK')['Authorization'] == 'Bearer TK')
chk('Referer 含 union_id', 'UID' in M.headers_of('UID', 'TK')['Referer'])

print('== 业务分支（mock）==')

def mock_mod(handlers):
    orig = M.requests.Session

    class R:
        status_code = 200
        def __init__(s, d): s._d = d
        def json(s): return s._d

    class S:
        trust_env = True
        def post(s, url, headers=None, json=None, timeout=None):
            for sub, d in handlers:
                if sub in url:
                    return R(d)
            return R({'code': 404, 'message': 'no mock'})
        def close(s): pass
    M.requests.Session = S
    return orig

# 全成功
o = mock_mod([
    ('authorized-login', {'code': 200, 'data': {'token': 'TK1'}}),
    ('day-list', {'code': 200, 'data': {'day_sign_status': False}}),
    ('day-sign', {'code': 200, 'data': {
        'water_num': 10, 'day_sign_list': {'day_num': 3}}}),
    ('get-today-water', {'code': 200, 'data': {'water_num': 5}}),
    ('receive-task-water', {'code': 200, 'data': {'water_num': 8}}),
])
try:
    ok, msg = M.run_account('oHds-abc', 1)
finally:
    M.requests.Session = o
chk('全成功', ok, msg.replace('\n', ' / '))
chk('登录成功', '登录: 成功' in msg, msg.replace('\n', ' / '))
chk('签到电力', '电力+10' in msg, msg.replace('\n', ' / '))
chk('连续天数', '连续3天' in msg, msg.replace('\n', ' / '))
chk('今日电力', '今日电力: 已领取' in msg, msg.replace('\n', ' / '))
chk('任务电力', '任务电力: 已领取' in msg, msg.replace('\n', ' / '))

# 已签到 -> 跳过签到
o = mock_mod([
    ('authorized-login', {'code': 200, 'data': {'token': 'TK'}}),
    ('day-list', {'code': 200, 'data': {'day_sign_status': True}}),
    ('get-today-water', {'code': 200, 'data': {}}),
    ('receive-task-water', {'code': 200, 'data': {}}),
])
try:
    ok, msg = M.run_account('oHds-abc', 1)
finally:
    M.requests.Session = o
chk('已签到提前返回', ok and '已签到' in msg, msg.replace('\n', ' / '))
chk('已签不再调签到接口', '签到: 成功' not in msg, msg.replace('\n', ' / '))

# union_id 失效
o = mock_mod([('authorized-login', {'code': 401, 'message': 'union_id 无效'})])
try:
    ok, msg = M.run_account('bad', 1)
finally:
    M.requests.Session = o
chk('登录失败判失败', not ok, msg)
chk('提示 union_id', 'union_id' in msg, msg)

# 签到失败
o = mock_mod([
    ('authorized-login', {'code': 200, 'data': {'token': 'TK'}}),
    ('day-list', {'code': 200, 'data': {'day_sign_status': False}}),
    ('day-sign', {'code': 500, 'message': '活动未开始'}),
    ('get-today-water', {'code': 200, 'data': {}}),
    ('receive-task-water', {'code': 200, 'data': {}}),
])
try:
    ok, msg = M.run_account('oHds-abc', 1)
finally:
    M.requests.Session = o
chk('签到失败判失败', not ok and '活动未开始' in msg, msg.replace('\n', ' / '))

print('== 主流程 ==')
os.environ['HLZJ_ACCOUNTS'] = ''
chk('无配置返回 0', M.main() == 0)

os.environ['HLZJ_ACCOUNTS'] = 'oHds-abc'
o_run = M.run_account
M.run_account = lambda u, i: (True, 'ok')
chk('全成功返回 0', M.main() == 0)
M.run_account = lambda u, i: (False, 'bad')
chk('有失败返回 1', M.main() == 1)
M.run_account = o_run
os.environ.pop('HLZJ_ACCOUNTS', None)

sys.exit(summary())
