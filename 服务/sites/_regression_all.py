# -*- coding: utf-8 -*-
"""全量回归：编译 + 运行所有站点测试（修正版，不用 shell）"""
import os
import subprocess
import sys
import glob

ok = True
ENV = {**os.environ, 'PYTHONIOENCODING': 'utf-8'}


def run(args, name):
    global ok
    try:
        r = subprocess.run(args, capture_output=True, text=True,
                           encoding='utf-8', errors='replace', env=ENV)
        out = (r.stdout or '') + (r.stderr or '')
        passed = r.returncode == 0
    except Exception as e:
        out, passed = str(e), False
    if not passed:
        ok = False
    print(('  OK   ' if passed else '  FAIL ') + name)
    if not passed:
        for line in out.split('\n'):
            s = line.strip()
            if s.startswith('FAIL') or 'Traceback' in s or 'Error' in s:
                print('        ' + s[:110])
    return passed


print('== 语法编译检查 ==')
for f in sorted(glob.glob('服务/sites/*.py') + glob.glob('服务/code_server/*.py')
                + glob.glob('服务/registry/*.py')):
    base = os.path.basename(f)
    if base.startswith('_test') or base.startswith('_regression'):
        continue
    r = subprocess.run([sys.executable, '-m', 'py_compile', f],
                       capture_output=True, env=ENV)
    good = r.returncode == 0
    if not good:
        ok = False
    print(('  OK   ' if good else '  FAIL ') + base)

print('\n== 站点测试 ==')
tests = [f for f in sorted(glob.glob('服务/sites/_test_*.py'))
         if not f.endswith('_testlib.py')]
if not tests:
    print('  (无站点测试)')
for f in tests:
    run([sys.executable, f], os.path.basename(f))

print('\n== code 服务测试 ==')
run([sys.executable, '服务/code_server/test_e2e.py'], 'code_server E2E')
run([sys.executable, '服务/code_server/test_compat.py'], '协议兼容')

print('\n== 注册表校验 ==')
run([sys.executable, '服务/registry/build.py', '--check'], 'sites.yaml 校验')

print()
print('=' * 50)
print('全量回归:', 'PASS' if ok else 'FAIL')
sys.exit(0 if ok else 1)
