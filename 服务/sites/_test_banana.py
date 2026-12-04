# -*- coding: utf-8 -*-
"""香蕉视频测试"""
import os
import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _testlib import load, chk, summary

M = load('服务/sites/banana.py', 'banana')

print('== 账号解析 ==')
a = M.parse_accounts('13800138000#pwd')
chk('两字段', len(a) == 1 and a[0]['phone'] == '13800138000'
    and a[0]['pwd'] == 'pwd', a)
chk('& 分隔', len(M.parse_accounts('p1#x&p2#y')) == 2)
chk('换行分隔', len(M.parse_accounts('p1#x\np2#y')) == 2)
chk('缺密码跳过', len(M.parse_accounts('13800138000')) == 0)

print('== 业务分支（mock）==')

def mock_mod(handlers):
    orig = M.requests.Session

    class R:
        status_code = 200
        def __init__(s, d): s._d = d
        def json(s): return s._d

    class S:
        trust_env = True
        def request(s, method, url, headers=None, data=None, json=None, timeout=None):
            for sub, d in handlers:
                if sub in url:
                    return R(d)
            return R({'retcode': 404, 'errmsg': 'no mock'})
        def close(s): pass
    M.requests.Session = S
    return orig

ACC = M.parse_accounts('138#pw')[0]

# 全成功
o = mock_mod([
    ('/login', {'retcode': 0, 'data': {'xxx_api_auth': 'AUTH1'}}),
    ('/ucp/index', {'retcode': 0, 'data': {'user': {'username': '用户A',
                                                    'coin': 1200}}}),
    ('/ucp/task/sign', {'retcode': 0, 'data': {'taskdone': 30}}),
])
try:
    ok, msg = M.run_account(ACC, 1)
finally:
    M.requests.Session = o
chk('全成功', ok, msg.replace('\n', ' / '))
chk('登录成功', '登录: 成功' in msg, msg.replace('\n', ' / '))
chk('显示用户名', '用户A' in msg, msg.replace('\n', ' / '))
chk('显示金币', '1200' in msg, msg.replace('\n', ' / '))
chk('签到加金币', '金币+30' in msg, msg.replace('\n', ' / '))

# 登录失败
o = mock_mod([('/login', {'retcode': 1, 'errmsg': '密码错误'})])
try:
    ok, msg = M.run_account(ACC, 1)
finally:
    M.requests.Session = o
chk('登录失败判失败', not ok, msg)
chk('提示账号密码', '账号密码' in msg, msg)

# 无 auth
o = mock_mod([('/login', {'retcode': 0, 'data': {}})])
try:
    ok, msg = M.run_account(ACC, 1)
finally:
    M.requests.Session = o
chk('无 auth 判失败', not ok and '认证' in msg, msg)

# 已签到
o = mock_mod([
    ('/login', {'retcode': 0, 'data': {'xxx_api_auth': 'A'}}),
    ('/ucp/index', {'retcode': 0, 'data': {}}),
    ('/ucp/task/sign', {'retcode': 1, 'errmsg': '今日已签到'}),
])
try:
    ok, msg = M.run_account(ACC, 1)
finally:
    M.requests.Session = o
chk('已签到不判失败', ok and '已签到' in msg, msg.replace('\n', ' / '))

print('== 主流程 ==')
os.environ['BANANA_ACCOUNTS'] = ''
chk('无配置返回 0', M.main() == 0)

os.environ['BANANA_ACCOUNTS'] = '138#pw'
o_run = M.run_account
M.run_account = lambda a, i: (True, 'ok')
chk('全成功返回 0', M.main() == 0)
M.run_account = lambda a, i: (False, 'bad')
chk('有失败返回 1', M.main() == 1)
M.run_account = o_run
os.environ.pop('BANANA_ACCOUNTS', None)

sys.exit(summary())
