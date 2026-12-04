# -*- coding: utf-8 -*-
"""龙湖天街测试"""
import os
import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _testlib import load, chk, summary

M = load('服务/sites/longfor.py', 'longfor')

print('== 账号解析 ==')
chk('单 token', len(M.parse_accounts('tk1')) == 1)
chk('& 分隔', len(M.parse_accounts('t1&t2')) == 2)
chk('空行跳过', len(M.parse_accounts('t1\n\n')) == 1)

print('== headers ==')
h = M.headers_of('TK')
chk('UserToken 正确', h['X-LF-UserToken'] == 'TK')
chk('Api-Key 正确', h['X-Gaia-Api-Key'] == M.API_KEY)
chk('Bu-Code 正确', h['X-LF-Bu-Code'] == 'C20400')
chk('Channel 正确', h['X-LF-Channel'] == 'C2')
chk('不含 token 时无 UserToken',
    'X-LF-UserToken' not in M.headers_of('TK', use_token=False))

print('== 业务分支（mock）==')

def mock_mod(handlers):
    orig = M.requests.Session

    class R:
        status_code = 200
        def __init__(s, d): s._d = d
        def json(s): return s._d

    class S:
        trust_env = True
        def request(s, method, url, headers=None, json=None, **kw):
            for sub, d in handlers:
                if sub in url:
                    return R(d)
            return R({'code': '9999', 'msg': 'no mock'})
        def close(s): pass
    M.requests.Session = S
    return orig

# 全成功
o = mock_mod([
    ('user/info', {'code': '0000', 'data': {'nickName': '龙民'}}),
    ('signature/clock', {'code': '0000', 'data': {
        'is_popup': 1, 'reward_info': [{'reward_num': 5}]}}),
    ('lottery/sign', {'code': '0000'}),
    ('lottery/luck', {'code': '0000', 'data': {
        'reward_info': [{'reward_name': '10元券'}]}}),
])
try:
    ok, msg = M.run_account('tk', 1)
finally:
    M.requests.Session = o
chk('全成功', ok, msg.replace('\n', ' / '))
chk('显示昵称', '龙民' in msg, msg.replace('\n', ' / '))
chk('签到成长值', '成长值+5' in msg, msg.replace('\n', ' / '))
chk('领到抽奖机会', '抽奖机会: 已领取' in msg, msg.replace('\n', ' / '))
chk('抽奖中奖', '10元券' in msg, msg.replace('\n', ' / '))

# 已签到
o = mock_mod([
    ('user/info', {'code': '0000', 'data': {}}),
    ('signature/clock', {'code': '0000', 'data': {'is_popup': 0}}),
    ('lottery/sign', {'code': '0000'}),
    ('lottery/luck', {'code': '1001', 'msg': '次数已用完'}),
])
try:
    ok, msg = M.run_account('tk', 1)
finally:
    M.requests.Session = o
chk('已签到识别', ok and '今日已签到' in msg, msg.replace('\n', ' / '))
chk('无抽奖次数不报错', '抽奖:' in msg, msg.replace('\n', ' / '))

# token 失效
o = mock_mod([('user/info', {'code': '401', 'msg': 'token 已失效'})])
try:
    ok, msg = M.run_account('tk', 1)
finally:
    M.requests.Session = o
chk('token 失效判失败', not ok, msg)
chk('提示重新抓包', '重新抓包' in msg, msg)

# 签到失败
o = mock_mod([
    ('user/info', {'code': '0000', 'data': {}}),
    ('signature/clock', {'code': '5000', 'msg': '活动不存在'}),
    ('lottery/sign', {'code': '0000'}),
    ('lottery/luck', {'code': '0000', 'data': {}}),
])
try:
    ok, msg = M.run_account('tk', 1)
finally:
    M.requests.Session = o
chk('签到失败判失败', not ok and '活动不存在' in msg, msg.replace('\n', ' / '))

print('== 主流程 ==')
os.environ['LONGHU_ACCOUNTS'] = ''
chk('无配置返回 0', M.main() == 0)

os.environ['LONGHU_ACCOUNTS'] = 'tk'
o_run = M.run_account
M.run_account = lambda t, i: (True, 'ok')
chk('全成功返回 0', M.main() == 0)
M.run_account = lambda t, i: (False, 'bad')
chk('有失败返回 1', M.main() == 1)
M.run_account = o_run
os.environ.pop('LONGHU_ACCOUNTS', None)

sys.exit(summary())
