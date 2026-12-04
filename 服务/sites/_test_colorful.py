# -*- coding: utf-8 -*-
"""七彩虹测试"""
import os
import sys
import json
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _testlib import load, chk, summary

M = load('服务/sites/colorful.py', 'colorful')

print('== 凭据解析 ==')
good = json.dumps({'OpenId': 'o1', 'Iv': 'i1', 'EncryptedData': 'e1'})
a = M.parse_accounts(good)
chk('单条 JSON', len(a) == 1 and a[0]['OpenId'] == 'o1', a)
chk('多条 JSON', len(M.parse_accounts(good + '\n' + good)) == 2)
chk('非法 JSON 跳过', len(M.parse_accounts('{bad json')) == 0)
chk('缺 EncryptedData 跳过', len(M.parse_accounts('{"OpenId":"o"}')) == 0)
chk('空行跳过', len(M.parse_accounts(good + '\n\n')) == 1)

print('== 状态判定 ==')
chk('code=0', M.is_ok({'code': 0}))
chk('Code=200', M.is_ok({'Code': 200}))
chk('有 Data 无 Message', M.is_ok({'Data': {'x': 1}}))
chk('有 Message 不算成功', not M.is_ok({'Data': {}, 'Message': 'err'}))
chk('success=True', M.is_ok({'success': True}))

print('== dig 安全取值 ==')
chk('正常路径', M.dig({'a': {'b': 1}}, 'a', 'b') == 1)
chk('缺失返回默认', M.dig({'a': {}}, 'a', 'x', default=9) == 9)
chk('中途 None 不崩', M.dig({'a': None}, 'a', 'b', default=7) == 7)
chk('非 dict 不崩', M.dig('str', 'a', default=3) == 3)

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
            return R({'code': 0, 'Data': {}})
        def close(s): pass
    M.requests.Session = S
    return orig

CRED = {'OpenId': 'o1', 'Iv': 'i1', 'EncryptedData': 'e1'}

# 全成功
o = mock_mod([
    ('DecryptPhoneNumber', {'Code': 0, 'Data': {'Token': 'tk123456789',
                                                'RefreshToken': 'rf123456789'}}),
    ('RefreshLoginTime', {'Code': 0}),
    ('GetUserInfo', {'Code': 0, 'Data': {'NickName': '彩虹', 'Integral': 500}}),
    ('IsSign', {'Code': 0, 'Data': False}),
    ('SignDays', {'Code': 0, 'Data': {'SignDays': 7}}),
    ('User/Sign', {'Code': 0, 'Data': 10}),
])
try:
    ok, msg = M.run_account(CRED, 1)
finally:
    M.requests.Session = o
chk('全成功', ok, msg.replace('\n', ' / '))
chk('登录成功', '登录: 成功' in msg, msg.replace('\n', ' / '))
chk('显示昵称', '彩虹' in msg, msg.replace('\n', ' / '))
chk('显示积分', '500' in msg, msg.replace('\n', ' / '))
chk('签到加分', '+10' in msg, msg.replace('\n', ' / '))
chk('显示天数', '7 天' in msg, msg.replace('\n', ' / '))

# 已签到（Data=True）
o = mock_mod([
    ('DecryptPhoneNumber', {'Code': 0, 'Data': {'Token': 'tk'}}),
    ('RefreshLoginTime', {'Code': 0}),
    ('GetUserInfo', {'Code': 0, 'Data': {}}),
    ('IsSign', {'Code': 0, 'Data': True}),
])
try:
    ok, msg = M.run_account(CRED, 1)
finally:
    M.requests.Session = o
chk('已签到提前返回', ok and '已签到' in msg, msg.replace('\n', ' / '))
chk('已签不再调 Sign', '签到: ' not in msg.replace('今日状态: 已签到', ''),
    msg.replace('\n', ' / '))

# Token 换取失败
o = mock_mod([('DecryptPhoneNumber', {'Code': 400, 'Message': '加密体已失效'})])
try:
    ok, msg = M.run_account(CRED, 1)
finally:
    M.requests.Session = o
chk('换取失败判失败', not ok, msg)
chk('提示重新抓包', '重新抓包' in msg, msg)

# 签到返回已签
o = mock_mod([
    ('DecryptPhoneNumber', {'Code': 0, 'Data': {'Token': 'tk'}}),
    ('IsSign', {'Code': 0, 'Data': False}),
    ('User/Sign', {'Code': 400, 'Message': '今日已签到'}),
])
try:
    ok, msg = M.run_account(CRED, 1)
finally:
    M.requests.Session = o
chk('签到接口已签不判失败', ok and '已签到' in msg, msg.replace('\n', ' / '))

print('== 主流程 ==')
os.environ['COLORFUL_ACCOUNTS'] = ''
chk('无配置返回 0', M.main() == 0)

os.environ['COLORFUL_ACCOUNTS'] = good
o_run = M.run_account
M.run_account = lambda c, i: (True, 'ok')
chk('全成功返回 0', M.main() == 0)
M.run_account = lambda c, i: (False, 'bad')
chk('有失败返回 1', M.main() == 1)
M.run_account = o_run
os.environ.pop('COLORFUL_ACCOUNTS', None)

sys.exit(summary())
