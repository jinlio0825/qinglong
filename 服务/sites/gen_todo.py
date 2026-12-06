# -*- coding: utf-8 -*-
"""生成「不需 code 的待适配站点」清单表格

数据源：sites.yaml
输出：服务/sites/TODO_NOCODE.md
状态自动来自 status 字段，完成适配后重跑本脚本即可刷新标注。
"""
import io
import os
import sys
import json

sys.path.insert(0, '服务/registry')
from build import parse_yaml

YAML = '服务/registry/sites.yaml'
OUT = '服务/sites/TODO_NOCODE.md'
NAME_IDX = '采集/清单/_archive/中间数据/_站点名权威.json'

doc = parse_yaml(io.open(YAML, encoding='utf-8').read())
sites = doc['sites']

# 站点名 -> 脚本绝对路径
NAME2PATH = {}
try:
    nm = json.load(io.open(NAME_IDX, encoding='utf-8'))
    for rel, site in nm.items():
        full = os.path.join('采集', rel.replace('\\', '/'))
        NAME2PATH.setdefault(site, full)
except Exception as e:
    print('[警告] 无法读取站点名映射: %s' % e)

ALIAS = {
    '极氪': ['极氪App', '极氪签到'],
    '滴滴': ['滴滴出行', '滴滴打车'],
    '微信读书': ['微信读书', 'WeRead · Cookie捕获'],
    '麦当劳': ['麦当劳', '麦门认证机'],
    '领克': ['领克App', '领克'],
    '海澜之家': ['海澜之家', '海澜之家-游戏'],
    '鸿星尔克': ['鸿星尔克', '二课'],
    '七彩虹': ['七彩虹', '多彩商城'],
    'Epic免费游戏': ['Epic免费游戏', 'Epic每周限免'],
    '爱奇艺': ['爱奇艺', 'iqiyi'],
    '塔斯汀': ['塔斯汀'],
    '伊利': ['伊利QQ星'],
}


def src_of(s):
    """返回源脚本文件名"""
    for p in (s.get('source') or []):
        return os.path.basename(p.replace('\\', '/'))
    for name in ALIAS.get(s['name'], [s['name']]):
        p = NAME2PATH.get(name)
        if p:
            return os.path.basename(p)
    return '—'


CAT_NAME = {'B': 'B 出行', 'C': 'C 网盘', 'D': 'D 茶饮', 'E': 'E 论坛',
            'F': 'F 品牌', 'G': 'G 情报', 'H': 'H 其他'}
AUTH_CN = {'token': 'Token', 'cookie': 'Cookie', 'password': '账号密码',
           'qrcode': '扫码', 'client': '客户端凭据', 'appid': 'AppID',
           'refreshtoken': 'RefreshToken', 'none': '无'}


def auth_str(s):
    return '/'.join(AUTH_CN.get(a, a) for a in s['auth'])


def sort_key(s):
    return (s['difficulty'], s['category'], s['name'])


# 筛选：排除 dropped/merged，排除需要 code 的
pool = [s for s in sites if s['status'] in ('todo', 'adapted')
        and 'code' not in (s.get('auth') or [])]
done = sorted([s for s in pool if s['status'] == 'adapted'], key=sort_key)
left = sorted([s for s in pool if s['status'] == 'todo'], key=sort_key)
code_pending = [s for s in sites if s['status'] == 'todo'
                and 'code' in (s.get('auth') or [])]

from collections import Counter
cnt = Counter(s['difficulty'] for s in left)

o = []
o.append('# 不需 code 服务的待适配清单\n')
o.append('> **数据源**：`服务/registry/sites.yaml`　**生成**：`python 服务/sites/gen_todo.py`')
o.append('> 完成适配并更新注册表后，重跑本脚本即可刷新标注，无需手工维护。\n')

o.append('## 进度\n')
o.append('| 项 | 数量 |')
o.append('|---|---:|')
o.append('| 不需 code 总数 | %d |' % len(pool))
o.append('| ✅ 已完成 | %d |' % len(done))
o.append('| ⬜ 待办 | %d |' % len(left))
o.append('| 需 code（另计，来源未解决） | %d |\n' % len(code_pending))

o.append('## ⬜ 待办（%d 站）\n' % len(left))
o.append('按难度升序。难度越低越容易落地。\n')
o.append('| # | 状态 | 站点 | 分类 | 难度 | 凭据 | 源脚本 |')
o.append('|---:|---|---|---|---:|---|---|')
for i, s in enumerate(left, 1):
    o.append('| %d | ⬜ | %s | %s | %d | %s | `%s` |'
             % (i, s['name'], CAT_NAME[s['category']], s['difficulty'],
                auth_str(s), src_of(s)))
o.append('')

o.append('## ✅ 已完成（%d 站）\n' % len(done))
o.append('| # | 状态 | 站点 | 分类 | 难度 | 凭据 | 脚本 |')
o.append('|---:|---|---|---|---:|---|---|')
for i, s in enumerate(done, 1):
    o.append('| %d | ✅ | %s | %s | %d | %s | `%s` |'
             % (i, s['name'], CAT_NAME[s['category']], s['difficulty'],
                auth_str(s), s.get('local_script', '')))
o.append('')

o.append('## 待办难度分布\n')
o.append('| 难度 | 数量 | 说明 |')
o.append('|---:|---:|---|')
desc = {1: '单次请求即可', 2: '多接口串联',
        3: '需签名/加密或扫码', 4: '需客户端凭据或强风控',
        5: '多子系统，成本高'}
for d in sorted(cnt):
    o.append('| %d | %d | %s |' % (d, cnt[d], desc.get(d, '')))
o.append('')

io.open(OUT, 'w', encoding='utf-8').write('\n'.join(o))
print('生成 %s' % OUT)
print('不需 code：总 %d / 已完成 %d / 待办 %d' % (len(pool), len(done), len(left)))
print('需 code 另计：%d' % len(code_pending))
print('待办难度分布：', dict(sorted(cnt.items())))
