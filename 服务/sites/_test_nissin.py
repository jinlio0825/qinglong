# -*- coding: utf-8 -*-
"""日清体验馆 分支测试"""
import os
import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _testlib import load, chk, with_mock, summary

mod = load('服务/sites/nissin.py', 'nissin')

print('== 账号解析 ==')
chk('单账号', len(mod.parse_accounts('tok1')) == 1)
chk('多账号换行', len(mod.parse_accounts('tok1\ntok2')) == 2)
chk('多账号#分隔', len(mod.parse_accounts('tok1#tok2')) == 2)
chk('多账号&分隔', len(mod.parse_accounts('tok1&tok2')) == 2)
chk('空行跳过', len(mod.parse_accounts('tok1\n\n  \ntok2')) == 2)

print('== 业务分支 ==')
TOK = 'testtoken123456'

# 全成功
resp = [
    ('/signs/sign', {'code': 0, 'msg': '签到成功'}),
    ('/store-cart/add', {'code': 0, 'msg': 'ok'}),
    ('/luck-draw/initiate', {'code': 0, 'data': {'prizeName': '5元券'}}),
    ('/user-center/detail', {'code': 0, 'data': {'integral': 120}}),
]
ok, msg = with_mock(mod, resp, lambda: mod.run_account(TOK, 1))
chk('全成功整体通过', ok, msg.replace('\n', ' / '))
chk('签到成功', '签到: 签到成功' in msg, msg.replace('\n', ' / '))
chk('加购 2/2', '加购任务: 2/2' in msg, msg.replace('\n', ' / '))
chk('抽奖显示奖品', '5元券' in msg, msg.replace('\n', ' / '))
chk('积分显示', '120' in msg, msg.replace('\n', ' / '))

# 已签到（应视为成功）
resp = [
    ('/signs/sign', {'code': 400, 'msg': '今日已签到'}),
    ('/store-cart/add', {'code': 0}),
    ('/luck-draw/initiate', {'code': 400, 'msg': '今日次数已用完'}),
    ('/user-center/detail', {'code': 0, 'data': {'integral': 88}}),
]
ok, msg = with_mock(mod, resp, lambda: mod.run_account(TOK, 1))
chk('已签到不算失败', ok, msg.replace('\n', ' / '))
chk('抽奖无次数不报错', '抽奖:' in msg and '次数' in msg, msg.replace('\n', ' / '))

# Token 失效
resp = [('/signs/sign', {'code': 401, 'msg': '登录失效'})]
ok, msg = with_mock(mod, resp, lambda: mod.run_account(TOK, 1))
chk('Token 失效判失败', not ok, msg.replace('\n', ' / '))

# 网络异常
resp = [('/signs/sign', {'code': -1, 'msg': 'timeout'})]
ok, msg = with_mock(mod, resp, lambda: mod.run_account(TOK, 1))
chk('网络异常判失败', not ok, msg.replace('\n', ' / '))

print('== 主流程 ==')
os.environ['RQTYG_ACCOUNTS'] = ''
chk('无配置返回 0', mod.main() == 0)

os.environ['RQTYG_ACCOUNTS'] = 'tok1'
orig = mod.run_account
mod.run_account = lambda t, i: (True, 'ok')
r = mod.main()
mod.run_account = orig
chk('全成功返回 0', r == 0, r)

mod.run_account = lambda t, i: (False, 'fail')
os.environ['RQTYG_ACCOUNTS'] = 'tok1'
r = mod.main()
mod.run_account = orig
chk('有失败返回 1', r == 1, r)

os.environ.pop('RQTYG_ACCOUNTS', None)
sys.exit(summary())
