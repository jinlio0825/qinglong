# -*- coding: utf-8 -*-
"""联想测试"""
import os
import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _testlib import load, chk, summary

M = load('服务/sites/lenovo.py', 'lenovo')

print('== 账号解析 ==')
chk('单 token', len(M.parse_accounts('tk1')) == 1)
chk('& 分隔', len(M.parse_accounts('t1&t2')) == 2)
chk('换行分隔', len(M.parse_accounts('t1\nt2')) == 2)
chk('空行跳过', len(M.parse_accounts('t1\n\n')) == 1)

print('== signkey 生成 ==')
try:
    sk = M.gen_signkey()
    chk('生成为 base64 串', isinstance(sk, str) and len(sk) > 50, len(sk))
except Exception as e:
    chk('signkey 不抛异常', False, e)

print('== headers ==')
h = M.base_headers('tk')
chk('accesstoken 正确', h['accesstoken'] == 'tk')
chk('tenantid 正确', h['tenantid'] == '25')
chk('clientid 正确', h['clientid'] == '2')
chk('有 signkey 时带上', 'signkey' in M.base_headers('tk', 'SK'))

print('== 业务分支（mock）==')

def mock_mod(handlers):
    orig = M.requests.Session

    class R:
        status_code = 200
        def __init__(s, d): s._d = d
        def json(s): return s._d

    class S:
        trust_env = True
        def request(s, method, url, headers=None, **kw):
            for sub, d in handlers:
                if sub in url:
                    return R(d)
            return R({'code': 400, 'message': 'no mock'})
        def close(s): pass
    M.requests.Session = S
    return orig

# 全成功
o = mock_mod([
    ('ssoCheck', {'code': 0, 'data': {'serviceToken': 'ST', 'lenovoId': 'LID'}}),
    ('task/checkIn', {'code': 0, 'data': {'points': 5}}),
    ('getUserTaskList', {'code': 0, 'data': [
        {'taskId': 't1', 'taskState': 0, 'type': 1},
        {'taskId': 't2', 'taskState': 1, 'type': 1},
    ]}),
    ('selectTaskPrize', {'code': 0}),
    ('userFinishTask', {'code': 0}),
])
try:
    ok, msg = M.run_account('tk', 1)
finally:
    M.requests.Session = o
chk('全成功', ok, msg.replace('\n', ' / '))
chk('登录成功', '登录: 成功' in msg, msg.replace('\n', ' / '))
chk('签到加分', '+5' in msg, msg.replace('\n', ' / '))
chk('任务完成 1 跳过 1', '完成 1' in msg and '跳过 1' in msg, msg.replace('\n', ' / '))

# ssoCheck 失败
o = mock_mod([('ssoCheck', {'code': 401, 'message': 'access_token 失效'})])
try:
    ok, msg = M.run_account('tk', 1)
finally:
    M.requests.Session = o
chk('ssoCheck 失败判失败', not ok, msg)
chk('提示 token 过期', '过期' in msg, msg)

# 无 serviceToken
o = mock_mod([('ssoCheck', {'code': 0, 'data': {}})])
try:
    ok, msg = M.run_account('tk', 1)
finally:
    M.requests.Session = o
chk('无 serviceToken 报错', not ok and 'serviceToken' in msg, msg)

# 已签到
o = mock_mod([
    ('ssoCheck', {'code': 0, 'data': {'serviceToken': 'ST', 'lenovoId': 'L'}}),
    ('task/checkIn', {'code': 500, 'message': '今日已签到'}),
    ('getUserTaskList', {'code': 0, 'data': []}),
])
try:
    ok, msg = M.run_account('tk', 1)
finally:
    M.requests.Session = o
chk('已签到不判失败', ok and '已签到' in msg, msg.replace('\n', ' / '))

print('== 主流程 ==')
os.environ['LENOVO_ACCOUNTS'] = ''
chk('无配置返回 0', M.main() == 0)

os.environ['LENOVO_ACCOUNTS'] = 'tk'
o_run = M.run_account
M.run_account = lambda t, i: (True, 'ok')
chk('全成功返回 0', M.main() == 0)
M.run_account = lambda t, i: (False, 'bad')
chk('有失败返回 1', M.main() == 1)
M.run_account = o_run
os.environ.pop('LENOVO_ACCOUNTS', None)

sys.exit(summary())
