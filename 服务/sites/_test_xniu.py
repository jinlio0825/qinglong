# -*- coding: utf-8 -*-
"""小牛电动测试：重点验证登录、积分查询、互动开关"""
import os
import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _testlib import load, chk, summary

M = load('服务/sites/xniu.py', 'xniu')

print('== 账号解析 ==')
a = M.parse_accounts('13800138000#pwd')
chk('两字段', len(a) == 1 and a[0]['phone'] == '13800138000', a)
chk('& 分隔', len(M.parse_accounts('p1#x&p2#y')) == 2)
chk('缺密码跳过', len(M.parse_accounts('13800138000')) == 0)

print('== 密码 MD5 ==')
chk('md5 长度 32', len(M.md5('pwd')) == 32)
chk('md5 确定性', M.md5('pwd') == M.md5('pwd'))

print('== headers ==')
h = M.auth_headers('TK')
chk('token 头正确', h['token'] == 'TK')

print('== 业务分支（mock）==')

def mock_mod(handlers):
    orig = M.requests.Session

    class R:
        status_code = 200
        def __init__(s, d): s._d = d
        def json(s): return s._d

    class S:
        trust_env = True
        def request(s, method, url, headers=None, data=None, json=None, timeout=None):
            for sub, d in handlers:
                if sub in url:
                    return R(d)
            return R({'status': 404, 'desc': 'no mock'})
        def close(s): pass
    M.requests.Session = S
    return orig

ACC = M.parse_accounts('138#pw')[0]

# 默认不开启互动
os.environ.pop('XNIU_DO', None)
o = mock_mod([
    ('oauth2/token', {'status': 0, 'data': {'token': 'TK1'}}),
    ('user/profile', {'status': 0, 'data': {'user_id': 'u1', 'nickname': '骑手'}}),
    ('v5/points/index', {'status': 0, 'data': {'points': 500}}),
])
try:
    ok, msg = M.run_account(ACC, 1)
finally:
    M.requests.Session = o
chk('默认成功', ok, msg.replace('\n', ' / '))
chk('显示昵称', '骑手' in msg, msg.replace('\n', ' / '))
chk('显示积分', '500' in msg, msg.replace('\n', ' / '))
chk('默认不互动', '未开启' in msg, msg.replace('\n', ' / '))

# 开启互动
os.environ['XNIU_DO'] = '1'
o = mock_mod([
    ('oauth2/token', {'status': 0, 'data': {'token': 'TK'}}),
    ('user/profile', {'status': 0, 'data': {'user_id': 'u1'}}),
    ('v5/points/index', {'status': 0, 'data': {'points': 100}}),
    ('posts/detail', {'status': 0}),
    ('qa/list', {'status': 0, 'data': {'items': [{'id': 'q1', 'content': '问题'}]}}),
    ('comments/list', {'status': 0, 'data': {'items': [{'content': '参考答案'}]}}),
    ('posts/comments', {'status': 0}),
    ('recommend_list', {'status': 0, 'data': {'items': [{'id': 'p1'}]}}),
    ('posts/shares', {'status': 0}),
    ('follow/create', {'status': 0}),
])
try:
    ok, msg = M.run_account(ACC, 1)
finally:
    M.requests.Session = o
os.environ.pop('XNIU_DO', None)
chk('互动全成功', ok, msg.replace('\n', ' / '))
chk('阅读执行', '阅读: 阅读完成' in msg, msg.replace('\n', ' / '))
chk('答题执行', '答题: 答题成功' in msg, msg.replace('\n', ' / '))
chk('分享执行', '分享: 分享成功' in msg, msg.replace('\n', ' / '))
chk('关注执行', '关注: 关注成功' in msg, msg.replace('\n', ' / '))

# 登录失败
o = mock_mod([('oauth2/token', {'status': 1, 'desc': '密码错误'})])
try:
    ok, msg = M.run_account(ACC, 1)
finally:
    M.requests.Session = o
chk('登录失败判失败', not ok, msg)
chk('提示登录失败', '登录失败' in msg, msg)

# 登录无 token
o = mock_mod([('oauth2/token', {'status': 0, 'data': {}})])
try:
    ok, msg = M.run_account(ACC, 1)
finally:
    M.requests.Session = o
chk('无 token 报错', not ok and '未返回 token' in msg, msg)

print('== 主流程 ==')
os.environ['XNIU_ACCOUNTS'] = ''
chk('无配置返回 0', M.main() == 0)

os.environ['XNIU_ACCOUNTS'] = '138#pw'
o_run = M.run_account
M.run_account = lambda a, i: (True, 'ok')
chk('全成功返回 0', M.main() == 0)
M.run_account = lambda a, i: (False, 'bad')
chk('有失败返回 1', M.main() == 1)
M.run_account = o_run
os.environ.pop('XNIU_ACCOUNTS', None)

sys.exit(summary())
