# -*- coding: utf-8 -*-
"""鸿星尔克测试：重点验证签名算法"""
import os
import sys
import hashlib
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _testlib import load, chk, summary

M = load('服务/sites/erke.py', 'erke')

print('== 账号解析 ==')
a = M.parse_accounts('m1#e1#u1#o1#w1')
chk('五字段', len(a) == 1 and a[0]['memberId'] == 'm1'
    and a[0]['wxOpenid'] == 'w1', a)
chk('多账号换行', len(M.parse_accounts('m#e#u#o#w\nm2#e2#u2#o2#w2')) == 2)
chk('字段不足跳过', len(M.parse_accounts('m1#e1#u1')) == 0)

print('== 签名算法 ==')
sd = M.calc_sign(M.APPID, 'MID123', '2026-01-01 12:00:00')
chk('含 sign', len(sd['sign']) == 32, sd['sign'])
chk('transId = appid+ts',
    sd['transId'] == M.APPID + '2026-01-01 12:00:00', sd['transId'])
# 独立复算
expect = hashlib.md5((
    'timestamp=2026-01-01 12:00:00'
    'transId=%s' % (M.APPID + '2026-01-01 12:00:00') +
    'secret=damogic8888'
    'random=%s' % sd['random'] +
    'memberId=MID123').encode()).hexdigest()
chk('签名可复现', sd['sign'] == expect, (sd['sign'], expect))
chk('random 在范围内', 0 <= sd['random'] <= 9999999, sd['random'])

print('== GMT8 时间格式 ==')
ts = M.gmt8_time()
chk('格式 YYYY-MM-DD HH:MM:SS', len(ts) == 19 and ts[4] == '-' and ts[13] == ':', ts)

print('== headers ==')
ACC = M.parse_accounts('m1#ent1#u1#o1#w1')[0]
h = M.headers_of(ACC)
chk('sign 头 = enterpriseId', h['sign'] == 'ent1', h['sign'])
chk('表单类型', 'x-www-form-urlencoded' in h['Content-Type'])
h2 = M.headers_of(ACC, json_body=True)
chk('JSON 类型', 'application/json' in h2['Content-Type'])

print('== 业务分支（mock）==')

def mock_mod(get_resp=None, post_resp=None):
    orig = M.requests.Session

    class R:
        status_code = 200
        def __init__(s, d): s._d = d
        def json(s): return s._d

    class S:
        trust_env = True
        def request(s, method, url, **kw):
            if method == 'GET':
                return R(get_resp or {})
            return R(post_resp or {})
        def close(s): pass
    M.requests.Session = S
    return orig

# 全成功
o = mock_mod(get_resp={'code': 200, 'data': {'integral': 1200}},
             post_resp={'code': 200, 'data': {'integral': 10}})
try:
    ok, msg = M.run_account(ACC, 1)
finally:
    M.requests.Session = o
chk('全成功', ok, msg.replace('\n', ' / '))
chk('显示积分', '1200' in msg, msg.replace('\n', ' / '))
chk('签到加分', '+10' in msg, msg.replace('\n', ' / '))

# 凭据失效
o = mock_mod(get_resp={'code': 401, 'msg': '登录已失效'})
try:
    ok, msg = M.run_account(ACC, 1)
finally:
    M.requests.Session = o
chk('凭据失效判失败', not ok and '失效' in msg, msg)
chk('提示重新抓包', '重新抓包' in msg, msg)

# 已签到
o = mock_mod(get_resp={'code': 200, 'data': {}},
             post_resp={'code': 500, 'msg': '今日已签到'})
try:
    ok, msg = M.run_account(ACC, 1)
finally:
    M.requests.Session = o
chk('已签到不判失败', ok and '已签到' in msg, msg.replace('\n', ' / '))

# 签到失败
o = mock_mod(get_resp={'code': 200, 'data': {}},
             post_resp={'code': 500, 'msg': '活动未开始'})
try:
    ok, msg = M.run_account(ACC, 1)
finally:
    M.requests.Session = o
chk('普通失败判失败', not ok and '活动未开始' in msg, msg.replace('\n', ' / '))

print('== 主流程 ==')
os.environ['ERKE_ACCOUNTS'] = ''
chk('无配置返回 0', M.main() == 0)

os.environ['ERKE_ACCOUNTS'] = 'm#e#u#o#w'
o_run = M.run_account
M.run_account = lambda a, i: (True, 'ok')
chk('全成功返回 0', M.main() == 0)
M.run_account = lambda a, i: (False, 'bad')
chk('有失败返回 1', M.main() == 1)
M.run_account = o_run
os.environ.pop('ERKE_ACCOUNTS', None)

sys.exit(summary())
