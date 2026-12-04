# -*- coding: utf-8 -*-
"""华润通 999 答题 分支测试"""
import os
import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _testlib import load, chk, summary

mod = load('服务/sites/crv_999.py', 'crv_999')

print('== 账号解析 ==')
a = mod.parse_accounts('tok#13800138000')
chk('单账号', len(a) == 1 and a[0]['token'] == 'tok' and a[0]['mobile'] == '13800138000', a)
chk('多账号换行', len(mod.parse_accounts('t1#1\nt2#2')) == 2)
chk('多账号&分隔', len(mod.parse_accounts('t1#1&t2#2')) == 2)
chk('缺 mobile 跳过', len(mod.parse_accounts('t1')) == 0)

print('== 选答案 ==')
qd = {'question': {'options': [
    {'optionCode': 'A', 'right': False},
    {'optionCode': 'B', 'right': True},
    {'optionCode': 'C', 'right': False},
]}}
chk('单选正确', mod.pick_correct(qd) == ['B'], mod.pick_correct(qd))

qd2 = {'question': {'options': [
    {'optionCode': 'A', 'right': True},
    {'optionCode': 'B', 'right': True},
]}}
chk('多选正确', mod.pick_correct(qd2) == ['A', 'B'], mod.pick_correct(qd2))

chk('无正确答案返回空', mod.pick_correct({'question': {'options': []}}) == [])
chk('空数据不崩', mod.pick_correct(None) == [])

print('== 业务分支（mock）==')

def with_mock(responses, fn):
    orig = mod.requests.Session
    class FakeResp:
        status_code = 200
        def __init__(self, d): self._d = d
        def json(self): return self._d
    class FakeSession:
        trust_env = True
        def post(self, url, **kw):
            for sub, resp in responses:
                if sub in url:
                    return FakeResp(resp)
            return FakeResp({'resultCode': '-1', 'message': 'no mock'})
        def close(self): pass
    mod.requests.Session = FakeSession
    try:
        return fn()
    finally:
        mod.requests.Session = orig

ACC = {'token': 'tk', 'mobile': '13800138000'}
QUEST = {'resultCode': '0', 'data': {'question': {
    'questionId': 'Q123',
    'questionContents': '健康知识题',
    'options': [{'optionCode': 'A', 'right': False},
                {'optionCode': 'C', 'right': True}]}}}

ok, msg = with_mock([('business-knowledge', QUEST),
                     ('user-choice', {'resultCode': '0', 'data': {'point': 5}})],
                    lambda: mod.run_account(ACC, 1))
chk('答题成功', ok, msg.replace('\n', ' / '))
chk('识别出正确答案 C', '正确答案: C' in msg, msg.replace('\n', ' / '))
chk('显示加分', '+5分' in msg, msg.replace('\n', ' / '))

ok, msg = with_mock([('business-knowledge', QUEST),
                     ('user-choice', {'resultCode': '0', 'message': '今日已答'})],
                    lambda: mod.run_account(ACC, 1))
chk('已答题视为正常', ok, msg.replace('\n', ' / '))

ok, msg = with_mock([('business-knowledge', {'resultCode': '401', 'message': 'token失效'})],
                    lambda: mod.run_account(ACC, 1))
chk('token 失效判失败', not ok, msg)

ok, msg = with_mock([('business-knowledge', {'resultCode': '0', 'data': {
    'question': {'questionId': 'Q1', 'options': [{'optionCode': 'A'}]}}})],
    lambda: mod.run_account(ACC, 1))
chk('无答案标记判失败', not ok, msg.replace('\n', ' / '))

print('== 主流程 ==')
os.environ['CRV_999_ACCOUNTS'] = ''
chk('无配置返回 0', mod.main() == 0)

os.environ['CRV_999_ACCOUNTS'] = 't#1'
orig = mod.run_account
mod.run_account = lambda a, i: (True, 'ok')
chk('全成功返回 0', mod.main() == 0)
mod.run_account = lambda a, i: (False, 'x')
chk('有失败返回 1', mod.main() == 1)
mod.run_account = orig
os.environ.pop('CRV_999_ACCOUNTS', None)

sys.exit(summary())
