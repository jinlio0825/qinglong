# -*- coding: utf-8 -*-
"""小黑盒测试：重点验证 Cookie 解析、heybox_id 提取、hkey 依赖分支"""
import os
import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _testlib import load, chk, summary

M = load('服务/sites/xiaoheihe.py', 'xhh')

print('== Cookie 解析 ==')
c = M.parse_cookies('pkey=abc_123; imei=dev1; os_version=14')
chk('pkey', c['pkey'] == 'abc_123', c['pkey'])
chk('imei', c['imei'] == 'dev1')
chk('os_version', c['os_version'] == '14')

print('== heybox_id 提取 ==')
chk('下划线格式', M.heybox_id_from_pkey('abc_12345') == '12345',
    M.heybox_id_from_pkey('abc_12345'))
chk('连字符格式', M.heybox_id_from_pkey('abc-678') == '678')
chk('无分隔返回空', M.heybox_id_from_pkey('plainpkey') == '')
chk('空值返回空', M.heybox_id_from_pkey('') == '')

print('== 账号解析 ==')
chk('有效 Cookie', len(M.parse_accounts('pkey=p_1; imei=i')) == 1)
chk('缺 pkey 跳过', len(M.parse_accounts('imei=i')) == 0)
chk('多条', len(M.parse_accounts('pkey=p_1\npkey=p_2')) == 2)

print('== 业务分支（mock）==')

def mock_mod(hkey_resp=None, sign_resp=None, hkey_err=None):
    orig = M.requests.Session

    class R:
        status_code = 200
        def __init__(s, d): s._d = d
        def json(s): return s._d

    class S:
        trust_env = True
        def __init__(s):
            s.cookies = {}
            s.headers = {}
        def get(s, url, params=None, timeout=None):
            if 'hkey' in url:
                if hkey_err:
                    return R(hkey_err)
                return R(hkey_resp or {})
            if 'sign_v3/sign' in url:
                return R(sign_resp or {})
            return R({'status': 'ok', 'result': {'user': {}}})
        def close(s): pass
    M.requests.Session = S
    return orig

ACC = M.parse_accounts('pkey=abc_12345; imei=DEV1; os_version=14')[0]

# hkey 服务正常 + 签到成功
o = mock_mod(hkey_resp={'status': 'ok', 'result': {
    'hkey': 'ABCD123', '_rnd': '15:ABCD123', 'version': '1.0', 'build': '1'}},
    sign_resp={'status': 'ok', 'result': {'sign_award': '+10 H币'}})
try:
    ok, msg = M.run_account(ACC, 1)
finally:
    M.requests.Session = o
chk('签到成功', ok, msg.replace('\n', ' / '))
chk('显示 heybox_id', 'heybox_id:' in msg, msg.replace('\n', ' / '))
chk('显示奖励', '10 H币' in msg, msg.replace('\n', ' / '))

# hkey 服务失败 -> 明确提示外部依赖
o = mock_mod(hkey_resp={'status': 'fail', 'msg': '服务繁忙'})
try:
    ok, msg = M.run_account(ACC, 1)
finally:
    M.requests.Session = o
chk('hkey 失败判失败', not ok, msg)
chk('提示外部服务', 'hkey 服务' in msg, msg)

# hkey 返回缺字段
o = mock_mod(hkey_resp={'status': 'ok', 'result': {}})
try:
    ok, msg = M.run_account(ACC, 1)
finally:
    M.requests.Session = o
chk('缺签名字段报错', not ok and '缺少签名字段' in msg, msg)

# 已签到
o = mock_mod(hkey_resp={'status': 'ok', 'result': {
    'hkey': 'AB', '_rnd': '15:AB'}},
    sign_resp={'status': 'fail', 'msg': '今日已签到'})
try:
    ok, msg = M.run_account(ACC, 1)
finally:
    M.requests.Session = o
chk('已签到不判失败', ok and '已签到' in msg, msg.replace('\n', ' / '))

# 无 heybox_id
ACC_BAD = M.parse_accounts('pkey=plain; imei=i')[0]
o = mock_mod()
try:
    ok, msg = M.run_account(ACC_BAD, 1)
finally:
    M.requests.Session = o
chk('无 heybox_id 明确报错', not ok and 'heybox_id' in msg, msg)

print('== 主流程 ==')
os.environ['XHH_ACCOUNTS'] = ''
chk('无配置返回 0', M.main() == 0)

os.environ['XHH_ACCOUNTS'] = 'pkey=p_1; imei=i'
o_run = M.run_account
M.run_account = lambda a, i: (True, 'ok')
chk('全成功返回 0', M.main() == 0)
M.run_account = lambda a, i: (False, 'bad')
chk('有失败返回 1', M.main() == 1)
M.run_account = o_run
os.environ.pop('XHH_ACCOUNTS', None)

sys.exit(summary())
