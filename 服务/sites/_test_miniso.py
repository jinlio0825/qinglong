# -*- coding: utf-8 -*-
"""名创优品测试：重点验证 AES-128-CBC 加密与两套签名"""
import os
import sys
import json
import hashlib
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _testlib import load, chk, summary

M = load('服务/sites/miniso.py', 'miniso')

print('== 依赖 ==')
try:
    from Crypto.Cipher import AES
    chk('pycryptodome 可用', True)
except ImportError:
    chk('pycryptodome 可用', False, '需 pip install pycryptodome')

print('== 账号解析 ==')
a = M.parse_accounts('10.0.0.1:8088@user1')
chk('单账号', len(a) == 1 and a[0].endpoint == '10.0.0.1:8088'
    and a[0].ref == 'user1', a)
chk('两个换行', len(M.parse_accounts('h1@r1\nh2@r2')) == 2)
chk('缺 @ 跳过', len(M.parse_accounts('nosep')) == 0)

print('== 签名 ==')
chk('md5 大写', M.md5_upper('abc') == hashlib.md5(b'abc').hexdigest().upper())
chk('长度 32', len(M.md5_upper('x')) == 32)

lh = M.login_headers()
chk('登录签名可复现',
    lh['signature'] == M.md5_upper('%s%s#%s' % (M.SIGN_PREFIX, lh['time'], lh['nonce'])),
    lh['signature'])
chk('登录含 tenant-code', lh['tenant-code'] == 'MINISO')

auth = {'skey': 'SK', 'openid': 'OP', 'unionid': 'UN', 'uid': 'UI', 'storeId': 'Z6XV'}
bh = M.biz_headers(auth, '/api/test')
chk('业务签名可复现',
    bh['signature'] == M.md5_upper('/api/test' + bh['time'] + bh['nonce']),
    bh['signature'])
chk('业务带 skey', bh['content-skey'] == 'SK')
chk('业务带 store', bh['x-mi-store-id'] == 'Z6XV')

print('== 登录加密 ==')
enc = M.encrypt_login('{"code":"abc"}')
chk('加密为十六进制', all(c in '0123456789abcdef' for c in enc), enc[:20])
chk('长度为 16 的倍数', len(enc) % 32 == 0, len(enc))
# 解密验证
from Crypto.Cipher import AES as _AES
key = bytes.fromhex(M.AES_KEY_HEX)
iv = bytes.fromhex(M.AES_IV_HEX)
dec = _AES.new(key, _AES.MODE_CBC, iv).decrypt(bytes.fromhex(enc))
chk('解密可还原', dec.rstrip(b'\x02\x03').startswith(b'{"code"'), dec[:20])

print('== 业务分支（mock）==')

def mock_mod(code_resp, get_map, post_map=None):
    orig = M.requests.Session

    class R:
        status_code = 200
        headers = {}
        def __init__(s, d): s._d = d
        def json(s): return s._d

    class S:
        trust_env = True
        def post(s, url, data=None, json=None, headers=None, timeout=None):
            import json as _json
            if 'getCode' in url or '/wx/code' in url:
                # code_resp 为 {'code': '...'} 时返回成功，否则视为取码失败
                return R(code_resp if isinstance(code_resp, dict)
                         and isinstance(code_resp.get('code'), str)
                         else {'err': 1})
            if 'wechat/login' in url:
                for sub, d in (post_map or {}).items():
                    if sub in url:
                        return R(d)
                return R(LOGIN_OK)
            for sub, d in (post_map or {}).items():
                if sub in url:
                    return R(d)
            return R({'code': 500, 'message': 'no mock'})
        def get(s, url, headers=None, timeout=None):
            for sub, d in get_map.items():
                if sub in url:
                    return R(d)
            return R({'code': 500, 'message': 'no mock'})
        def close(s): pass
    M.requests.Session = S
    return orig

ENTRY = M.parse_accounts('10.0.0.1:8088@u1')[0]
LOGIN_OK = {'code': 200, 'data': {'skey': 'SK', 'openid': 'OP',
                                  'unionid': 'UN', 'uid': 'UI'}}
CODE_RESP = {'code': 'WXCODE123', 'err': 0}

# 未签到 -> 领奖成功
o = mock_mod(
    CODE_RESP,
    {'taskDetail': {'code': 200, 'data': {
        'taskId': 101, 'signInFinishDays': 5, 'todaySignInFinishFlag': 0}}},
    {'award/receive': {'code': 200, 'success': True}})
try:
    ok, msg = M.run_account(ENTRY, 1)
finally:
    M.requests.Session = o
chk('签到成功', ok, msg.replace('\n', ' / '))
chk('显示取码', '取码: 成功' in msg, msg.replace('\n', ' / '))
chk('显示连续天数', '连续 6 天' in msg, msg.replace('\n', ' / '))

# 已签到
o = mock_mod(
    CODE_RESP,
    {'taskDetail': {'code': 200, 'data': {
        'taskId': 101, 'signInFinishDays': 7, 'todaySignInFinishFlag': 1}}})
try:
    ok, msg = M.run_account(ENTRY, 1)
finally:
    M.requests.Session = o
chk('已签到提前返回', ok and '已签到' in msg, msg.replace('\n', ' / '))
chk('显示连续 7 天', '连续 7 天' in msg, msg.replace('\n', ' / '))

# 取码失败（YYB 返回无 code）
o = mock_mod({'err': 1}, {})
try:
    ok, msg = M.run_account(ENTRY, 1)
finally:
    M.requests.Session = o
chk('取码失败判失败', not ok and '取码失败' in msg, msg)

# 登录失败：取码成功，但登录返回错误
o = mock_mod(CODE_RESP, {}, {'wechat/login': {'code': 400, 'message': 'code 无效'}})
try:
    ok, msg = M.run_account(ENTRY, 1)
finally:
    M.requests.Session = o
chk('登录失败判失败', not ok and '登录失败' in msg, msg)

# 任务不存在
o = mock_mod(
    CODE_RESP,
    {'taskDetail': {'code': 200, 'data': {}}})
try:
    ok, msg = M.run_account(ENTRY, 1)
finally:
    M.requests.Session = o
chk('任务不存在提示', not ok and 'activityId' in msg, msg)

# 领奖返回已领
o = mock_mod(
    CODE_RESP,
    {'taskDetail': {'code': 200, 'data': {
        'taskId': 1, 'signInFinishDays': 2, 'todaySignInFinishFlag': 0}}},
    {'award/receive': {'code': 200, 'success': False, 'message': '今日已签到'}})
try:
    ok, msg = M.run_account(ENTRY, 1)
finally:
    M.requests.Session = o
chk('已领取不判失败', ok and '已签到' in msg, msg.replace('\n', ' / '))

print('== 主流程 ==')
os.environ['MINISO_ACCOUNTS'] = ''
chk('无配置返回 0', M.main() == 0)

os.environ['MINISO_ACCOUNTS'] = 'h@r'
o_run = M.run_account
M.run_account = lambda e, i: (True, 'ok')
chk('全成功返回 0', M.main() == 0)
M.run_account = lambda e, i: (False, 'bad')
chk('有失败返回 1', M.main() == 1)
M.run_account = o_run
os.environ.pop('MINISO_ACCOUNTS', None)

sys.exit(summary())
