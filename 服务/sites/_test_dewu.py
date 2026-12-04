# -*- coding: utf-8 -*-
"""得物森林测试：重点验证签名与多环境变量加载"""
import os
import sys
import hashlib
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _testlib import load, chk, summary

M = load('服务/sites/dewu.py', 'dewu')

print('== 签名算法 ==')
chk('空参数签名', M.dw_sign({}) == hashlib.md5(M.SALT.encode()).hexdigest(),
    M.dw_sign({}))
# 手工复算
params = {'b': 2, 'a': 1}
kv = ''.join(str(k) + str(params[k]) for k in sorted(params))
expect = hashlib.md5((kv + M.SALT).encode()).hexdigest()
chk('按键排序拼接', M.dw_sign(params) == expect, M.dw_sign(params))
chk('签名长度 32', len(M.dw_sign({'x': 1})) == 32)

print('== traceparent 格式 ==')
tp = M.gen_traceparent()
parts = tp.split('-')
chk('四段格式', len(parts) == 4, tp)
chk('版本 00', parts[0] == '00', tp)
chk('结尾 01', parts[3] == '01', tp)
chk('每次不同', M.gen_traceparent() != tp)

print('== dig 安全取值 ==')
chk('正常路径', M.dig({'a': {'b': 1}}, 'a', 'b') == 1)
chk('缺失返回默认', M.dig({'a': {}}, 'a', 'x', default=9) == 9)
chk('中途 None 不崩', M.dig({'a': None}, 'a', 'b', default=7) == 7)
chk('非 dict 不崩', M.dig('str', 'a', default=3) == 3)

print('== 环境变量加载 ==')
ENVS = ['DW_X_AUTH_TOKEN', 'DW_DU_TOKEN', 'DW_COOKIE_TOKEN', 'DW_COOKIE',
        'DW_DUDELIVERYID', 'DW_DUPRODUCTID', 'DW_SK', 'DW_SHUMEI_ID',
        'DW_DEVICE_MODEL', 'DW_DUID']
for k in ENVS:
    os.environ.pop(k, None)

acc, err = M.load_accounts()
chk('无配置报错', acc == [] and '未配置' in err, err)

os.environ['DW_X_AUTH_TOKEN'] = 'tk'
acc, err = M.load_accounts()
chk('缺其他必填报错', acc == [] and '数量不足' in err, err)

os.environ.update({
    'DW_X_AUTH_TOKEN': 'tk1&tk2',
    'DW_DU_TOKEN': 'du1&du2',
    'DW_COOKIE_TOKEN': 'ct1&ct2',
    'DW_COOKIE': 'ck1&ck2',
    'DW_DUDELIVERYID': 'dd1&dd2',
    'DW_DUPRODUCTID': 'dp1&dp2',
    'DW_SK': 'sk1&sk2',
})
acc, err = M.load_accounts()
chk('两个账号加载成功', len(acc) == 2, len(acc) if acc else err)
chk('第一个账号字段正确',
    acc[0]['token'] == 'tk1' and acc[0]['sk'] == 'sk1' and acc[0]['cookie'] == 'ck1',
    acc[0] if acc else None)
chk('第二个账号字段正确', acc[1]['token'] == 'tk2' and acc[1]['sk'] == 'sk2')

for k in ENVS:
    os.environ.pop(k, None)

print('== 业务分支（mock）==')

def mock_mod(resp):
    orig = M.requests.Session

    class R:
        status_code = 200
        def __init__(s, d): s._d = d
        def json(s): return s._d

    class S:
        trust_env = True
        def get(s, url, **kw): return R(_pick(url))
        def post(s, url, **kw): return R(_pick(url))
        def close(s): pass

    def _pick(url):
        for sub, d in resp:
            if sub in url:
                return d
        return {'code': -1, 'msg': 'no mock'}

    M.requests.Session = S
    return orig

ACC = {'token': 'tk', 'duToken': 'du', 'cookieToken': 'ct', 'cookie': 'ck',
       'deliveryId': 'dd', 'productId': 'dp', 'sk': 'sk',
       'shumeiId': '', 'deviceModel': '', 'duid': ''}

o = mock_mod([
    ('target/info', {'code': 200, 'data': {'name': '小树', 'level': 3,
                                           'dailyExtra': {'totalDroplet': 120}}}),
    ('bubble/list', {'code': 200, 'data': {'list': [{'id': 'b1'}]}}),
    ('bubble/receive', {'code': 200}),
    ('task/list', {'code': 200, 'data': {'list': [
        {'id': 't1', 'title': '每日浇水', 'status': 0},
        {'id': 't2', 'title': '已做任务', 'status': 2},
    ]}}),
    ('task/finish', {'code': 200}),
    ('user/water', {'code': 200}),
])
try:
    ok, msg = M.run_account(ACC, 1)
finally:
    M.requests.Session = o
chk('整体成功', ok, msg.replace('\n', ' / '))
chk('显示树名', '小树' in msg, msg.replace('\n', ' / '))
chk('显示水滴', '120' in msg, msg.replace('\n', ' / '))
chk('领取气泡', '领取 1 个' in msg, msg.replace('\n', ' / '))
chk('任务完成 1 跳过 1', '1 完成' in msg and '1 跳过' in msg, msg.replace('\n', ' / '))
chk('浇水有执行', '浇水:' in msg, msg.replace('\n', ' / '))

# 风控
o = mock_mod([('target/info', {'code': 485, 'msg': '请校验验证码'})])
try:
    ok, msg = M.run_account(ACC, 1)
finally:
    M.requests.Session = o
chk('485 识别为风控', not ok and '风控' in msg, msg)

# 凭据失效
o = mock_mod([('target/info', {'code': 401, 'msg': '未登录'})])
try:
    ok, msg = M.run_account(ACC, 1)
finally:
    M.requests.Session = o
chk('凭据失效判失败', not ok and '失效' in msg, msg)

print('== 主流程 ==')
for k in ENVS:
    os.environ.pop(k, None)
chk('无配置返回 0', M.main() == 0)

os.environ.update({
    'DW_X_AUTH_TOKEN': 'tk', 'DW_DU_TOKEN': 'du', 'DW_COOKIE_TOKEN': 'ct',
    'DW_COOKIE': 'ck', 'DW_DUDELIVERYID': 'dd', 'DW_DUPRODUCTID': 'dp',
    'DW_SK': 'sk',
})
o_run = M.run_account
M.run_account = lambda a, i: (True, 'ok')
chk('全成功返回 0', M.main() == 0)
M.run_account = lambda a, i: (False, 'bad')
chk('有失败返回 1', M.main() == 1)
M.run_account = o_run
for k in ENVS:
    os.environ.pop(k, None)

sys.exit(summary())
