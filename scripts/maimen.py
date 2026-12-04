# -*- coding: utf-8 -*-
"""
name: 麦当劳 MCP 领券+抽奖
cron: 20 10 * * *

麦当劳「麦门认证机」：通过 MCP（Model Context Protocol）协议领券、抽奖、查活动。
不是普通 REST 接口，而是 JSON-RPC over HTTP。

功能:
1. MCP 握手 (initialize + notifications/initialized)
2. 查询账户 (query-my-account)
3. 领券闭环：available-coupons → auto-bind-coupons → query-my-coupons
4. 抽奖：query-lottery-info → draw-lottery
5. 活动日历 (campaign-calendar)

依赖: pip install requests

环境变量:
    MAIMEN_TOKENS   必填, 多账号用换行或 & 分隔
        格式: MCP Bearer Token

    可选:
    MAIMEN_MCP_URL  默认 https://mcp.mcd.cn/mcp-servers/mcd-mcp

    获取方式:
        抓包「麦当劳」相关 MCP 请求，取请求头 authorization
        的 Bearer 后部分（或 App 内「麦门」入口的凭证）

示例:
    export MAIMEN_TOKENS="eyJhbGciOi..."

注意:
    MCP 服务端可能返回 SSE 流（text/event-stream），脚本做了兼容解析。
"""

import os
import sys
import json
import time
import random
import traceback

try:
    import requests
except ImportError:
    print('缺少依赖: pip install requests')
    sys.exit(1)

SITE_NAME = '麦当劳'
ENV_KEY = 'MAIMEN_TOKENS'
MCP_URL = os.getenv('MAIMEN_MCP_URL',
                    'https://mcp.mcd.cn/mcp-servers/mcd-mcp')
PROTOCOL = '2024-11-05'
CLIENT = {'name': 'maimen-signin', 'version': '1.0'}
TIMEOUT = 30

# MCP 工具名（来自源脚本 TOOL 常量）
TOOL = {
    'time': 'now-time-info',
    'account': 'query-my-account',
    'available': 'available-coupons',
    'bind': 'auto-bind-coupons',
    'wallet': 'query-my-coupons',
    'lotteryInfo': 'query-lottery-info',
    'draw': 'draw-lottery',
    'campaign': 'campaign-calendar',
}


def notify(title, content):
    try:
        from notify import send
        send(title, content)
    except Exception:
        print('[通知] 未加载 notify 模块，跳过')


def mask(s):
    s = str(s or '')
    return s[:6] + '***' if len(s) > 10 else '***'


def parse_accounts(raw):
    out = []
    for line in raw.replace('&', '\n').split('\n'):
        line = line.strip()
        if line.lower().startswith('bearer '):
            line = line[7:].strip()
        if line:
            out.append(line)
    return out


def decode_body(text):
    """兼容 JSON 与 SSE（data: {...}）两种响应"""
    if not text:
        return None
    t = text.strip()
    if t.startswith('{') or t.startswith('['):
        try:
            return json.loads(t)
        except Exception:
            return None
    # SSE: 逐行找 data:
    for line in t.split('\n'):
        line = line.strip()
        if line.startswith('data:'):
            payload = line[5:].strip()
            if payload and payload != '[DONE]':
                try:
                    return json.loads(payload)
                except Exception:
                    continue
    return None


class MCP:
    """极简 MCP 客户端"""

    def __init__(self, token):
        self.token = token
        self.session_id = None
        self.seq = 0
        self.s = requests.Session()
        self.s.trust_env = False

    def headers(self):
        h = {
            'content-type': 'application/json',
            'accept': 'application/json, text/event-stream',
            'authorization': 'Bearer %s' % self.token,
            'user-agent': 'maimen-signin/1.0 (+qinglong)',
        }
        if self.session_id:
            h['mcp-session-id'] = self.session_id
        return h

    def rpc(self, method, params=None, notify_mode=False):
        body = {'jsonrpc': '2.0', 'method': method, 'params': params or {}}
        if not notify_mode:
            self.seq += 1
            body['id'] = self.seq

        r = self.s.post(MCP_URL, headers=self.headers(), json=body, timeout=TIMEOUT)
        sid = r.headers.get('mcp-session-id') or r.headers.get('Mcp-Session-Id')
        if sid:
            self.session_id = str(sid)
        if notify_mode:
            return None
        if r.status_code >= 400:
            raise RuntimeError('MCP HTTP %d: %s' % (r.status_code, r.text[:120]))
        data = decode_body(r.text)
        if data is None:
            raise RuntimeError('MCP 响应无法解析: %s' % r.text[:120])
        if data.get('error'):
            err = data['error']
            raise RuntimeError('MCP 错误: %s'
                               % (err.get('message') if isinstance(err, dict) else err))
        return data.get('result')

    def connect(self):
        self.rpc('initialize', {
            'protocolVersion': PROTOCOL,
            'capabilities': {},
            'clientInfo': CLIENT,
        })
        try:
            self.rpc('notifications/initialized', {}, notify_mode=True)
        except Exception:
            pass

    def call(self, name, args=None):
        """调用工具，返回 (纯文本, 解析后的JSON或None)"""
        result = self.rpc('tools/call', {'name': name, 'arguments': args or {}})
        content = (result or {}).get('content') or []
        texts = [c.get('text', '') for c in content
                 if isinstance(c, dict) and isinstance(c.get('text'), str)]
        text = '\n'.join(texts).strip()
        if (result or {}).get('isError'):
            raise RuntimeError('%s 返回错误: %s' % (name, text[:160]))
        return text, parse_tool_json(text)

    def close(self):
        try:
            self.s.close()
        except Exception:
            pass


