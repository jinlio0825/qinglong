# -*- coding: utf-8 -*-
"""林里测试：重点验证 AES-GCM 加解密与流程分支"""
import os
import sys
import json
import base64
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _testlib import load, chk, summary

M = load('服务/sites/linli.py', 'linli')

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
chk('多个换行', len(M.parse_accounts('h1@r1\nh2@r2')) == 2)
chk('缺 @ 跳过', len(M.parse_accounts('nosep')) == 0)
chk('缺 ref 跳过', len(M.parse_accounts('host@')) == 0)

print('== 密钥与加解密 ==')
k = M.qm_key()
chk('密钥 32 字节', len(k) == 32, len(k))
iv = b'0123456789ab'
enc = M.gcm_encrypt('{"a":1}', iv)
chk('加密非空', bool(enc))
dec = M.gcm_decrypt(enc, iv)
chk('解密回原文', dec == '{"a":1}', dec)

print('== headers ==')
h = M.qm_headers('123', 'tok')
chk('store-id 正确', h['store-id'] == '123')
chk('Qm-User-Token 正确', h['Qm-User-Token'] == 'tok')
chk('Qm-From-Type 正确', h['Qm-From-Type'] == 'catering')

print('== 业务分支（mock）==')

def mock_mod(code_resp, decrypted_map):
    """decrypted_map: {url_substr: 明文JSON字符串}

    按真实协议模拟：请求体 {"payload": ...}，响应体 {"payload": ...}，
    并返回 QM-Encrypt-Meta 响应头（含加密用的 iv）。
    """
    orig = M.requests.Session

    class R:
        status_code = 200
        headers = {}
        def __init__(s, d, hdrs=None):
            s._d = d
            s.headers = hdrs or {}
        def json(s): return s._d

    class S:
        trust_env = True
        def post(s, url, json=None, headers=None, timeout=None):
            import json as _json
            if 'getCode' in url or '/wx/code' in url:
                return R(code_resp)

            for sub, plain in decrypted_map.items():
                if sub in url:
                    iv = os.urandom(12)
                    meta = base64.b64encode(_json.dumps({
                        'version': '1.0.0',
                        'timestamp': 1,
                        'iv': base64.b64encode(iv).decode(),
                    }).encode()).decode()
                    return R({'payload': M.gcm_encrypt(plain, iv)},
                             {'qm-encrypt-meta': meta})
            # 未配置的接口返回明文失败
            return R({'status': False, 'message': 'no mock'})
        def close(s): pass
    M.requests.Session = S
    return orig

ENTRY = M.parse_accounts('10.0.0.1:8088@u1')[0]

o = mock_mod(
    {'code': 'wxcode123'},
    {
        'mini-app-login': json.dumps({'token': 'TOKEN-ABC'}),
        'userSignStatistics': json.dumps({'status': True, 'data': {'signStatus': 0}}),
        'takePartInSign': json.dumps({'status': True, 'message': '签到成功'}),
    })
try:
    ok, msg = M.run_account(ENTRY, '123', '456', 1)
finally:
    M.requests.Session = o
chk('全流程成功', ok, msg.replace('\n', ' / '))
chk('取码成功', '取码: 成功' in msg, msg.replace('\n', ' / '))
chk('登录成功', '登录: 成功' in msg, msg.replace('\n', ' / '))
chk('签到成功', '签到: 成功' in msg, msg.replace('\n', ' / '))

# 已签到
o = mock_mod(
    {'code': 'wxcode'},
    {
        'mini-app-login': json.dumps({'token': 'TK'}),
        'userSignStatistics': json.dumps({'status': True, 'data': {
            'signStatus': 1, 'signDays': 9}}),
    })
try:
    ok, msg = M.run_account(ENTRY, '1', '2', 1)
finally:
    M.requests.Session = o
chk('已签到提前返回', ok and '已签到' in msg, msg.replace('\n', ' / '))
chk('显示连续天数', '9 天' in msg, msg.replace('\n', ' / '))

# 取码失败
o = mock_mod({}, {})
try:
    ok, msg = M.run_account(ENTRY, '1', '2', 1)
finally:
    M.requests.Session = o
chk('取码失败判失败', not ok and '取码失败' in msg, msg)

# 登录无 token
o = mock_mod({'code': 'wxcode'},
             {'mini-app-login': json.dumps({'token': ''})})
try:
    ok, msg = M.run_account(ENTRY, '1', '2', 1)
finally:
    M.requests.Session = o
chk('登录无 token 报错', not ok and '未返回 token' in msg, msg)

print('== 主流程 ==')
os.environ['LINLI_ACCOUNTS'] = ''
chk('无配置返回 0', M.main() == 0)

os.environ['LINLI_ACCOUNTS'] = 'h@r'
os.environ.pop('LINLI_STORE_ID', None)
os.environ.pop('LINLI_ACTIVITY_ID', None)
chk('缺业务参数返回 1', M.main() == 1)

os.environ['LINLI_STORE_ID'] = '1'
os.environ['LINLI_ACTIVITY_ID'] = '2'
o_run = M.run_account
M.run_account = lambda e, s, a, i: (True, 'ok')
chk('全成功返回 0', M.main() == 0)
M.run_account = lambda e, s, a, i: (False, 'bad')
chk('有失败返回 1', M.main() == 1)
M.run_account = o_run
for k in ('LINLI_ACCOUNTS', 'LINLI_STORE_ID', 'LINLI_ACTIVITY_ID'):
    os.environ.pop(k, None)

sys.exit(summary())
