# -*- coding: utf-8 -*-
"""麦当劳 MCP 测试：重点验证 JSON-RPC 与 SSE 解析"""
import os
import sys
import json
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _testlib import load, chk, summary

M = load('服务/sites/maimen.py', 'maimen')

print('== 账号解析 ==')
chk('单 token', len(M.parse_accounts('tk1')) == 1)
chk('剥离 Bearer', M.parse_accounts('Bearer abc')[0] == 'abc')
chk('& 分隔', len(M.parse_accounts('t1&t2')) == 2)

print('== 响应解析 ==')
chk('纯 JSON', M.decode_body('{"a":1}') == {'a': 1})
chk('SSE data 行', M.decode_body('event: message\ndata: {"b":2}\n') == {'b': 2})
chk('SSE [DONE] 忽略', M.decode_body('data: [DONE]\n') is None)
chk('空文本', M.decode_body('') is None)
chk('非法文本', M.decode_body('not json') is None)

print('== 工具文本解析 ==')
chk('纯 JSON 文本', M.parse_tool_json('{"x":1}') == {'x': 1})
chk('带 Original Response 标记',
    M.parse_tool_json('说明文字\n## Original Response\n{"y":2}') == {'y': 2})
chk('文本中嵌 JSON',
    M.parse_tool_json('前缀 {"z":3} 后缀') == {'z': 3})
chk('无 JSON 返回 None', M.parse_tool_json('纯文本无结构') is None)
chk('空返回 None', M.parse_tool_json('') is None)

print('== MCP 客户端（mock HTTP）==')

def mock_http(responses):
    """responses: {method: (text, headers_dict)}"""
    orig = M.requests.Session
    seen = []

    class R:
        def __init__(s, text, headers):
            s.text = text
            s.headers = headers
            s.status_code = 200
    class S:
        trust_env = True
        def post(s, url, headers=None, json=None, timeout=None):
            method = (json or {}).get('method', '')
            seen.append(method)
            text, hdr = responses.get(method, ('{}', {}))
            return R(text, hdr)
        def close(s): pass
    M.requests.Session = S
    return orig, seen

# 握手 + 工具调用
resp = {
    'initialize': (json.dumps({'jsonrpc': '2.0', 'id': 1,
                               'result': {'serverInfo': {'name': 'mcd'}}}),
                   {'mcp-session-id': 'sess-1'}),
    'notifications/initialized': ('', {}),
    'tools/call': (json.dumps({'jsonrpc': '2.0', 'id': 2,
                               'result': {'content': [
                                   {'type': 'text', 'text': '{"ok":true}'}]}}), {}),
}
o, seen = mock_http(resp)
try:
    c = M.MCP('tk')
    c.connect()
    ok_handshake = 'initialize' in seen and 'notifications/initialized' in seen
    chk('握手发出 initialize', ok_handshake, seen)
    chk('session id 已保存', c.session_id == 'sess-1', c.session_id)
    txt, js = c.call('query-my-account', {})
    chk('工具文本返回', txt == '{"ok":true}', txt)
    chk('工具 JSON 解析', js == {'ok': True}, js)
    c.close()
finally:
    M.requests.Session = o

# 服务端返回 error
resp2 = {
    'initialize': (json.dumps({'jsonrpc': '2.0', 'id': 1,
                               'result': {'serverInfo': {}}}), {}),
    'notifications/initialized': ('', {}),
    'tools/call': (json.dumps({'jsonrpc': '2.0', 'id': 2,
                               'error': {'message': 'token 无效'}}), {}),
}
o, _ = mock_http(resp2)
try:
    c = M.MCP('tk')
    c.connect()
    raised = False
    try:
        c.call('query-my-account', {})
    except RuntimeError as e:
        raised = 'token 无效' in str(e)
    chk('MCP error 正确抛出', raised)
    c.close()
finally:
    M.requests.Session = o

print('== 业务分支（mock 全流程）==')

def mock_full(handlers):
    """handlers: {tool_name: text}"""
    orig = M.requests.Session

    class R:
        def __init__(s, text):
            s.text = text
            s.headers = {}
            s.status_code = 200
    class S:
        trust_env = True
        def post(s, url, headers=None, json=None, timeout=None):
            body = json or {}
            import json as _json
            meth = body.get('method', '')
            if meth == 'initialize':
                return R(_json.dumps({'jsonrpc': '2.0', 'id': 1,
                                     'result': {'serverInfo': {}}}))
            if meth == 'notifications/initialized':
                return R('')
            tool = (body.get('params') or {}).get('name', '')
            return R(_json.dumps({'jsonrpc': '2.0', 'id': 2,
                                 'result': {'content': [
                                     {'type': 'text',
                                      'text': handlers.get(tool, '{"ok":true}')}]}}))
        def close(s): pass
    M.requests.Session = S
    return orig

# 有券 + 有抽奖次数
o = mock_full({
    'query-my-account': '{"data":{"nickName":"麦友","points":300}}',
    'available-coupons': '{"data":[{"id":1},{"id":2}]}',
    'auto-bind-coupons': '{"success":true}',
    'query-lottery-info': '{"data":{"remainTimes":2}}',
    'draw-lottery': '{"data":{"prizeName":"5元券"}}',
})
try:
    ok, msg = M.run_account('tk', 1)
finally:
    M.requests.Session = o
chk('全流程成功', ok, msg.replace('\n', ' / '))
chk('握手记录', 'MCP: 握手成功' in msg, msg.replace('\n', ' / '))
chk('显示昵称', '麦友' in msg, msg.replace('\n', ' / '))
chk('显示可领 2 张', '可领 2 张' in msg, msg.replace('\n', ' / '))
chk('抽奖有奖品', '5元券' in msg, msg.replace('\n', ' / '))

# 无券无抽奖
o = mock_full({
    'available-coupons': '{"data":[]}',
    'query-lottery-info': '{"data":{"remainTimes":0}}',
})
try:
    ok, msg = M.run_account('tk', 1)
finally:
    M.requests.Session = o
chk('无券提示', '暂无可领券' in msg, msg.replace('\n', ' / '))
chk('无抽奖次数提示', '无可用次数' in msg, msg.replace('\n', ' / '))

print('== 主流程 ==')
os.environ['MAIMEN_TOKENS'] = ''
chk('无配置返回 0', M.main() == 0)

os.environ['MAIMEN_TOKENS'] = 'tk'
o_run = M.run_account
M.run_account = lambda t, i: (True, 'ok')
chk('全成功返回 0', M.main() == 0)
M.run_account = lambda t, i: (False, 'bad')
chk('有失败返回 1', M.main() == 1)
M.run_account = o_run
os.environ.pop('MAIMEN_TOKENS', None)

sys.exit(summary())
