# -*- coding: utf-8 -*-
"""华润通 Ole 分支测试"""
import os
import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _testlib import load, chk, summary

mod = load('服务/sites/crv_ole.py', 'crv_ole')

print('== 账号解析 ==')
chk('4 段（shopCode 用默认）',
    len(mod.parse_accounts('sid#dev#uq#oid')) == 1 and
    mod.parse_accounts('sid#dev#uq#oid')[0]['shopCode'] == '205368')
a = mod.parse_accounts('sid#dev#uq#oid#888')
chk('5 段指定 shopCode', a[0]['shopCode'] == '888', a)
chk('多账号换行', len(mod.parse_accounts('a#b#c#d\ne#f#g#h')) == 2)
chk('多账号&分隔', len(mod.parse_accounts('a#b#c#d&e#f#g#h')) == 2)
chk('字段不足跳过', len(mod.parse_accounts('a#b#c')) == 0)

print('== headers 构造 ==')
h = mod.headers_of(mod.parse_accounts('S1#D1#U1#O1#999')[0])
chk('sessionId 正确', h['sessionId'] == 'S1', h.get('sessionId'))
chk('oleWxOpenId 正确', h['oleWxOpenId'] == 'O1')
chk('Device-Name 正确', h['Device-Name'] == 'D1')
chk('shopCode 正确', h['shopCode'] == '999')

print('== 业务分支（mock post）==')

def with_mock_post(resp, fn):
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

ACC = mod.parse_accounts('S1#D1#U1#O1')[0]

ok, msg = with_mock_post({'success': True, 'message': '签到成功'}, lambda: mod.run_account(ACC, 1))
chk('success=True 判成功', ok, msg)

ok, msg = with_mock_post({'code': 0, 'msg': 'ok'}, lambda: mod.run_account(ACC, 1))
chk('code=0 判成功', ok, msg)

ok, msg = with_mock_post({'message': '今日已签到'}, lambda: mod.run_account(ACC, 1))
chk('已签到判成功', ok, msg)

ok, msg = with_mock_post({'success': False, 'message': 'session 失效'}, lambda: mod.run_account(ACC, 1))
chk('失败正确报告', not ok, msg)

print('== 主流程 ==')
os.environ['CRV_OLE_ACCOUNTS'] = ''
chk('无配置返回 0', mod.main() == 0)

os.environ['CRV_OLE_ACCOUNTS'] = 'S#D#U#O'
orig = mod.run_account
mod.run_account = lambda a, i: (True, 'ok')
chk('全成功返回 0', mod.main() == 0)
mod.run_account = lambda a, i: (False, 'bad')
chk('有失败返回 1', mod.main() == 1)
mod.run_account = orig

os.environ.pop('CRV_OLE_ACCOUNTS', None)
sys.exit(summary())
