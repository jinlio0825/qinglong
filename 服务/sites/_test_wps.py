# -*- coding: utf-8 -*-
"""WPS天天领福利测试"""
import os
import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _testlib import load, chk, summary

M = load('服务/sites/wps_benefits.py', 'wps_benefits')

print('== Cookie 解析 ==')
c = M.parse_cookies('a=1; b=2; csrf=tok')
chk('解析键值', c.get('a') == '1' and c.get('csrf') == 'tok', c)
chk('空串返回空字典', M.parse_cookies('') == {})
chk('容忍多余空格', M.parse_cookies(' a = 1 ; b = 2 ').get('a') == '1',
    M.parse_cookies(' a = 1 ; b = 2 '))

print('== 账号解析 ==')
chk('单账号', len(M.parse_accounts('a=1')) == 1)
chk('多账号换行', len(M.parse_accounts('a=1\nb=2')) == 2)
chk('空行跳过', len(M.parse_accounts('a=1\n\n\nb=2')) == 2)

print('== 活动链接解析 ==')
act, page = M.extract_activity(
    'https://personal-act.wps.cn/act/123?activity_number=456&page_number=789')
chk('query 优先', act == '456' and page == '789', (act, page))
act2, _ = M.extract_activity('https://personal-act.wps.cn/act/999')
chk('path 兜底取数字', act2 == '999', act2)
act3, page3 = M.extract_activity('bad-url')
chk('非法链接不崩', act3 == '' and page3 == '', (act3, page3))

print('== 递归收集链接 ==')
out = []
M.find_portals({'a': {'link': 'https://x.com/p?position=pc_nvc_activity_fuli'}}, out)
chk('收集到 link', any('pc_nvc' in str(x) for x in out), out)

out2 = []
M.find_portals({'title': '福利中心'}, out2)
chk('收集到 title', any(isinstance(x, dict) and x.get('__title__') for x in out2), out2)

print('== 组件收集 ==')
comps = []
M.collect_components({'components': [
    {'component_number': 'c1', 'component_node_id': 'n1', 'component_type': 42},
    {'component_number': 'c2', 'component_node_id': 'n2', 'title': '抽奖'},
]}, comps)
chk('收集 2 个组件', len(comps) == 2, len(comps))
chk('字段正确', comps[0]['number'] == 'c1' and comps[0]['node_id'] == 'n1', comps[0])

print('== 业务分支（mock）==')

def mock_mod(resp_map):
    orig = M.requests.Session

    class R:
        status_code = 200
        def __init__(s, d): s._d = d
        def json(s): return s._d

    class S:
        trust_env = True
        def request(s, method, url, **kw):
            for sub, d in resp_map:
                if sub in url:
                    return R(d)
            return R({'result': 'fail', 'message': 'no mock'})
        def close(s): pass
    M.requests.Session = S
    return orig

COOKIE = 'wps_sid=abc; csrf=tok123'
MARKET_OK = {'result': 'ok', 'data': {
    'modules': [{'link': 'https://personal-act.wps.cn/p?position=pc_nvc_activity_fuli'}]}}
PAGE_OK = {'result': 'ok', 'data': {
    'activity_number': '111', 'page_number': '222',
    'components': [{'component_number': 'c1', 'component_node_id': 'n1',
                    'component_type': 42, 'title': '打卡签到'}]}}
ACTION_OK = {'result': 'ok', 'data': {'fragment_collect': {'success': True,
                                                           'reason': '+7天会员'}}}

o = mock_mod([
    ('market/activity', MARKET_OK),
    ('page_info', PAGE_OK),
    ('component_action', ACTION_OK),
])
try:
    ok, msg = M.run_account(COOKIE, 1)
finally:
    M.requests.Session = o
chk('全流程成功', ok, msg.replace('\n', ' / '))
chk('发现入口', '入口:' in msg, msg.replace('\n', ' / '))
chk('找到组件', '组件数: 1' in msg, msg.replace('\n', ' / '))
chk('签到成功', '签到: ' in msg and '+7天会员' in msg, msg.replace('\n', ' / '))

# 无入口
o = mock_mod([('market/activity', {'result': 'ok', 'data': {}})])
try:
    ok, msg = M.run_account(COOKIE, 1)
finally:
    M.requests.Session = o
chk('无入口判失败', not ok and '未发现活动入口' in msg, msg)

# 无 csrf
o = mock_mod([
    ('market/activity', MARKET_OK),
    ('page_info', PAGE_OK),
    ('component_action', ACTION_OK),
])
try:
    ok, msg = M.run_account('wps_sid=abc', 1)
finally:
    M.requests.Session = o
chk('缺 csrf 提示明确', 'csrf' in msg.lower(), msg.replace('\n', ' / '))

# 已签到
o = mock_mod([
    ('market/activity', MARKET_OK),
    ('page_info', PAGE_OK),
    ('component_action', {'result': 'fail', 'message': '今日已签到'}),
])
try:
    ok, msg = M.run_account(COOKIE, 1)
finally:
    M.requests.Session = o
chk('已签到判成功', ok and '已签' in msg, msg.replace('\n', ' / '))

print('== 主流程 ==')
os.environ['WPS_ACCOUNTS'] = ''
chk('无配置返回 0', M.main() == 0)

os.environ['WPS_ACCOUNTS'] = COOKIE
o_run = M.run_account
M.run_account = lambda c, i: (True, 'ok')
chk('全成功返回 0', M.main() == 0)
M.run_account = lambda c, i: (False, 'bad')
chk('有失败返回 1', M.main() == 1)
M.run_account = o_run
os.environ.pop('WPS_ACCOUNTS', None)

sys.exit(summary())