def parse_tool_json(text):
    """工具文本里通常带 ## Original Response + 原始 JSON"""
    if not text:
        return None
    if '## Original Response' in text:
        tail = text.split('## Original Response', 1)[1].strip()
    else:
        tail = text.strip()
    try:
        return json.loads(tail)
    except Exception:
        pass
    # 尝试截取第一个完整的 JSON 对象
    for i, ch in enumerate(tail):
        if ch in '{[':
            for j in range(len(tail), i, -1):
                try:
                    return json.loads(tail[i:j])
                except Exception:
                    continue
            break
    return None


def run_account(token, index):
    client = MCP(token)
    lines, ok = [], True
    try:
        # 1. 握手
        time.sleep(random.uniform(0.5, 1.2))
        client.connect()
        lines.append('MCP: 握手成功')

        # 2. 账户
        time.sleep(random.uniform(0.6, 1.2))
        try:
            txt, js = client.call(TOOL['account'])
            name = ''
            pts = ''
            if isinstance(js, dict):
                d = js.get('data') if isinstance(js.get('data'), dict) else js
                name = d.get('nickName') or d.get('name') or d.get('userName') or ''
                pts = d.get('points') or d.get('integral') or ''
            bits = []
            if name:
                bits.append(str(name))
            if pts != '':
                bits.append('积分 %s' % pts)
            lines.append('账户: ' + (' / '.join(bits) if bits else '已连接'))
        except Exception as e:
            lines.append('账户: %s' % str(e)[:80])

        # 3. 领券闭环
        time.sleep(random.uniform(0.8, 1.5))
        claimed = 0
        try:
            _, avail = client.call(TOOL['available'])
            cnt = 0
            if isinstance(avail, dict):
                lst = avail.get('data') or avail.get('coupons') or avail.get('list') or []
                cnt = len(lst) if isinstance(lst, list) else 0
            if cnt == 0:
                lines.append('领券: 暂无可领券')
            else:
                time.sleep(random.uniform(1, 1.8))
                _, bind = client.call(TOOL['bind'])
                claimed = cnt
                success = True
                if isinstance(bind, dict):
                    success = bind.get('success', True) is not False
                lines.append('领券: %s（可领 %d 张）'
                             % ('成功' if success else '失败', cnt))
                if not success:
                    ok = False
        except Exception as e:
            lines.append('领券: %s' % str(e)[:80])

        # 4. 抽奖
        time.sleep(random.uniform(1, 1.8))
        try:
            _, info = client.call(TOOL['lotteryInfo'])
            times = 0
            if isinstance(info, dict):
                d = info.get('data') if isinstance(info.get('data'), dict) else info
                times = d.get('remainTimes') or d.get('times') or d.get('chances') or 0
            if not times:
                lines.append('抽奖: 无可用次数')
            else:
                _, draw = client.call(TOOL['draw'])
                prize = ''
                if isinstance(draw, dict):
                    d = draw.get('data') if isinstance(draw.get('data'), dict) else draw
                    prize = d.get('prizeName') or d.get('name') or d.get('award') or ''
                lines.append('抽奖: 成功 %s' % prize)
        except Exception as e:
            lines.append('抽奖: %s' % str(e)[:80])

        return ok, '\n'.join(lines)

    except Exception as e:
        return False, '异常 %s: %s' % (type(e).__name__, e)
    finally:
        client.close()


def main():
    raw = (os.getenv(ENV_KEY) or '').strip()
    if not raw:
        print('未配置环境变量 %s，退出' % ENV_KEY)
        return 0
    accounts = parse_accounts(raw)
    if not accounts:
        print('没有有效账号配置')
        return 1

    print('%s：共 %d 个账号\n' % (SITE_NAME, len(accounts)))
    results, ok_cnt = [], 0
    for i, tk in enumerate(accounts, 1):
        good, msg = run_account(tk, i)
        ok_cnt += 1 if good else 0
        block = '账号%d [%s]\n%s' % (i, mask(tk), msg)
        results.append(block)
        print(block + '\n')

    summary = '%s：成功 %d/%d\n\n%s' % (SITE_NAME, ok_cnt, len(accounts),
                                        '\n\n'.join(results))
    print(summary)
    notify(SITE_NAME, summary)
    return 0 if ok_cnt == len(accounts) else 1


if __name__ == '__main__':
    try:
        sys.exit(main())
    except Exception:
        traceback.print_exc()
        sys.exit(1)
