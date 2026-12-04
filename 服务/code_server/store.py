#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""code 服务 —— 缓存与分发微信小程序临时 code

两种工作模式：
  1. 被动模式（默认）：只接收 POST /report 上报，供手动补 code
  2. 上游模式：配置 YYB_UPSTREAM 后，取码时自动向 YYB Go 拉取

协议见 服务/docs/code_server.md。
"""
import threading
import time
import json
import urllib.request
import urllib.error
from collections import defaultdict, deque

# code 有效期 5 分钟，留 60 秒安全余量
CODE_TTL = 300
SAFE_MARGIN = 60
MAX_PER_APPID = 5


class CodeStore:
    """按 appid 分桶的 code 缓存，线程安全。

    code 是一次性的：take() 取走即从缓存移除，不会再分发第二次。
    """

    def __init__(self, ttl=CODE_TTL, margin=SAFE_MARGIN, cap=MAX_PER_APPID):
        self._lock = threading.Lock()
        self._appid_locks = defaultdict(threading.Lock)
        self._global_lock = threading.Lock()
        self._ttl = ttl
        self._margin = margin
        self._cap = cap
        self._buckets = defaultdict(deque)
        self._stats = defaultdict(lambda: {'reported': 0, 'served': 0,
                                           'expired': 0, 'upstream': 0})

    def appid_lock(self, appid):
        """取该 appid 的互斥锁，用于「查缓存→拉上游→写缓存」原子化"""
        with self._global_lock:
            return self._appid_locks[appid]

    # ---------- 写入 ----------
    def put(self, appid, code, ttl=None):
        if not appid or not code:
            return False
        expire = time.time() + (ttl or self._ttl)
        with self._lock:
            bucket = self._buckets[appid]
            if any(c == code for c, _ in bucket):
                return False
            bucket.append((code, expire))
            while len(bucket) > self._cap:
                bucket.popleft()
            self._stats[appid]['reported'] += 1
        return True

    # ---------- 读取 ----------
    def take(self, appid, consume=True):
        """取一个可用 code

        consume=True 时取走即从缓存移除 —— 微信 code 是**一次性**的，
        同一个 code 第二次提交必然返回 "code been used"，
        因此默认取走即删，避免重复下发已失效的 code。
        """
        now = time.time()
        with self._lock:
            bucket = self._buckets.get(appid)
            if not bucket:
                return None
            while bucket:
                code, expire = bucket[0]
                if expire - now <= self._margin:
                    bucket.popleft()
                    self._stats[appid]['expired'] += 1
                    continue
                if consume:
                    bucket.popleft()
                self._stats[appid]['served'] += 1
                return code
            return None

    def mark_upstream(self, appid):
        with self._lock:
            self._stats[appid]['upstream'] += 1

    # ---------- 维护 ----------
    def sweep(self):
        now = time.time()
        removed = 0
        with self._lock:
            for appid in list(self._buckets):
                bucket = self._buckets[appid]
                keep = deque()
                for code, expire in bucket:
                    if expire - now > self._margin:
                        keep.append((code, expire))
                    else:
                        removed += 1
                        self._stats[appid]['expired'] += 1
                if keep:
                    self._buckets[appid] = keep
                else:
                    del self._buckets[appid]
        return removed

    # ---------- 观测 ----------
    def status(self, appid=None):
        now = time.time()
        with self._lock:
            appids = [appid] if appid else list(self._buckets)
            out = {}
            for a in appids:
                bucket = self._buckets.get(a, deque())
                usable = [(c, e) for c, e in bucket if e - now > self._margin]
                out[a] = {
                    'usable': len(usable),
                    'total': len(bucket),
                    'nearest_expire_in': (min((e for _, e in usable), default=0) - now
                                          if usable else 0),
                    **self._stats.get(a, {}),
                }
            return out


def mask(code):
    if not code:
        return ''
    return code[:6] + '***'


class YYBUpstream:
    """YYB Go 上游取码

    协议：POST {base}/wxapp/getCode
         {"ref": "<账号ID>", "app_id": "<appid>"}
         Authorization: Bearer <token>（配置了 YYB_TOKEN 时）
    返回：{"code": "..."} 或 {"data": {"code": "..."}}
    """

    def __init__(self, base, ref, token='', timeout=25):
        self.base = base.rstrip('/')
        self.ref = str(ref)
        self.token = token
        self.timeout = timeout

    def fetch(self, appid):
        """返回 (code, error)"""
        body = json.dumps({'ref': self.ref, 'app_id': appid}).encode('utf-8')
        headers = {'Content-Type': 'application/json'}
        if self.token:
            headers['Authorization'] = 'Bearer %s' % self.token

        url = self.base + '/wxapp/getCode'
        req = urllib.request.Request(url, data=body, headers=headers,
                                     method='POST')
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as r:
                raw = r.read().decode('utf-8', 'replace')
        except urllib.error.HTTPError as e:
            detail = ''
            try:
                detail = e.read().decode('utf-8', 'replace')[:200]
            except Exception:
                pass
            if e.code == 401:
                return None, 'YYB 协议令牌错误(401)'
            if e.code == 409:
                return None, 'YYB 账号需重新扫码(409)'
            return None, 'YYB HTTP %d %s' % (e.code, detail)
        except Exception as e:
            return None, 'YYB 连接失败: %s' % type(e).__name__

        try:
            d = json.loads(raw)
        except Exception:
            return None, 'YYB 返回非 JSON'

        # YYB 实际返回结构（v0.3.15）：
        # {"code":0,"msg":"success","data":{"account":{...},"openid":"...",
        #   "result":{"code":"0c1Zp...","errMsg":"login:ok"}}}
        # 注意：顶层 code 是业务状态码（0=成功），不是微信 code
        def _extract(obj, depth=0):
            if not isinstance(obj, dict) or depth > 3:
                return None
            # 微信 code 通常是 32 位、以 0 或数字开头
            for key in ('code',):
                v = obj.get(key)
                if isinstance(v, str) and len(v) >= 16 and v != '0':
                    return v
            # 优先挖 result -> data 等嵌套
            for key in ('result', 'data', 'wx_code', 'login_code'):
                got = _extract(obj.get(key), depth + 1)
                if got:
                    return got
            return None

        # 顶层 code=0 表示成功，先校验
        top = d.get('code')
        if top not in (0, '0', None):
            return None, 'YYB 业务失败: %s' % (d.get('msg') or top)

        code = _extract(d)
        if not code:
            msg = d.get('msg') or d.get('message') or str(d)[:140]
            return None, 'YYB 未返回 code: %s' % msg
        return code, None
