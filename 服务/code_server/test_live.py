# -*- coding: utf-8 -*-
"""真实链路验证：适配层 → YYB Go → 微信

需要本机 YYB 正在运行。若 YYB 未运行则跳过（不算失败）。
"""
import json
import os
import subprocess
import sys
import time
import urllib.request
import urllib.error

PORT = 18092
BASE = 'http://127.0.0.1:%d' % PORT
YYB = 'http://127.0.0.1:8000'
APPID = 'wx4080846d0cec2fd5'   # 益禾堂

ok = True
skipped = False


def chk(n, c, d=''):
    global ok
    print(('  OK   ' if c else '  FAIL ') + n + ((' | ' + str(d)) if d else ''))
    if not c:
        ok = False


def get(url):
    try:
        with urllib.request.urlopen(url, timeout=20) as r:
            return r.status, json.loads(r.read().decode())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read().decode())
    except Exception as e:
        return None, {'error': str(e)}


def yyb_alive():
    try:
        with urllib.request.urlopen(YYB + '/health', timeout=5) as r:
            return r.status == 200
    except Exception:
        return False


def main():
    global skipped
    print('== 前置检查 ==')
    if not yyb_alive():
        print('  SKIP  YYB Go 未运行（%s），跳过真实链路验证' % YYB)
        skipped = True
        return 0
    chk('YYB Go 在线', True)

    # 起适配层（上游模式）
    env = {**os.environ,
           'CODE_PORT': str(PORT),
           'YYB_UPSTREAM': YYB,
           'YYB_REF': '1'}
    proc = subprocess.Popen([sys.executable, '服务/code_server/server.py'],
                            env=env, stdout=subprocess.PIPE,
                            stderr=subprocess.PIPE)
    time.sleep(1.8)

    try:
        print('== 适配层健康 ==')
        st, b = get(BASE + '/health')
        chk('在线', st == 200 and b.get('ok') is True, b)
        chk('上游模式', b.get('mode') == 'upstream', b.get('mode'))

        print('== 真实取码（适配层 → YYB → 微信）==')
        st, b = get(BASE + '/login?appId=' + APPID)
        chk('err=0', b.get('err') == 0, b)
        code = b.get('code') or ''
        chk('拿到 code', len(code) >= 16, code)
        chk('code 格式像微信 code', code and code[0].isdigit(), code)
        chk('返回字段恰为 err/code', set(b.keys()) == {'err', 'code'}, list(b.keys()))

        print('== 缓存生效 ==')
        st, b2 = get(BASE + '/login?appId=' + APPID)
        chk('第二次同一 code（缓存）', b2.get('code') == code, b2.get('code'))

        print('取到的 code: %s' % code)

    finally:
        proc.terminate()
        try:
            proc.wait(timeout=3)
        except Exception:
            proc.kill()

    print()
    print('总体:', 'PASS' if ok else 'FAIL')
    return 0 if ok else 1


if __name__ == '__main__':
    sys.exit(main())
