# -*- coding: utf-8 -*-
"""爱奇艺测试：重点验证 Cookie 解析与多个抽奖分支"""
import os
import sys
import json
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _testlib import load, chk, summary

M = load('服务/sites/iqiyi.py', 'iqiyi')

print('== Cookie 解析 ==')
c = M.parse_cookie('P00001=aa; P00002=bb; P00003=cc; __dfp=dd; QC005=ee')
chk('P00001', c['P00001'] == 'aa', c['P00001'])
chk('P00002', c['P00002'] == 'bb')
chk('P00003', c['P00003'] == 'cc')
chk('__dfp', c['dfp'] == 'dd')
chk('QC005→qyid', c['qyid'] == 'ee')
chk('缺失字段返回空', M.parse_cookie('other=1')['P00001'] == '')

print('== 账号解析 ==')
chk('有效 Cookie', len(M.parse_accounts('P00001=a; P00002=b')) == 1)
chk('缺 P00001 跳过', len(M.parse_accounts('P00002=b')) == 0)
chk('多条', len(M.parse_accounts('P00001=a\nP00001=b')) == 2)

print('== 昵称解析 ==')
import urllib.parse
nk_json = urllib.parse.quote(json.dumps({'nickname': '小明', 'user_name': 'user12345'}))
chk('能取 nickname', M.nickname_of(nk_json) == '小明', M.nickname_of(nk_json))
un_json = urllib.parse.quote(json.dumps({'user_name': '13800138000'}))
r = M.nickname_of(un_json)
chk('无 nickname 时脱敏 user_name', '****' in r, r)
chk('非法 JSON 返回空', M.nickname_of('bad') == '')

print('== 摇一摇（mock）==')

def mock_mod(handlers):
    orig = M.requests.Session

    class R:
        status_code = 200
        def __init__(s, d): s._d = d
        def json(s): return s._d

    class S:
        trust_env = True
        def request(s, method, url, headers=None, params=None, data=None, **kw):
            for sub, (d, times) in handlers.items():
                if sub in url:
                    # times 支持返回序列（模拟多次耗尽）
                    st = s._st.get(sub, 0)
                    s._st[sub] = st + 1
                    if isinstance(times, list):
                        idx = min(st, len(times) - 1)
                        return R(times[idx])
                    return R(d)
            return R({'code': -1, 'msg': 'no mock'})
        def close(s): pass
    S._st = {}
    M.requests.Session = S
    return orig

# 摇一摇：中两次后次数用完
o = mock_mod({
    'shake-api/lottery': (None, [
        {'code': 'A00000', 'data': {'title': '5元券'}},
        {'code': 'A00000', 'data': {'title': '10元券'}},
        {'code': 'A00001', 'msg': '抽奖次数用完'},
    ]),
})
try:
    session = M.requests.Session()
    awards = M.do_shake(session, 'P1')
    session.close()
finally:
    M.requests.Session = o
chk('摇一摇收集 2 个奖', len(awards) == 2, awards)
chk('奖品名正确', awards == ['5元券', '10元券'], awards)

print('== 白金抽奖 ==')
GIVE_OK = {'code': 0}
LOTTO_SEQ = [
    {'code': 0, 'data': {'giftName': '7天会员'}},
    {'code': 0, 'data': {'giftName': '未中奖'}},
    {'code': 0, 'data': {'giftName': '3元券'}},
    {'code': 0, 'data': {'giftName': ''}},
    {'code': 0, 'data': {'giftName': '未中奖'}},
]
o = mock_mod({
    'lotto/giveTimes': (GIVE_OK, GIVE_OK),
    'lotto/lottery': (None, LOTTO_SEQ),
})
try:
    session = M.requests.Session()
    gifts = M.do_lotto(session, 'P1')
    session.close()
finally:
    M.requests.Session = o
chk('过滤未中奖', len(gifts) == 2, gifts)
chk('奖品内容正确', gifts == ['7天会员', '3元券'], gifts)

print('== 主流程分支 ==')
NL = urllib.parse.quote(json.dumps({'nickname': '会员A'}))

# 全流程
o = mock_mod({
    'vipgrowth/query.action': ({'code': 'A00000', 'data': {'level': 5}}, {}),
    'shake-api/lottery': ({'code': 'A00001', 'msg': '抽奖次数用完'}, {}),
    'level-right/receive': ({'msg': '领取成功'}, {}),
    'lotto/giveTimes': (GIVE_OK, GIVE_OK),
    'lotto/lottery': ({'code': 0, 'data': {'giftName': '未中奖'}}, {}),
})
ACC = M.parse_accounts('P00001=p1; P00002=%s; P00003=p3' % NL)[0]
try:
    ok, msg = M.run_account(ACC, 1)
finally:
    M.requests.Session = o
chk('全流程成功', ok, msg.replace('\n', ' / '))
chk('显示昵称', '会员A' in msg, msg.replace('\n', ' / '))
chk('显示等级', 'V5' in msg, msg.replace('\n', ' / '))
chk('等级权益结果', '等级权益:' in msg, msg.replace('\n', ' / '))

print('== 主流程 ==')
os.environ['IQIYI_ACCOUNTS'] = ''
chk('无配置返回 0', M.main() == 0)

os.environ['IQIYI_ACCOUNTS'] = 'P00001=p1'
o_run = M.run_account
M.run_account = lambda a, i: (True, 'ok')
chk('全成功返回 0', M.main() == 0)
M.run_account = lambda a, i: (False, 'bad')
chk('有失败返回 1', M.main() == 1)
M.run_account = o_run
os.environ.pop('IQIYI_ACCOUNTS', None)

sys.exit(summary())
