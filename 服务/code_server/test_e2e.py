# -*- coding: utf-8 -*-
"""端到端验证 code 服务：模拟脚本的取码方式，验证协议契约"""
import json
import subprocess
import sys
import time
import urllib.request
import urllib.error

PORT = 18088   # 用非默认端口避免冲突
BASE = 'http://127.0.0.1:%d' % PORT


def http_get(path):
    try:
        with urllib.request.urlopen(BASE + path, timeout=5) as r:
            return r.status, json.loads(r.read().decode('utf-8'))
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read().decode('utf-8'))
    except Exception as e:
        return None, {'error': str(e)}


def http_post(path, obj):
    data = json.dumps(obj).encode('utf-8')
    req = urllib.request.Request(BASE + path, data=data,
                                 headers={'Content-Type': 'application/json'},
                                 method='POST')
    try:
        with urllib.request.urlopen(req, timeout=5) as r:
            return r.status, json.loads(r.read().decode('utf-8'))
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read().decode('utf-8'))
    except Exception as e:
        return None, {'error': str(e)}


def main():
    ok = True
    def chk(n, c, d=''):
        nonlocal ok
        print(('  OK   ' if c else '  FAIL ') + n + ((' | ' + str(d)) if d else ''))
        if not c:
            ok = False

    # 启动服务
    proc = subprocess.Popen(
        [sys.executable, '服务/code_server/server.py'],
        env={**__import__('os').environ, 'CODE_PORT': str(PORT)},
        stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    time.sleep(1.5)

    try:
        print('== 健康检查 ==')
        st, body = http_get('/health')
        chk('/health 返回 ok', st == 200 and body.get('ok') is True, body)

        print('== 无 code 时取码 ==')
        st, body = http_get('/login?appId=wxaaaaaaaaaaaaaaaa')
        chk('返回 err=1', body.get('err') == 1, body)

        print('== 上报 code ==')
        APPID = 'wxfc766f1e9a63b01f'
        CODE = '081TestCodeABC123'
        st, body = http_post('/report', {'appid': APPID, 'code': CODE})
        chk('上报成功', st == 200 and body.get('err') == 0, body)
        chk('accepted=True', body.get('accepted') is True, body)

        print('== 脚本取码（协议契约）==')
        st, body = http_get('/login?appId=' + APPID)
        chk('err=0', body.get('err') == 0, body)
        chk('code 一致', body.get('code') == CODE, body.get('code'))
        chk('字段名恰为 err/code', set(body.keys()) == {'err', 'code'}, list(body.keys()))

        print('== 重复上报去重 ==')
        st, body = http_post('/report', {'appid': APPID, 'code': CODE})
        chk('重复 code 被拒', body.get('accepted') is False, body)

        print('== 大小写 appId 兼容 ==')
        st, body = http_get('/login?appid=' + APPID)
        chk('小写 appid 也可取', body.get('err') == 0, body)

        print('== 缺参数 ==')
        st, body = http_get('/login')
        chk('缺 appId 返回 400', st == 400 and body.get('err') == 1, body)
        st, body = http_post('/report', {'appid': APPID})
        chk('缺 code 返回 400', st == 400 and body.get('err') == 1, body)

        print('== status ==')
        st, body = http_get('/status')
        chk('status 正常', st == 200 and body.get('err') == 0, str(body)[:80])
        info = body.get('data', {}).get(APPID, {})
        chk('含该 appid 记录', bool(info), info)

        print('== 404 ==')
        st, body = http_get('/nope')
        chk('未知路径 404', st == 404, st)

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
