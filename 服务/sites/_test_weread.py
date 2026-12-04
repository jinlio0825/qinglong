# -*- coding: utf-8 -*-
"""微信读书测试"""
import os
import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _testlib import load, chk, summary

M = load('服务/sites/weread.py', 'weread')

print('== 账号解析 ==')
a = M.parse_accounts('vid1#skey1')
chk('单账号', len(a) == 1 and a[0]['vid'] == 'vid1' and a[0]['skey'] == 'skey1', a)
chk('多账号换行', len(M.parse_accounts('v1#s1\nv2#s2')) == 2)
chk('多账号&分隔', len(M.parse_accounts('v1#s1&v2#s2')) == 2)
chk('缺字段跳过', len(M.parse_accounts('onlyvid')) == 0)

print('== headers ==')
h = M.headers_of({'vid': '123', 'skey': 'abc'})
chk('vid 正确', h['vid'] == '123')
chk('skey 正确', h['skey'] == 'abc')
chk('basever 存在', 'basever' in h)


def mock_mod(get_resp=None, post_seq=None):
    """post_seq: 依次返回的响应列表"""
    orig = M.requests.Session
    state = {'post_i': 0}

    class R:
        def __init__(s, code, d):
            s.status_code = code
            s._d = d
        def json(s): return s._d

    class S:
        trust_env = True
        def request(s, method, url, **kw):
            if method == 'GET':
                return R(200, get_resp or {})
            seq = post_seq or []
            i = state['post_i']
            state['post_i'] = i + 1
            return R(*seq[i]) if i < len(seq) else R(200, {})
        def close(s): pass
    M.requests.Session = S
    return orig


print('== 业务分支 ==')

# 1) 有奖励可领
PROBE = {'readingTime': 3600, 'readingDay': 5,
         'readtimeAwards': [{'awardLevelId': 1, 'awardLevelDesc': '30分钟',
                             'awardStatus': 1,
                             'awardChoices': [{'choiceType': 1, 'awardNum': 1}]}],
         'readdayAwards': []}
o = mock_mod(get_resp={'remainDays': 12},
             post_seq=[(200, PROBE), (200, {'succ': 1})])
try:
    ok, msg = M.run_account({'vid': '1', 'skey': 's'}, 1)
finally:
    M.requests.Session = o
chk('有奖励整体成功', ok, msg.replace('\n', ' / '))
chk('显示阅读时长', '60 分钟' in msg, msg.replace('\n', ' / '))
chk('显示待领 1 个', '待领奖励: 1 个' in msg, msg.replace('\n', ' / '))
chk('领取体验卡', '领取 +1天体验卡' in msg, msg.replace('\n', ' / '))
chk('显示余额', '12 天' in msg, msg.replace('\n', ' / '))

# 2) 无奖励可领
o = mock_mod(get_resp={}, post_seq=[(200, {'readingTime': 0, 'readtimeAwards': [],
                                           'readdayAwards': []})])
try:
    ok, msg = M.run_account({'vid': '1', 'skey': 's'}, 1)
finally:
    M.requests.Session = o
chk('无奖励正常返回', ok, msg.replace('\n', ' / '))
chk('提示待领 0 个', '待领奖励: 0 个' in msg, msg.replace('\n', ' / '))

# 3) 鉴权失败
o = mock_mod(post_seq=[(401, {})])
try:
    ok, msg = M.run_account({'vid': '1', 'skey': 's'}, 1)
finally:
    M.requests.Session = o
chk('401 提示重新获取', not ok and '过期' in msg, msg)

o = mock_mod(post_seq=[(499, {})])
try:
    ok, msg = M.run_account({'vid': '1', 'skey': 's'}, 1)
finally:
    M.requests.Session = o
chk('499 也判鉴权失败', not ok, msg)

# 4) 领取失败
PROBE2 = {'readingTime': 100, 'readtimeAwards': [
    {'awardLevelId': 2, 'awardStatus': 1, 'awardChoices': [{'choiceType': 1, 'awardNum': 1}]}]}
o = mock_mod(post_seq=[(200, PROBE2), (200, {'errcode': 123, 'errmsg': '已兑换'})])
try:
    ok, msg = M.run_account({'vid': '1', 'skey': 's'}, 1)
finally:
    M.requests.Session = o
chk('领取失败标记失败', not ok, msg.replace('\n', ' / '))
chk('显示失败原因', '已兑换' in msg, msg.replace('\n', ' / '))

# 5) 网络异常
o = mock_mod(post_seq=[(None, 'timeout')])
try:
    ok, msg = M.run_account({'vid': '1', 'skey': 's'}, 1)
finally:
    M.requests.Session = o
chk('网络异常不崩', isinstance(msg, str), msg[:40])

print('== 主流程 ==')
os.environ['WEREAD_ACCOUNTS'] = ''
chk('无配置返回 0', M.main() == 0)

os.environ['WEREAD_ACCOUNTS'] = 'v#s'
o_run = M.run_account
M.run_account = lambda a, i: (True, 'ok')
chk('全成功返回 0', M.main() == 0)
M.run_account = lambda a, i: (False, 'bad')
chk('有失败返回 1', M.main() == 1)
M.run_account = o_run
os.environ.pop('WEREAD_ACCOUNTS', None)

sys.exit(summary())
