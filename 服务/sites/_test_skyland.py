# -*- coding: utf-8 -*-
"""森空岛测试：重点验证 HMAC-SHA256+MD5 双层签名"""
import os
import sys
import json
import hmac
import hashlib
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _testlib import load, chk, summary

M = load('服务/sites/skyland.py', 'skyland')

print('== 账号解析 ==')
a = M.parse_accounts('tok#did')
chk('两字段', len(a) == 1 and a[0]['token'] == 'tok' and a[0]['dId'] == 'did', a)
chk('多账号换行', len(M.parse_accounts('t1#d1\nt2#d2')) == 2)
chk('缺 dId 跳过', len(M.parse_accounts('onlytoken')) == 0)

print('== 签名算法 ==')
sign, ca = M.make_sign('/api/v1/test', '', 'TOKEN', 'DID')
chk('sign 长 32', len(sign) == 32, sign)
chk('header_ca 字段齐全',
    set(ca.keys()) == {'platform', 'timestamp', 'dId', 'vName'}, ca)
chk('platform=3', ca['platform'] == '3')
chk('dId 正确', ca['dId'] == 'DID')

# 独立复算
ts = ca['timestamp']
header_str = json.dumps(ca, separators=(',', ':'))
raw = '/api/v1/test' + '' + ts + header_str
expect_h = hmac.new(b'TOKEN', raw.encode(), hashlib.sha256).hexdigest()
expect = hashlib.md5(expect_h.encode()).hexdigest()
chk('签名可复现', sign == expect, (sign, expect))

print('== 签名字段随 method 变化 ==')
h_get = M.sign_headers('https://x.com/api/a?b=1', 'get', None, 'T', 'D', 'C')
chk('GET 带 cred', h_get['cred'] == 'C')
chk('GET 有 sign', len(h_get['sign']) == 32)
h_post = M.sign_headers('https://x.com/api/a', 'post', {'k': 'v'}, 'T', 'D', 'C')
chk('POST 带 sign', len(h_post['sign']) == 32)
chk('GET/POST 签名不同', h_get['sign'] != h_post['sign'])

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
            return R({'code': 1, 'message': 'no mock'})
        def close(s): pass
    M.requests.Session = S
    return orig

ACC = M.parse_accounts('tok#did')[0]

# 全成功
o = mock_mod([
    ('oauth2/v2/grant', {'status': 0, 'data': {'code': 'GRANT'}}),
    ('generate_cred_by_code', {'code': 0, 'data': {'cred': 'CRED', 'token': 'TK'}}),
    ('player/binding', {'code': 0, 'data': {'list': [
        {'appCode': 'arknights', 'appName': '明日方舟',
         'bindingList': [{'uid': 'u1', 'gameId': 1, 'nickName': '博士',
                          'channelName': '官服'}]},
    ]}}),
    ('game/attendance', {'code': 0, 'data': {'awards': [
        {'resource': {'name': '合成玉'}, 'count': 100}]}}),
    ('endfield/attendance', {'code': 1}),
])
try:
    ok, msg = M.run_account(ACC, 1)
finally:
    M.requests.Session = o
chk('全成功', ok, msg.replace('\n', ' / '))
chk('登录成功', '登录: 成功' in msg, msg.replace('\n', ' / '))
chk('角色数 1', '角色: 1 个' in msg, msg.replace('\n', ' / '))
chk('签到成功', '1 成功' in msg, msg.replace('\n', ' / '))
chk('显示奖励', '合成玉x100' in msg, msg.replace('\n', ' / '))
chk('显示角色名', '博士' in msg, msg.replace('\n', ' / '))

# token 失效
o = mock_mod([('oauth2/v2/grant', {'status': 1, 'msg': 'token 无效'})])
try:
    ok, msg = M.run_account(ACC, 1)
finally:
    M.requests.Session = o
chk('token 失效判失败', not ok and '失效' in msg, msg)

# 无绑定角色
o = mock_mod([
    ('oauth2/v2/grant', {'status': 0, 'data': {'code': 'G'}}),
    ('generate_cred_by_code', {'code': 0, 'data': {'cred': 'C'}}),
    ('player/binding', {'code': 0, 'data': {'list': []}}),
])
try:
    ok, msg = M.run_account(ACC, 1)
finally:
    M.requests.Session = o
chk('无角色明确提示', not ok and '绑定' in msg, msg)

# 未登录
o = mock_mod([
    ('oauth2/v2/grant', {'status': 0, 'data': {'code': 'G'}}),
    ('generate_cred_by_code', {'code': 0, 'data': {'cred': 'C'}}),
    ('player/binding', {'code': 1, 'message': '用户未登录'}),
])
try:
    ok, msg = M.run_account(ACC, 1)
finally:
    M.requests.Session = o
chk('未登录判失败', not ok and '失效' in msg, msg)

# 已签到
o = mock_mod([
    ('oauth2/v2/grant', {'status': 0, 'data': {'code': 'G'}}),
    ('generate_cred_by_code', {'code': 0, 'data': {'cred': 'C'}}),
    ('player/binding', {'code': 0, 'data': {'list': [
        {'appName': '明日方舟', 'bindingList': [{'uid': 'u1', 'gameId': 1}]}]}}),
    ('game/attendance', {'code': 1, 'message': '今日已签到'}),
])
try:
    ok, msg = M.run_account(ACC, 1)
finally:
    M.requests.Session = o
chk('已签到算成功', ok and '已签' in msg, msg.replace('\n', ' / '))

print('== 主流程 ==')
os.environ['SKLAND_ACCOUNTS'] = ''
chk('无配置返回 0', M.main() == 0)

os.environ['SKLAND_ACCOUNTS'] = 't#d'
o_run = M.run_account
M.run_account = lambda a, i: (True, 'ok')
chk('全成功返回 0', M.main() == 0)
M.run_account = lambda a, i: (False, 'bad')
chk('有失败返回 1', M.main() == 1)
M.run_account = o_run
os.environ.pop('SKLAND_ACCOUNTS', None)

sys.exit(summary())
