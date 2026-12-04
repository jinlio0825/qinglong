# -*- coding: utf-8 -*-
"""站点适配脚本的通用分支测试框架

用法: 在测试文件里导入本模块，用 mock_call 替换目标模块的 call 函数。
"""
import importlib.util
import sys

_ok = True
_results = []


def load(path, name='mod'):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def chk(name, cond, detail=''):
    global _ok
    line = ('  OK   ' if cond else '  FAIL ') + name
    if detail:
        line += ' | ' + str(detail)
    print(line)
    _results.append((name, cond))
    if not cond:
        _ok = False


def with_mock(mod, responses, fn):
    """把 mod.call 替换为按 url 子串匹配的假实现

    匹配规则：**最长子串优先**，避免 'User/Sign' 误匹配 'User/SignDays'。
    """
    orig = mod.call

    def fake(session, method, url, *args, **kw):
        best, best_len = None, -1
        for sub, resp in responses:
            if sub in url and len(sub) > best_len:
                best, best_len = resp, len(sub)
        if best is None:
            return {'code': -1, 'msg': 'no mock for ' + url}
        return best() if callable(best) else best

    mod.call = fake
    try:
        return fn()
    finally:
        mod.call = orig


def summary():
    total = len(_results)
    passed = sum(1 for _, c in _results if c)
    print()
    print('测试 %d 项，通过 %d 项' % (total, passed))
    print('总体:', 'PASS' if _ok else 'FAIL')
    return 0 if _ok else 1
