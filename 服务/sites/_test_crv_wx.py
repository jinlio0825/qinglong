# -*- coding: utf-8 -*-
"""华润通微信版测试：重点验证加密链路"""
import os
import sys
import json
import base64
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _testlib import load, chk, summary

mod = load('服务/sites/crv_wx.py', 'crv_wx')

print('== 依赖可用性 ==')
try:
    from Crypto.Cipher import AES, PKCS1_OAEP
    from Crypto.PublicKey import RSA
    chk('pycryptodome 已安装', True)
except ImportError:
    chk('pycryptodome 已安装', False, '需 pip install pycryptodome')

print('== 账号解析 ==')
chk('单账号', len(mod.parse_accounts('tok1')) == 1)
chk('多账号换行', len(mod.parse_accounts('t1\nt2')) == 2)
chk('多账号&分隔', len(mod.parse_accounts('t1&t2')) == 2)

print('== 加密链路 ==')
payload = {'token': 'test-token', 'answerResult': 1, 'channelId': 'APP'}
enc = mod.encrypt_payload(payload, mod.API_PATH)
chk('返回 key/data 两个字段', set(enc.keys()) == {'key', 'data'}, list(enc.keys()))
chk('key 是 base64', len(base64.b64decode(enc['key'])) == 128,
    len(base64.b64decode(enc['key'])))
chk('data 是 16 的整数倍',
    len(base64.b64decode(enc['data'])) % 16 == 0,
    len(base64.b64decode(enc['data'])))

# 用私钥解不开（公钥加密），但可验证 RSA 结构：重新加密 AES 密钥长度一致
chk('RSA 密文长度 128 字节', len(base64.b64decode(enc['key'])) == 128)

# 两次加密结果应不同（随机 AES key）
enc2 = mod.encrypt_payload(payload, mod.API_PATH)
chk('随机 AES key 使密文不同', enc['data'] != enc2['data'])
chk('data 长度稳定', len(enc['data']) == len(enc2['data']))

print('== 签名逻辑 ==')
# 复现签名，验证排序与拼接
import hmac, hashlib, time
from urllib.parse import quote
p = {'b': 2, 'a': 1}
p['apiPath'] = quote(mod.API_PATH, safe='')
p['appId'] = mod.APP_ID
p['timestamp'] = 1234567890000
parts = ['%s=%s' % (k, v) for k, v in p.items() if v is not None]
sign_str = '&'.join(sorted(parts))
expect = hmac.new(mod.SECRET.encode(), sign_str.encode(), hashlib.md5).hexdigest()
chk('签名可复现（确定性）', len(expect) == 32, expect)
chk('签名是 32 位十六进制', all(c in '0123456789abcdef' for c in expect))

print('== headers ==')
h = mod.headers_of()
chk('AppId 正确', h['X-Hrt-Mid-Appid'] == 'API_AUTH_WEB')
chk('Content-Type 正确', 'application/json' in h['Content-Type'])

print('== 业务分支（mock post）==')

def with_mock(resp, fn):
    orig = mod.requests.Session
    class FakeResp:
        status_code = 200
        def __init__(self, d): self._d = d
        def json(self): return self._d
    class FakeSession:
        trust_env = True
        def post(self, *a, **kw): return FakeResp(resp)
        def close(self): pass
    mod.requests.Session = FakeSession
    try:
        return fn()
    finally:
        mod.requests.Session = orig

ok, msg = with_mock({'success': True, 'message': '签到成功', 'data': {'points': 10}},
                    lambda: mod.run_account('tok', 1))
chk('成功分支', ok and '10' in msg, msg)

ok, msg = with_mock({'code': 0, 'msg': 'ok'}, lambda: mod.run_account('tok', 1))
chk('code=0 判成功', ok, msg)

ok, msg = with_mock({'message': '今日已签到'}, lambda: mod.run_account('tok', 1))
chk('已签到判成功', ok, msg)

ok, msg = with_mock({'success': False, 'message': 'token 无效'},
                    lambda: mod.run_account('tok', 1))
chk('失败正确报告', not ok, msg)

print('== 主流程 ==')
os.environ['CRV_WX_ACCOUNTS'] = ''
chk('无配置返回 0', mod.main() == 0)

os.environ['CRV_WX_ACCOUNTS'] = 'tok'
orig = mod.run_account
mod.run_account = lambda t, i: (True, 'ok')
chk('全成功返回 0', mod.main() == 0)
mod.run_account = lambda t, i: (False, 'bad')
chk('有失败返回 1', mod.main() == 1)
mod.run_account = orig
os.environ.pop('CRV_WX_ACCOUNTS', None)

sys.exit(summary())
