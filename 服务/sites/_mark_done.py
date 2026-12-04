# -*- coding: utf-8 -*-
"""把已适配站点更新进 sites.yaml：status=adapted + local_script"""
import io
import re
import sys
import os

YAML = '服务/registry/sites.yaml'

# 站点 id -> (脚本路径, 备注)
DONE = {
    'ninebot': ('服务/sites/ninebot.py', '已适配，mock 分支测试通过'),
    'nissin': ('服务/sites/nissin.py', '已适配，mock 分支测试通过'),
    'crt_ole': ('服务/sites/crv_ole.py', '已适配，mock 分支测试通过'),
    'crt_wx': ('服务/sites/crv_wx.py', '已适配，加密链路 21 项测试通过'),
    'kinder': ('服务/sites/kinder.py', '已适配，mock 分支测试通过'),
    'haitian': ('服务/sites/haday.py', '已适配，mock 分支测试通过'),
    'jindian': ('服务/sites/jindian.py', '已适配，mock 分支测试通过'),
    'nestle': ('服务/sites/nestle.py', '已适配，mock 分支测试通过'),
    'midea': ('服务/sites/midea.py', '已适配，mock 分支测试通过'),
    'jlc': ('服务/sites/jlc.py', '已适配，mock 分支测试通过'),
    'naixue': ('服务/sites/naixue.py', '已适配，mock 分支测试通过'),
    'chagee': ('服务/sites/bwtea.py', '已适配，mock 分支测试通过'),
    'kuka': ('服务/sites/kuka.py', '已适配，mock 分支测试通过'),
    'dewu_forest': ('服务/sites/dewu.py', '已适配，签名与多凭据 27 项测试通过'),
    'epic': ('服务/sites/epic.py', '已适配，无需凭据，28 项测试通过'),
    'wps_benefits': ('服务/sites/wps_benefits.py', '已适配，三段式流程，23 项测试通过'),
    'weread': ('服务/sites/weread.py', '已适配，22 项测试通过'),
    'didi': ('服务/sites/didi.py', '已适配，26 项测试通过'),
    'csair': ('服务/sites/csair.py', '已适配，20 项测试通过'),
    'ly_tongcheng': ('服务/sites/ly_tongcheng.py', '已适配，18 项测试通过'),
    'tomato_king': ('服务/sites/tomato_king.py', '已适配，20 项测试通过'),
    'colorful': ('服务/sites/colorful.py', '已适配，28 项测试通过'),
    'mcdonalds': ('服务/sites/maimen.py', '已适配 MCP 协议，28 项测试通过'),
    'meituan': ('服务/sites/meituan.py', '已适配，19 项测试通过'),
    'zeekr': ('服务/sites/zeekr.py', '已适配，H5签名+6层编码，27 项测试通过'),
    'linli': ('服务/sites/linli.py', '已适配，AES-GCM+YYB取码，23 项测试通过'),
    'miniso': ('服务/sites/miniso.py', '已适配，AES-CBC+双签名，26 项测试通过'),
    'erke': ('服务/sites/erke.py', '已适配，MD5签名，21 项测试通过'),
    'lenovo': ('服务/sites/lenovo.py', '已适配，20 项测试通过'),
    'wps_task': ('服务/sites/wps_taskcenter.py', '已适配，RSA+AES双加密，21 项测试通过'),
    'crt_999': ('服务/sites/crv_999.py', '已适配，mock 分支测试通过'),
}


def main():
    s = io.open(YAML, encoding='utf-8').read()
    blocks = s.split('\n  - id: ')
    out = [blocks[0]]
    changed = []
    for b in blocks[1:]:
        sid = b.split('\n', 1)[0].strip()
        if sid in DONE:
            script, note = DONE[sid]
            # 必须是 todo 才改
            if re.search(r'^    status: todo$', b, flags=re.M):
                b = re.sub(r'^    status: todo$', '    status: adapted', b, flags=re.M)
                b = re.sub(r'^    notes: .*\n', '', b, flags=re.M)
                b = re.sub(r'^    local_script: .*\n', '', b, flags=re.M)
                b = b.rstrip('\n') + '\n    local_script: %s\n    notes: %s\n' % (script, note)
                changed.append(sid)
            else:
                print('[跳过] %s 当前不是 todo 状态' % sid)
        out.append(b)
    io.open(YAML, 'w', encoding='utf-8').write('\n  - id: '.join(out))
    print('已更新:', changed or '无')
    return 0


if __name__ == '__main__':
    sys.exit(main())
