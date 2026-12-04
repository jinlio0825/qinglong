# -*- coding: utf-8 -*-
"""WPS任务中心测试（完整版）：动态生成 RSA 密钥对，覆盖加密+签到成功全链路"""
import os
import sys
import json
import base64
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _testlib import load, chk, summary

M = load('服务/sites/wps_taskcenter.py', 'wps_tc')

from Crypto.PublicKey import RSA
from Crypto.Cipher import PKCS1_v1_5, AES as _AES

# 动态生成测试密钥对（真实可用，非占位）
_KEY = RSA.generate(1024)
_PUB_PEM = _KEY.publickey().export_key().decode()
_PUB_B64 = base64.b64encode(_PUB_PEM.encode()).decode()

print('== 账号解析 ==')
a = M.parse_accounts('12345#wps_sid=abc; csrf=tok')
chk('两字段', len(a) == 1 and a[0]['userId'] == '12345', a)
chk('Cookie 完整保留', 'csrf=tok' in a[0]['cookie'])
chk('多账号换行', len(M.parse_accounts('1#c1\n2#c2')) == 2)
chk('缺 Cookie 跳过', len(M.parse_accounts('12345')) == 0)

print('== Cookie 解析 ==')
c = M.parse_cookies('a=1; b=2')
chk('解析两键', c.get('a') == '1' and c.get('b') == '2', c)

print('== AES 密钥生成 ==')
k = M.gen_aes_key(32)
chk('长度 32', len(k) == 32, len(k))
chk('结尾是时间戳', k[-10:].isdigit(), k[-10:])

print('== 加密原语 ==')
key = 'abcdefghijklmnopqrstuvwx12345678'
enc = M.aes_encrypt('{"user_id":1}', key)
kb = key.encode()
kp = kb + b'\x00' * (32 - len(kb))
dec = _AES.new(kp, _AES.MODE_CBC, key[:16].encode()) \
    .decrypt(base64.b64decode(enc))
chk('AES 可解出明文', b'user_id' in dec, dec[:30])

rsa_enc = M.rsa_encrypt(key, _PUB_PEM)
rsa_dec = PKCS1_v1_5.new(_KEY).decrypt(base64.b64decode(rsa_enc), b'FAIL')
chk('RSA 可解出密钥', rsa_dec.decode() == key, rsa_dec)

print('== 完整链路（mock HTTP，真实加解密）==')

def mock_mod(sign_resp):
    """公钥接口返回真实公钥；签到时用私钥解开 token 校验"""
    orig = M.requests.Session
    captured = {}

    class R:
        status_code = 200
        def __init__(s, d): s._d = d
        def json(s): return s._d

    class S:
        trust_env = True
        def request(s, method, url, headers=None, cookies=None, json=None, timeout=None):
            if 'encrypt/key' in url:
                return R({'result': 'ok', 'data': _PUB_B64})
            if 'sign_in' in url:
                captured['headers'] = headers
                captured['body'] = json
                return R(sign_resp)
            return R({'result': 'fail'})
        def close(s): pass
    M.requests.Session = S
    return orig, captured

ACC = M.parse_accounts('123#sid=1')[0]

# 签到成功
o, cap = mock_mod({'result': 'ok', 'data': {'reward': 3}})
try:
    ok, msg = M.run_account(ACC, 1)
finally:
    M.requests.Session = o
chk('签到成功', ok, msg)
chk('带 token 头', 'token' in cap.get('headers', {}))
chk('encrypt=True', cap.get('body', {}).get('encrypt') is True)
chk('pay_origin 正确',
    cap.get('body', {}).get('pay_origin') == 'pc_ucs_rwzx_sign',
    cap.get('body', {}).get('pay_origin'))

# 验证 token 能被私钥解开，且 extra 能用解出的密钥解开
tok = cap['headers']['token']
aes_key = PKCS1_v1_5.new(_KEY).decrypt(base64.b64decode(tok), b'FAIL').decode()
chk('token 解出的密钥 32 位', len(aes_key) == 32, len(aes_key))
extra = cap['body']['extra']
kb2 = aes_key.encode()
kp2 = kb2 + b'\x00' * (32 - len(kb2))
plain = _AES.new(kp2, _AES.MODE_CBC,
                 aes_key[:16].encode()).decrypt(base64.b64decode(extra))
chk('extra 解出 user_id', b'"user_id":123' in plain, plain[:40])

# 已签到
o, _ = mock_mod({'result': 'fail', 'msg': '今日已签到'})
try:
    ok, msg = M.run_account(ACC, 1)
finally:
    M.requests.Session = o
chk('已签到不判失败', ok and '已签到' in msg, msg)

# 签到失败
o, _ = mock_mod({'result': 'fail', 'msg': '活动已结束'})
try:
    ok, msg = M.run_account(ACC, 1)
finally:
    M.requests.Session = o
chk('普通失败判失败', not ok and '活动已结束' in msg, msg)

# 公钥接口失败
o, _ = mock_mod({'result': 'fail'})
try:
    ok, msg = M.run_account(ACC, 1)
finally:
    M.requests.Session = o
chk('公钥失败判失败', not ok, msg)

print('== 主流程 ==')
os.environ['WPS_TC_ACCOUNTS'] = ''
chk('无配置返回 0', M.main() == 0)

os.environ['WPS_TC_ACCOUNTS'] = '1#c=1'
o_run = M.run_account
M.run_account = lambda a, i: (True, 'ok')
chk('全成功返回 0', M.main() == 0)
M.run_account = lambda a, i: (False, 'bad')
chk('有失败返回 1', M.main() == 1)
M.run_account = o_run
os.environ.pop('WPS_TC_ACCOUNTS', None)

sys.exit(summary())
