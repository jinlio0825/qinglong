#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""code 服务 HTTP 端

协议（不可更改，139 个外部脚本依赖）:
    GET  /login?appId=wx...   -> {"err":0,"code":"..."} | {"err":1,"msg":"..."}
    POST /report              -> {"err":0}            body {"appid","code"}
    GET  /status[?appId=]     -> 各 appid 缓存状态
    GET  /health              -> {"ok":true}

工作模式:
    被动：只从缓存取；缓存没有就返回 err=1（需手动 POST /report）
    上游：配置 YYB_UPSTREAM 后，缓存没有自动向 YYB Go 拉取

只用标准库，无第三方依赖。
"""
import json
import os
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from store import CodeStore, YYBUpstream, mask

HOST = os.getenv('CODE_HOST', '0.0.0.0')
PORT = int(os.getenv('CODE_PORT', '8088'))

# 上游模式配置
YYB_BASE = (os.getenv('YYB_UPSTREAM') or '').strip()
YYB_REF = (os.getenv('YYB_REF') or '1').strip()
YYB_TOKEN = (os.getenv('YYB_TOKEN') or '').strip()

STORE = CodeStore()
UPSTREAM = YYBUpstream(YYB_BASE, YYB_REF, YYB_TOKEN) if YYB_BASE else None
START_AT = time.time()


class Handler(BaseHTTPRequestHandler):
    protocol_version = 'HTTP/1.1'

    def _json(self, obj, status=200):
        body = json.dumps(obj, ensure_ascii=False).encode('utf-8')
        self.send_response(status)
        self.send_header('Content-Type', 'application/json; charset=utf-8')
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, fmt, *args):
        sys.stderr.write('[%s] %s\n' % (time.strftime('%H:%M:%S'), fmt % args))

    def do_GET(self):
        u = urlparse(self.path)
        qs = parse_qs(u.query)

        if u.path == '/login':
            appid = (qs.get('appId') or qs.get('appid') or [''])[0].strip()
            if not appid:
                return self._json({'err': 1, 'msg': 'missing appId'}, 400)

            # 同一 appid 串行处理：避免并发时多个脚本抢到同一个一次性 code
            with STORE.appid_lock(appid):
                code = STORE.take(appid)
                err_msg = ''
                if not code and UPSTREAM:
                    raw, err_msg = UPSTREAM.fetch(appid)
                    if raw:
                        STORE.mark_upstream(appid)
                        code = raw

            if not code:
                msg = 'no usable code for %s' % appid
                if err_msg:
                    msg += ' (%s)' % err_msg
                return self._json({'err': 1, 'msg': msg})

            self.log_message('/login appId=%s -> %s', appid, mask(code))
            return self._json({'err': 0, 'code': code})

        if u.path == '/status':
            appid = (qs.get('appId') or [''])[0].strip() or None
            return self._json({
                'err': 0,
                'mode': 'upstream' if UPSTREAM else 'passive',
                'upstream': YYB_BASE or None,
                'data': STORE.status(appid),
            })

        if u.path == '/health':
            return self._json({'ok': True, 'uptime': int(time.time() - START_AT),
                               'mode': 'upstream' if UPSTREAM else 'passive'})

        return self._json({'err': 1, 'msg': 'not found'}, 404)

    def do_POST(self):
        u = urlparse(self.path)
        if u.path != '/report':
            return self._json({'err': 1, 'msg': 'not found'}, 404)

        try:
            n = int(self.headers.get('Content-Length') or 0)
            raw = self.rfile.read(n) if n else b''
            data = json.loads(raw.decode('utf-8') or '{}')
        except Exception as e:
            return self._json({'err': 1, 'msg': 'bad json: %s' % e}, 400)

        appid = (data.get('appid') or data.get('appId') or '').strip()
        code = (data.get('code') or '').strip()
        ttl = data.get('ttl')

        if not appid or not code:
            return self._json({'err': 1, 'msg': 'appid and code required'}, 400)

        accepted = STORE.put(appid, code, int(ttl) if ttl else None)
        self.log_message('/report appId=%s code=%s accepted=%s',
                         appid, mask(code), accepted)
        return self._json({'err': 0, 'accepted': accepted})


def sweeper():
    while True:
        time.sleep(30)
        n = STORE.sweep()
        if n:
            sys.stderr.write('[sweep] removed %d expired codes\n' % n)


def main():
    t = threading.Thread(target=sweeper, daemon=True)
    t.start()
    srv = ThreadingHTTPServer((HOST, PORT), Handler)

    print('code server listening on %s:%d' % (HOST, PORT))
    if UPSTREAM:
        print('  模式: 上游（YYB Go: %s, ref=%s）' % (YYB_BASE, YYB_REF))
    else:
        print('  模式: 被动（仅接收 POST /report 上报）')
        print('  如需自动取码，配置 YYB_UPSTREAM=<YYB地址> 后重启')
    print('  脚本侧配置: CODE_SERVER=<本机IP>:%d' % PORT)

    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print('\nshutdown')


if __name__ == '__main__':
    main()
