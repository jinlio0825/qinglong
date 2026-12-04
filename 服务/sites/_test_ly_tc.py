# -*- coding: utf-8 -*-
"""同程旅行测试"""
import os
import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _testlib import load, chk, summary

M = load('服务/sites/ly_tongcheng.py', 'ly_tc')

print('== 账号解析 ==')
a = M.parse_accounts('138#tok#dev')
chk('单账号三字段', len(a) == 1 and a[0]['phone'] == '138'
    and a[0]['token'] == 'tok' and a[0]['device'] == 'dev', a)
chk('& 分隔', len(M.parse_accounts('1#t#d&2#t#d')) == 2)
chk('@ 分隔', len(M.parse_accounts('1#t#d@2#t#d')) == 2)
chk('换行分隔', len(M.parse_accounts('1#t#d\n2#t#d')) == 2)
chk('字段不足跳过', len(M.parse_accounts('1#t')) == 0)

print('== headers ==')
h = M.headers_of({'phone': '138', 'token': 'tk', 'device': 'dv'})
chk('phone 正确', h['phone'] == '138')
chk('apptoken 正确', h['apptoken'] == 'tk')
chk('device 正确', h['device'] == 'dv')

print('== 业务分支（mock）==')

def mock_mod(handlers):
    orig = M.requests.Session

    class R:
        status_code = 200
        def __init__(s, d): s._d = d
        def json(s): return s._d

    class S:
        trust_env = True
        def post(s, url, **kw):
            for sub, d in handlers:
                if sub in url:
                    return R(d)
            return R({'code': 0, 'data': {}})
        def close(s): pass
    M.requests.Session = S
    return orig

ACC = M.parse_accounts('138#tok#dev')[0]

# 全成功
o = mock_mod([
    ('signIndex', {'code': 0, 'data': {'mileage': 10}}),
    ('taskList', {'code': 0, 'data': {'taskList': [
        {'taskCode': 'c1', 'id': 'i1', 'status': 0},
    ]}}),
    ('task/start', {'code': 0}),
    ('task/finish', {'code': 0}),
])
try:
    ok, msg = M.run_account(ACC, 1)
finally:
    M.requests.Session = o
chk('全成功', ok, msg.replace('\n', ' / '))
chk('显示里程', '+10' in msg, msg.replace('\n', ' / '))
chk('任务完成 1', '完成 1' in msg, msg.replace('\n', ' / '))

# 待领奖任务
o = mock_mod([
    ('signIndex', {'code': 0}),
    ('taskList', {'code': 0, 'data': {'taskList': [
        {'taskCode': 'c2', 'id': 'i2', 'status': 2},
    ]}}),
    ('task/receive', {'code': 0}),
])
try:
    ok, msg = M.run_account(ACC, 1)
finally:
    M.requests.Session = o
chk('待领奖走 receive', '完成 1' in msg, msg.replace('\n', ' / '))

# token 失效
o = mock_mod([('signIndex', {'code': 401, 'msg': 'token失效了，请更新'})])
try:
    ok, msg = M.run_account(ACC, 1)
finally:
    M.requests.Session = o
chk('token 失效判失败', not ok, msg)
chk('提示重新抓包', '重新抓包' in msg, msg)

# 已签到
o = mock_mod([('signIndex', {'code': 500, 'msg': '今日已签到'})])
try:
    ok, msg = M.run_account(ACC, 1)
finally:
    M.requests.Session = o
chk('已签到不判失败', ok and '已签到' in msg, msg.replace('\n', ' / '))

print('== 主流程 ==')
os.environ['LY_ACCOUNTS'] = ''
chk('无配置返回 0', M.main() == 0)

os.environ['LY_ACCOUNTS'] = '138#tok#dev'
o_run = M.run_account
M.run_account = lambda a, i: (True, 'ok')
chk('全成功返回 0', M.main() == 0)
M.run_account = lambda a, i: (False, 'bad')
chk('有失败返回 1', M.main() == 1)
M.run_account = o_run
os.environ.pop('LY_ACCOUNTS', None)

sys.exit(summary())
