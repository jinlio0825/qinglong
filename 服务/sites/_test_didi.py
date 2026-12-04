# -*- coding: utf-8 -*-
"""滴滴全活动测试：覆盖福利中心/神券/会员权益三大模块"""
import os
import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _testlib import load, chk, summary

M = load('服务/sites/didi.py', 'didi')

print('== 账号解析 ==')
chk('单 token', len(M.parse_accounts('tk1')) == 1)
chk('& 分隔', len(M.parse_accounts('tk1&tk2')) == 2)
chk('备注#token', M.parse_accounts('主号#tk1')[0] == 'tk1')

print('== 状态判定 ==')
chk('errno=0 成功', M.is_ok({'errno': 0}))
chk('6001 失效', M.is_dead({'errno': 6001}))
chk('1001 失效', M.is_dead({'errno': 1001}))
chk('errno=0 不算失效', not M.is_dead({'errno': 0}))

print('== 全模块流程（mock）==')

def mock_mod(handlers):
    orig = M.requests.Session

    class R:
        status_code = 200
        def __init__(s, d): s._d = d
        def json(s): return s._d

    class S:
        trust_env = True
        def _pick(s, url):
            for sub, d in handlers:
                if sub in url:
                    return R(d)
            return R({'errno': 0, 'data': {}})
        def get(s, url, **kw):
            return s._pick(url)
        def post(s, url, **kw):
            return s._pick(url)
        def request(s, method, url, **kw):
            return s._pick(url)
        def close(s): pass
    M.requests.Session = S
    return orig

# 全成功
o = mock_mod([
    ('dailySign', {'errno': 0, 'errmsg': '签到成功'}),
    ('getBubble', {'errno': 0, 'data': {'bubbleList': [{'bubble_id': 'b1'}]}}),
    ('clickBubble', {'errno': 0}),
    ('getTaskList', {'errno': 0, 'data': {'taskList': [
        {'task_id': 't1', 'status': 'complete'},
        {'task_id': 't2', 'status': 'not_enroll'},
    ]}}),
    ('taskReward', {'errno': 0}),
    ('receiveTask', {'errno': 0}),
    ('divideData', {'errno': 0, 'data': {'divideList': [{'date_key': 'd1'}]}}),
    ('joinDivide', {'errno': 0}),
    ('divideReward', {'errno': 0}),
    ('coupon/bind', {'errno': 0}),
    ('janitor/api/action/sign/do', {'errno': 0}),
    ('janitor/api/action/coupon/bind', {'errno': 0}),
    ('skyfall', {'errno': 0}),
    ('doLottery', {'errno': 0, 'data': {'prize_name': '5元券'}}),
    ('privilegeLists', {'errno': 0, 'data': {
        'current_level': 3,
        'priv_info_list': [{'priv_id': 'p1', 'priv_name': '洗车券'}]}}),
    ('receiveLevelGift', {'errno': 0}),
    ('receivePrivilege', {'errno': 0}),
    ('bindPrivilege', {'errno': 0}),
    ('receiveMemberDayDiscount', {'errno': 0}),
])
try:
    ok, msg = M.run_account('tk', 1)
finally:
    M.requests.Session = o
chk('全成功', ok, msg.replace('\n', ' / '))
chk('签到', '签到: 成功' in msg, msg.replace('\n', ' / '))
chk('气泡', '气泡: 领取 1 个' in msg, msg.replace('\n', ' / '))
chk('任务接+领奖', '接 1' in msg and '领奖 1' in msg, msg.replace('\n', ' / '))
chk('瓜分', '瓜分: 报名 1' in msg, msg.replace('\n', ' / '))
chk('领券', '领券: 成功' in msg, msg.replace('\n', ' / '))
chk('神券签到', '神券签到: 成功' in msg, msg.replace('\n', ' / '))
chk('神券抽奖', '5元券' in msg, msg.replace('\n', ' / '))
chk('会员权益', '会员权益: 1 项 V3' in msg, msg.replace('\n', ' / '))
chk('领权益', '领权益: 1 项' in msg, msg.replace('\n', ' / '))
chk('等级礼券', '等级礼券: 成功' in msg, msg.replace('\n', ' / '))
chk('行程意外险', '行程意外险: 成功' in msg, msg.replace('\n', ' / '))
chk('周三折上折', '周三折上折: 成功' in msg, msg.replace('\n', ' / '))

# token 失效
o = mock_mod([('dailySign', {'errno': 6001, 'errmsg': '登录失效'})])
try:
    ok, msg = M.run_account('tk', 1)
finally:
    M.requests.Session = o
chk('token 失效判失败', not ok and '失效' in msg, msg)

# 已签到 + 其他模块无数据
o = mock_mod([
    ('dailySign', {'errno': 0, 'errmsg': '今日已签到'}),
    ('getBubble', {'errno': 0, 'data': {'bubbleList': []}}),
    ('getTaskList', {'errno': 0, 'data': {'taskList': []}}),
    ('divideData', {'errno': 100, 'errmsg': '无活动'}),
    ('privilegeLists', {'errno': 100, 'errmsg': '无权益'}),
])
try:
    ok, msg = M.run_account('tk', 1)
finally:
    M.requests.Session = o
chk('已签到识别', '今日已签' in msg, msg.replace('\n', ' / '))
chk('空数据不崩', ok, msg.replace('\n', ' / '))

# 跳过模块
os.environ['DD_SKIP'] = '会员,神券'
o = mock_mod([('dailySign', {'errno': 0}), ('getBubble', {'errno': 0, 'data': {}}),
              ('getTaskList', {'errno': 0, 'data': {}}),
              ('divideData', {'errno': 0, 'data': {}})])
try:
    ok, msg = M.run_account('tk', 1)
finally:
    M.requests.Session = o
    os.environ.pop('DD_SKIP', None)
chk('跳过神券', '神券' not in msg, msg.replace('\n', ' / '))
chk('跳过会员', '会员权益' not in msg, msg.replace('\n', ' / '))

print('== 主流程 ==')
os.environ['DD_TOKENS'] = ''
chk('无配置返回 0', M.main() == 0)

os.environ['DD_TOKENS'] = 'tk'
o_run = M.run_account
M.run_account = lambda t, i: (True, 'ok')
chk('全成功返回 0', M.main() == 0)
M.run_account = lambda t, i: (False, 'bad')
chk('有失败返回 1', M.main() == 1)
M.run_account = o_run
os.environ.pop('DD_TOKENS', None)

sys.exit(summary())
