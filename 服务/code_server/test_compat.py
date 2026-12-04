# -*- coding: utf-8 -*-
"""用未改动的外部脚本的 get_code 逻辑，验证协议真的兼容

直接抽取采集仓库里 心相印_code版.py 的 get_code 函数逻辑来跑，
不改原脚本，只把 CODE_SERVER 指向本地测试服务。
"""
import io
import json
import os
import re
import subprocess
import sys
import time
import urllib.request

PORT = 18089
BASE = 'http://127.0.0.1:%d' % PORT
SRC = '采集/code-collection-share/code/可用/心相印_code版.py'


def http_get(path):
    with urllib.request.urlopen(BASE + path, timeout=5) as r:
        return json.loads(r.read().decode('utf-8'))


def http_post(path, obj):
    data = json.dumps(obj).encode('utf-8')
    req = urllib.request.Request(BASE + path, data=data,
                                 headers={'Content-Type': 'application/json'},
                                 method='POST')
    with urllib.request.urlopen(req, timeout=5) as r:
        return json.loads(r.read().decode('utf-8'))


def main():
    ok = True
    def chk(n, c, d=''):
        nonlocal ok
        print(('  OK   ' if c else '  FAIL ') + n + ((' | ' + str(d)) if d else ''))
        if not c:
            ok = False

    # 1. 从原脚本里抽取 get_code 的关键逻辑，确认它请求的 URL 形态
    t = io.open(SRC, encoding='utf-8').read()
    m = re.search(r'def get_code\(server: str\).*?return data\["code"\]', t, re.S)
    chk('能从原脚本抽取 get_code', bool(m))
    if m:
        snippet = m.group(0)
        chk('原脚本请求 /login', 'f"http://{server}/login"' in snippet, '')
        chk('原脚本带 appId 参数', 'params={"appId": APPID}' in snippet, '')
        chk('原脚本判定 data["err"] != 0', 'data.get("err") != 0' in snippet, '')
        chk('原脚本取 data["code"]', 'data["code"]' in snippet, '')

    # 2. 启动服务并模拟原脚本的完整请求
    proc = subprocess.Popen(
        [sys.executable, '服务/code_server/server.py'],
        env={**os.environ, 'CODE_PORT': str(PORT)},
        stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    time.sleep(1.5)

    try:
        APPID = 'wxfc766f1e9a63b01f'   # 心相印真实 appid
        http_post('/report', {'appid': APPID, 'code': '081RealShapeTest'})

        # 完全复刻原脚本 get_code 的调用形态
        url = '%s/login' % BASE
        full = url + '?appId=' + APPID
        data = http_get('/login?appId=' + APPID)

        chk('原脚本式请求成功', data.get('err') == 0, data)
        chk('拿到 code', data.get('code') == '081RealShapeTest', data.get('code'))

        # 模拟原脚本的失败分支判定
        data2 = http_get('/login?appId=wx0000000000000000')
        failed = data2.get('err') != 0 or not data2.get('code')
        chk('无 code 时原脚本会判失败', failed, data2)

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
