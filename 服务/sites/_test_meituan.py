# -*- coding: utf-8 -*-
"""美团全活动测试：签到/餐补/神券/分享/红包"""
import os
import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _testlib import load, chk, summary

M = load('服务/sites/meituan.py', 'meituan')

print('== 账号解析 ==')
a = M.parse_accounts('tok#uid')
chk('两字段', len(a) == 1 and a[0]['token'] == 'tok' and a[0]['userId'] == 'uid', a)
chk('默认 uuid 32 位', len(a[0]['uuid']) == 32, len(a[0]['uuid']))
a4 = M.parse_accounts('tok#uid#myuuid#INV123')
chk('四字段齐全', a4[0]['uuid'] == 'myuuid' and a4[0]['invite'] == 'INV123', a4)
chk('& 分隔', len(M.parse_accounts('t1#u1&t2#u2')) == 2)
chk('缺 userId 跳过', len(M.parse_accounts('onlytoken')) == 0)

print('== 请求构造 ==')
h = M.sign_headers('tk')
chk('Cookie 三键', all(k in h['Cookie'] for k in
                      ('mt_c_token=tk', 'thirdlogin_token=tk', 'token=tk')), h['Cookie'])
f = M.dinner_form({'token': 'tk', 'userId': 'u1', 'uuid': 'zz', 'invite': ''})
chk('餐补含 token', 'userToken=tk' in f, f[:60])
chk('餐补含 uuid', 'uuid=zz' in f)
chk('餐补无格式化冲突，含 %2F', '%2F' in f)
lf = M.lottery_form('tk')
chk('抽奖含 batchId', 'batchId=' in lf, lf[:60])
chk('抽奖含活动号', M.LOTTERY_ACT in lf)

print('== 全活动（mock）==')

def mock_mod(get_map, post_map):
    orig = M.requests.Session

    class R:
        status_code = 200
        def __init__(s, d): s._d = d
        def json(s): return s._d

    class S:
        trust_env = True
        def _pick(s, url, m):
            for sub, d in m:
                if sub in url:
                    return R(d)
            return R({'code': 0, 'data': {}})
        def get(s, url, **kw):
            return s._pick(url, get_map)
        def post(s, url, **kw):
            return s._pick(url, post_map)
        def close(s): pass
    M.requests.Session = S
    return orig

ACC = M.parse_accounts('tk#u1')[0]

o = mock_mod(
    get_map=[
        ('gundam/sign', {'code': 0, 'data': {'points': 20}}),
        ('getsharecard', {'code': 0, 'data': {
            'invitationUrl': 'https://x.com/a?inviteCode=INV999&b=1'}}),
        ('fetchcoupon', {'code': 0, 'data': {'couponAmount': 5}}),
    ],
    post_map=[
        ('dinnersignin', {'code': 0, 'data': {'current_points': 300}}),
        ('gundamGrabV3', {'code': 0, 'data': {'coupons': [
            {'couponAmount': 3, 'couponName': '外卖券'}]}}),
        ('drawlottery', {'code': 0, 'data': {'amount': 2}}),
    ])
try:
    ok, msg = M.run_account(ACC, 1)
finally:
    M.requests.Session = o
chk('全成功', ok, msg.replace('\n', ' / '))
chk('签到', '签到: 成功 +20' in msg, msg.replace('\n', ' / '))
chk('餐补', '餐补' not in msg and '三餐米粒: 成功' in msg, msg.replace('\n', ' / '))
chk('神券', '领到 3元外卖券' in msg, msg.replace('\n', ' / '))
chk('分享卡', '已获取邀请码' in msg, msg.replace('\n', ' / '))
chk('分享红包', '分享红包: 领取成功 5元' in msg, msg.replace('\n', ' / '))
chk('红包抽奖', '红包抽奖: 成功 2元' in msg, msg.replace('\n', ' / '))

print('== 跳过模块 ==')
os.environ['MT_SKIP'] = '神券,红包'
o = mock_mod(
    get_map=[('gundam/sign', {'code': 0}), ('getsharecard', {'code': 0, 'data': {}})],
    post_map=[('dinnersignin', {'code': 0})])
try:
    ok, msg = M.run_account(ACC, 1)
finally:
    M.requests.Session = o
    os.environ.pop('MT_SKIP', None)
chk('跳过神券', '神券' not in msg, msg.replace('\n', ' / '))
chk('跳过红包', '红包抽奖' not in msg, msg.replace('\n', ' / '))

print('== 异常分支 ==')
o = mock_mod(get_map=[('gundam/sign', {'code': 403, 'msg': 'token失效'})],
             post_map=[('dinnersignin', {'code': 1})])
try:
    ok, msg = M.run_account(ACC, 1)
finally:
    M.requests.Session = o
chk('签到失败判失败', not ok, msg.replace('\n', ' / '))

o = mock_mod(get_map=[('gundam/sign', {'code': 500, 'msg': '今日已签到'})],
             post_map=[])
try:
    ok, msg = M.run_account(ACC, 1)
finally:
    M.requests.Session = o
chk('已签到不判失败', '已签到' in msg, msg.replace('\n', ' / '))

o = mock_mod(get_map=[('gundam/sign', {})], post_map=[])
try:
    ok, msg = M.run_account(ACC, 1)
finally:
    M.requests.Session = o
chk('空体视为已提交', '已提交' in msg, msg.replace('\n', ' / '))

print('== 主流程 ==')
os.environ['MEITUAN_ACCOUNTS'] = ''
chk('无配置返回 0', M.main() == 0)
os.environ['MEITUAN_ACCOUNTS'] = 'tk#u1'
o_run = M.run_account
M.run_account = lambda a, i: (True, 'ok')
chk('全成功返回 0', M.main() == 0)
M.run_account = lambda a, i: (False, 'bad')
chk('有失败返回 1', M.main() == 1)
M.run_account = o_run
os.environ.pop('MEITUAN_ACCOUNTS', None)

sys.exit(summary())
