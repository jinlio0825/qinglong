# -*- coding: utf-8 -*-
"""南方航空测试"""
import os
import sys
from datetime import datetime
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _testlib import load, chk, summary

M = load('服务/sites/csair.py', 'csair')

print('== 账号解析 ==')
chk('单 token', len(M.parse_accounts('tk1')) == 1)
chk('容忍 sign_user_token= 前缀',
    M.parse_accounts('sign_user_token=abc')[0] == 'abc',
    M.parse_accounts('sign_user_token=abc'))
chk('& 分隔', len(M.parse_accounts('t1&t2')) == 2)
chk('空行跳过', len(M.parse_accounts('t1\n\nt2')) == 2)

print('== headers ==')
h = M.headers_of('tok')
chk('Cookie 拼接正确', h['Cookie'] == 'sign_user_token=tok', h['Cookie'])

print('== 状态判定 ==')
chk('code=0 成功', M.is_ok({'code': 0}))
chk('code=200 成功', M.is_ok({'code': 200}))
chk('status=True 成功', M.is_ok({'status': True}))
chk('code=500 失败', not M.is_ok({'code': 500}))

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

TODAY = datetime.now().strftime('%Y-%m-%d')

# 未签到 -> 签到成功
o = mock_mod([
    ('getSignCalendar', {'code': 0, 'data': {'signDays': [], 'continuousDays': 3}}),
    ('activity/join', {'code': 0, 'data': {'mileage': 50}}),
])
try:
    ok, msg = M.run_account('tk', 1)
finally:
    M.requests.Session = o
chk('签到成功', ok, msg.replace('\n', ' / '))
chk('显示连续天数', '连续3天' in msg, msg.replace('\n', ' / '))
chk('显示里程', '里程+50' in msg, msg.replace('\n', ' / '))

# 今天已签 -> 提前返回
o = mock_mod([
    ('getSignCalendar', {'code': 0, 'data': {
        'signDays': [{'signDate': TODAY}], 'continuousDays': 4}}),
])
try:
    ok, msg = M.run_account('tk', 1)
finally:
    M.requests.Session = o
chk('今日已签提前返回', ok and '已签到' in msg, msg.replace('\n', ' / '))
chk('已签不再请求签到接口', '签到: 成功' not in msg and '签到: 失败' not in msg,
    msg.replace('\n', ' / '))

# token 失效
o = mock_mod([('getSignCalendar', {'code': 401, 'message': '登录已失效'})])
try:
    ok, msg = M.run_account('tk', 1)
finally:
    M.requests.Session = o
chk('token 失效判失败', not ok, msg)
chk('提示重新抓包', '重新抓包' in msg, msg)

# 签到接口返回已签
o = mock_mod([
    ('getSignCalendar', {'code': 0, 'data': {'signDays': []}}),
    ('activity/join', {'code': 500, 'message': '今日已签到'}),
])
try:
    ok, msg = M.run_account('tk', 1)
finally:
    M.requests.Session = o
chk('签到接口已签不判失败', ok and '今日已签到' in msg, msg.replace('\n', ' / '))

print('== 主流程 ==')
os.environ['CSAIR_ACCOUNTS'] = ''
chk('无配置返回 0', M.main() == 0)

os.environ['CSAIR_ACCOUNTS'] = 'tk'
o_run = M.run_account
M.run_account = lambda t, i: (True, 'ok')
chk('全成功返回 0', M.main() == 0)
M.run_account = lambda t, i: (False, 'bad')
chk('有失败返回 1', M.main() == 1)
M.run_account = o_run
os.environ.pop('CSAIR_ACCOUNTS', None)

sys.exit(summary())
