# -*- coding: utf-8 -*-
"""九号出行适配脚本的分支测试（mock 网络，不需真账号）"""
import io
import os
import sys
import importlib.util

SPEC = '服务/sites/ninebot.py'
spec = importlib.util.spec_from_file_location('ninebot', SPEC)
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)

ok = True
def chk(n, c, d=''):
    global ok
    print(('  OK   ' if c else '  FAIL ') + n + ((' | ' + str(d)) if d else ''))
    if not c:
        ok = False

print('== 账号解析 ==')
a = mod.parse_accounts('dev1#tok1#UA-1')
chk('单账号解析', len(a) == 1 and a[0]['deviceId'] == 'dev1' and a[0]['ua'] == 'UA-1', a)
a = mod.parse_accounts('dev1#tok1#UA-1\ndev2#tok2#UA-2')
chk('多账号换行', len(a) == 2, len(a))
a = mod.parse_accounts('dev1#tok1#UA-1&dev2#tok2#UA-2')
chk('多账号&分隔', len(a) == 2, len(a))
a = mod.parse_accounts('badline')
chk('格式错误跳过', len(a) == 0, a)
a = mod.parse_accounts('dev1#tok1#Mozilla/5.0#weird')
chk('UA 含#正确拼回', len(a) == 1 and a[0]['ua'] == 'Mozilla/5.0#weird', a)

print('== 业务分支（mock）==')
ACC = {'deviceId': 'dev1', 'authorization': 'tok1', 'ua': 'UA'}

def with_mock(responses, fn):
    """responses: [(url_substr, dict)]"""
    orig = mod.call
    def fake(session, method, url, headers, **kw):
        for sub, resp in responses:
            if sub in url:
                return resp
        return {'code': -1, 'msg': 'no mock'}
    mod.call = fake
    try:
        return fn()
    finally:
        mod.call = orig

# 1) 已签到
ok1, msg1 = with_mock([('/status', {'code': 0, 'data': {'consecutiveDays': 5,
                                                        'currentSignStatus': 1}})],
                      lambda: mod.run_account(ACC, 1))
chk('已签到分支成功', ok1 and '已签到' in msg1, msg1.replace('\n', ' / '))
chk('已签到不再发签到请求', '签到结果' not in msg1, msg1)

# 2) 未签到 -> 签到成功
resp = [('/status', {'code': 0, 'data': {'consecutiveDays': 3,
                                         'currentSignStatus': 0}}),
        ('/sign', {'code': 0, 'msg': '+5 积分'})]
ok2, msg2 = with_mock(resp, lambda: mod.run_account(ACC, 1))
chk('未签到会执行签到', ok2 and '签到结果: 成功' in msg2, msg2.replace('\n', ' / '))

# 3) 未签到 -> 签到失败
resp = [('/status', {'code': 0, 'data': {'currentSignStatus': 0}}),
        ('/sign', {'code': 1001, 'msg': '设备异常'})]
ok3, msg3 = with_mock(resp, lambda: mod.run_account(ACC, 1))
chk('签到失败正确报告', (not ok3) and '失败' in msg3, msg3.replace('\n', ' / '))

# 4) Token 失效
resp = [('/status', {'code': 401, 'msg': 'unauthorized'})]
ok4, msg4 = with_mock(resp, lambda: mod.run_account(ACC, 1))
chk('Token 失效提示重新抓包', (not ok4) and '重新抓包' in msg4, msg4.replace('\n', ' / '))

print('== 主流程 ==')
os.environ['NINEBOT_ACCOUNTS'] = ''
chk('无配置返回 0', mod.main() == 0)

os.environ['NINEBOT_ACCOUNTS'] = 'dev1#tok1#UA'
orig = mod.run_account
mod.run_account = lambda acc, i: (True, '已签到')
r = mod.main()
mod.run_account = orig
chk('全成功返回 0', r == 0, r)

os.environ['NINEBOT_ACCOUNTS'] = 'dev1#tok1#UA'
orig = mod.run_account
mod.run_account = lambda acc, i: (False, '失败')
r = mod.main()
mod.run_account = orig
chk('有失败返回 1', r == 1, r)

os.environ.pop('NINEBOT_ACCOUNTS', None)
print()
print('总体:', 'PASS' if ok else 'FAIL')
sys.exit(0 if ok else 1)
