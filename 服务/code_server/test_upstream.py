# -*- coding: utf-8 -*-
"""code 服务上游模式测试：模拟 YYB Go，验证转译链路"""
import json
import os
import subprocess
import sys
import time
import threading
import urllib.request
import urllib.error
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

PORT = 18090        # code_server
UP_PORT = 18091     # 假 YYB
BASE = 'http://127.0.0.1:%d' % PORT

ok = True


def chk(n, c, d=''):
    global ok
    print(('  OK   ' if c else '  FAIL ') + n + ((' | ' + str(d)) if d else ''))
    if not c:
        ok = False


# ---------- 假 YYB 服务 ----------
class FakeYYB(BaseHTTPRequestHandler):
    protocol_version = 'HTTP/1.1'
    hits = []

    def log_message(self, *a):
        pass

    def do_POST(self):
        n = int(self.headers.get('Content-Length') or 0)
        body = json.loads(self.rfile.read(n).decode() or '{}')
        FakeYYB.hits.append({
            'path': self.path,
            'auth': self.headers.get('Authorization'),
            'body': body,
        })

        if self.path != '/wxapp/getCode':
            self._send(404, {'msg': 'not found'})
            return
        # 模拟令牌校验
        if self.headers.get('Authorization') != 'Bearer TESTTOKEN':
            self._send(401, {'msg': 'unauthorized'})
            return
        appid = body.get('app_id', '')
        if appid == 'wx_bad':
            self._send(502, {'msg': 'no code for this app'})
            return
        self._send(200, {'code': 'UPCODE_' + appid[-6:],
                         'data': {'code': 'UPCODE_' + appid[-6:]}})

    def _send(self, code, obj):
        b = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Content-Length', str(len(b)))
        self.end_headers()
        self.wfile.write(b)


def get(path):
    try:
        with urllib.request.urlopen(BASE + path, timeout=8) as r:
            return r.status, json.loads(r.read().decode())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read().decode())
    except Exception as e:
        return None, {'error': str(e)}


def post(path, obj):
    req = urllib.request.Request(BASE + path,
                                 data=json.dumps(obj).encode(),
                                 headers={'Content-Type': 'application/json'},
                                 method='POST')
    try:
        with urllib.request.urlopen(req, timeout=8) as r:
            return r.status, json.loads(r.read().decode())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read().decode())
    except Exception as e:
        return None, {'error': str(e)}


def main():
    # 起假 YYB
    yyb = ThreadingHTTPServer(('127.0.0.1', UP_PORT), FakeYYB)
    threading.Thread(target=yyb.serve_forever, daemon=True).start()

    # 起 code_server（上游模式）
    env = {**os.environ,
           'CODE_PORT': str(PORT),
           'YYB_UPSTREAM': 'http://127.0.0.1:%d' % UP_PORT,
           'YYB_REF': '42',
           'YYB_TOKEN': 'TESTTOKEN'}
    proc = subprocess.Popen([sys.executable, '服务/code_server/server.py'],
                            env=env, stdout=subprocess.PIPE,
                            stderr=subprocess.PIPE)
    time.sleep(1.8)

    try:
        print('== 健康检查 ==')
        st, b = get('/health')
        chk('/health ok', st == 200 and b.get('ok') is True, b)
        chk('模式为 upstream', b.get('mode') == 'upstream', b.get('mode'))

        print('== 上游自动取码 ==')
        APPID = 'wx4080846d0cec2fd5'
        st, b = get('/login?appId=' + APPID)
        chk('返回 err=0', b.get('err') == 0, b)
        chk('code 来自上游', b.get('code', '').startswith('UPCODE_'), b.get('code'))
        chk('字段名恰为 err/code', set(b.keys()) == {'err', 'code'}, list(b.keys()))

        print('== 转发参数正确 ==')
        h = FakeYYB.hits[-1]
        chk('路径为 /wxapp/getCode', h['path'] == '/wxapp/getCode', h['path'])
        chk('ref 正确', h['body'].get('ref') == '42', h['body'])
        chk('app_id 正确', h['body'].get('app_id') == APPID, h['body'])
        chk('携带 Bearer 令牌', h['auth'] == 'Bearer TESTTOKEN', h['auth'])

        print('== 缓存生效（第二次不再打上游）==')
        n_before = len(FakeYYB.hits)
        st, b2 = get('/login?appId=' + APPID)
        chk('第二次仍返回成功', b2.get('err') == 0, b2)
        chk('未新增上游请求', len(FakeYYB.hits) == n_before,
            '%d -> %d' % (n_before, len(FakeYYB.hits)))

        print('== 上游失败透传 ==')
        st, b3 = get('/login?appId=wx_bad')
        chk('失败返回 err=1', b3.get('err') == 1, b3)
        chk('错误信息含 YYB', 'YYB' in str(b3.get('msg')), b3.get('msg'))

        print('== status 显示模式 ==')
        st, b4 = get('/status')
        chk('mode=upstream', b4.get('mode') == 'upstream', b4.get('mode'))
        chk('含 upstream 地址', bool(b4.get('upstream')), b4.get('upstream'))
        chk('有 served 计数', any(v.get('served', 0) > 0
                                  for v in (b4.get('data') or {}).values()), b4.get('data'))

        print('== 手动上报仍然可用 ==')
        st, b5 = post('/report', {'appid': 'wx_manual', 'code': 'MANUAL123'})
        chk('上报成功', b5.get('err') == 0 and b5.get('accepted') is True, b5)
        st, b6 = get('/login?appId=wx_manual')
        chk('取到手动上报的 code', b6.get('code') == 'MANUAL123', b6)

    finally:
        proc.terminate()
        try:
            proc.wait(timeout=3)
        except Exception:
            proc.kill()
        yyb.shutdown()

    print()
    print('总体:', 'PASS' if ok else 'FAIL')
    return 0 if ok else 1


if __name__ == '__main__':
    sys.exit(main())
