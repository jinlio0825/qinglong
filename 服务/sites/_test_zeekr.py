# -*- coding: utf-8 -*-
"""极氪测试：重点验证签名与步数编码"""
import os
import sys
import base64
import hashlib
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _testlib import load, chk, summary

M = load('服务/sites/zeekr.py', 'zeekr')

print('== 账号解析 ==')
a = M.parse_accounts('tok')
chk('只有 token', len(a) == 1 and a[0]['token'] == 'tok', a)
a2 = M.parse_accounts('tok#dev1')
chk('带 deviceId', a2[0]['deviceId'] == 'dev1', a2)
chk('& 分隔', len(M.parse_accounts('t1&t2')) == 2)
chk('空行跳过', len(M.parse_accounts('t1\n\nt2')) == 2)

print('== 签名算法 ==')
h = M.build_headers({'token': 'tk', 'deviceId': 'dv'})
chk('含 x_ca_sign', len(h['x_ca_sign']) == 40, h['x_ca_sign'])
# 独立复算验证
ts = h['x_ca_timestamp']
nonce = h['x_ca_nonce']
expect = hashlib.sha1(''.join(sorted([M.SECRET, nonce, ts])).encode()).hexdigest()
chk('签名可复现', h['x_ca_sign'] == expect, (h['x_ca_sign'], expect))
chk('nonce 长度 15', len(nonce) == 15, nonce)
chk('device_id 已带', h['device_id'] == 'dv')
chk('Authorization 正确', h['Authorization'] == 'tk')
chk('两次签名不同', M.build_headers({'token': 'tk'})['x_ca_sign'] != h['x_ca_sign'])

print('== 步数编码 ==')
enc = M.encode_step_secret(12000, 6)
chk('编码非空', bool(enc))
# 独立解码 6 层
dec = enc
for _ in range(6):
    dec = base64.b64decode(dec).decode()
chk('解码回原值', dec == '12000_salt', dec)
chk('层数可配置', M.encode_step_secret(100, 1) != M.encode_step_secret(100, 2))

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
            return R({'code': '000000', 'data': {}})
        def close(s): pass
    M.requests.Session = S
    return orig

ACC = {'token': 'tk', 'deviceId': 'dv'}

# 全成功
o = mock_mod([
    ('zgreen/center', {'code': '000000', 'data': {'signInZgreenInfo': [
        {'taskName': '每日签到', 'taskStatus': False},
        {'taskName': '连续签到3天', 'taskStatus': True},
    ]}}),
    ('initDayWalkData', {'code': '000000'}),
    ('getUncollectedBallsPageNew', {'code': '000000', 'data': {
        'records': [{'id': 'b1'}, {'id': 'b2'}]}}),
    ('collectedAllEnergy', {'code': '000000'}),
    ('collectIntegralZeekrBalls', {'code': '000000'}),
])
try:
    ok, msg = M.run_account(ACC, 1)
finally:
    M.requests.Session = o
chk('全成功', ok, msg.replace('\n', ' / '))
chk('签到成功', '签到: 成功' in msg, msg.replace('\n', ' / '))
chk('显示连续签到', '连续签到3天' in msg, msg.replace('\n', ' / '))
chk('步数已上报', '已上报 12000 步' in msg, msg.replace('\n', ' / '))
chk('能量球 2/2', '领取 2/2' in msg, msg.replace('\n', ' / '))
chk('积分已请求', '积分: 已请求' in msg, msg.replace('\n', ' / '))

# 已签到
o = mock_mod([
    ('zgreen/center', {'code': '000000', 'data': {'signInZgreenInfo': [
        {'taskName': '每日签到', 'taskStatus': True}]}}),
])
try:
    ok, msg = M.run_account(ACC, 1)
finally:
    M.requests.Session = o
chk('已签到识别', ok and '今日已签到' in msg, msg.replace('\n', ' / '))

# 认证失败
o = mock_mod([('zgreen/center', {'code': '000009', 'msg': '认证失败'})])
try:
    ok, msg = M.run_account(ACC, 1)
finally:
    M.requests.Session = o
chk('认证失败判失败', not ok, msg)
chk('提示 token 过期', '过期' in msg, msg)

# 签到失败非认证
o = mock_mod([('zgreen/center', {'code': '100001', 'msg': '活动未开始'})])
try:
    ok, msg = M.run_account(ACC, 1)
finally:
    M.requests.Session = o
chk('普通失败判失败', not ok and '活动未开始' in msg, msg)

# 无能量球
o = mock_mod([
    ('zgreen/center', {'code': '000000', 'data': {'signInZgreenInfo': []}}),
    ('getUncollectedBallsPageNew', {'code': '000000', 'data': {'records': []}}),
])
try:
    ok, msg = M.run_account(ACC, 1)
finally:
    M.requests.Session = o
chk('无能量球不报错', ok and '能量球' not in msg, msg.replace('\n', ' / '))

print('== 主流程 ==')
os.environ['ZEEKR_ACCOUNTS'] = ''
chk('无配置返回 0', M.main() == 0)

os.environ['ZEEKR_ACCOUNTS'] = 'tk'
o_run = M.run_account
M.run_account = lambda a, i: (True, 'ok')
chk('全成功返回 0', M.main() == 0)
M.run_account = lambda a, i: (False, 'bad')
chk('有失败返回 1', M.main() == 1)
M.run_account = o_run
os.environ.pop('ZEEKR_ACCOUNTS', None)

sys.exit(summary())
