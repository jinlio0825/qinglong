#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""由 sites.yaml 生成三份清单产物，并强制校验。

用法:
    python 服务/registry/build.py           # 校验 + 生成
    python 服务/registry/build.py --check   # 仅校验，不写文件

产物:
    采集/清单/活动清单.md
    采集/清单/活动明细.md
    采集/清单/活动评审表.md
    采集/清单/活动评审表.csv

校验失败 → 非零退出码，不写任何文件。
"""
import io
import os
import re
import sys
import csv
import json

BASE = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..'))
REG = os.path.join(BASE, '服务', 'registry', 'sites.yaml')
OUT_DIR = os.path.join(BASE, '采集', '清单')

CAT_NAME = {'B': 'B 出行服务', 'C': 'C 网盘/会员权益', 'D': 'D 茶饮餐饮',
            'E': 'E 论坛保号', 'F': 'F 品牌积分', 'G': 'G 情报提醒',
            'H': 'H 其他品牌'}
CAT_ORDER = ['B', 'C', 'D', 'E', 'F', 'G', 'H']

AUTH_OK = {'code', 'token', 'cookie', 'password', 'qrcode',
           'client', 'appid', 'refreshtoken', 'none'}
STATUS_OK = {'adapted', 'todo', 'dropped', 'merged'}
CODE_SOURCE_OK = {'local', 'yyb', 'none'}

# ------------------------------------------------------------------
# 极简 YAML 解析（只支持本项目的受限子集，避免引入 PyYAML 依赖）
# ------------------------------------------------------------------
def parse_yaml(text):
    """解析 sites.yaml：顶层标量 + sites: 列表"""
    doc = {'sites': []}
    cur = None
    list_key = None
    for raw in text.split('\n'):
        line = raw.rstrip()
        if not line or line.lstrip().startswith('#'):
            continue
        # 顶层 key: value
        m = re.match(r'^(\w+):\s*(.*)$', line)
        if m and not line.startswith(' '):
            k, v = m.group(1), m.group(2)
            if k == 'sites' and not v:
                continue
            doc[k] = parse_scalar(v)
            continue
        # 列表项 "  - id: xxx"
        m = re.match(r'^  - (\w+):\s*(.*)$', line)
        if m:
            cur = {}
            doc['sites'].append(cur)
            list_key = None
            cur[m.group(1)] = parse_scalar(m.group(2))
            continue
        # 列表项内字段 "    key: value"
        m = re.match(r'^    (\w+):\s*(.*)$', line)
        if m and cur is not None:
            k, v = m.group(1), m.group(2)
            if v == '':
                list_key = k
                cur[k] = []
            else:
                cur[k] = parse_scalar(v)
                list_key = None
            continue
        # 列表项内的数组元素 "      - xxx"
        m = re.match(r'^      - (.*)$', line)
        if m and cur is not None and list_key:
            cur[list_key].append(parse_scalar(m.group(1)))
            continue
    return doc


def parse_scalar(v):
    v = v.strip()
    if not v:
        return ''
    if v.startswith('[') and v.endswith(']'):
        inner = v[1:-1].strip()
        if not inner:
            return []
        return [parse_scalar(x) for x in inner.split(',')]
    if re.fullmatch(r'-?\d+', v):
        return int(v)
    if v in ('true', 'false'):
        return v == 'true'
    return v.strip('"\'')


# ------------------------------------------------------------------
# 校验
# ------------------------------------------------------------------
def validate(doc):
    errs = []
    if doc.get('version') != 1:
        errs.append('version 必须为 1')
    sites = doc.get('sites') or []
    if not sites:
        errs.append('sites 为空')

    ids, names = set(), set()
    for i, s in enumerate(sites, 1):
        tag = s.get('id') or '#%d' % i
        for f in ('id', 'name', 'category', 'status', 'auth', 'difficulty', 'activities'):
            if f not in s or s[f] in ('', None, []):
                errs.append('[%s] 缺字段 %s' % (tag, f))
        sid = s.get('id', '')
        if sid and not re.fullmatch(r'[a-z0-9_]+', sid):
            errs.append('[%s] id 只能小写字母/数字/下划线' % tag)
        if sid in ids:
            errs.append('[%s] id 重复' % tag)
        ids.add(sid)

        nm = s.get('name')
        if nm in names:
            errs.append('[%s] name 重复：%s' % (tag, nm))
        names.add(nm)

        if s.get('category') not in CAT_ORDER:
            errs.append('[%s] category 非法：%s' % (tag, s.get('category')))
        if s.get('status') not in STATUS_OK:
            errs.append('[%s] status 非法：%s' % (tag, s.get('status')))
        if s.get('status') == 'merged' and not s.get('merged_into'):
            errs.append('[%s] status=merged 必须填 merged_into' % tag)
        if s.get('status') == 'dropped' and not s.get('notes'):
            errs.append('[%s] status=dropped 必须填 notes（剔除原因）' % tag)

        auth = s.get('auth')
        if not isinstance(auth, list) or not auth:
            errs.append('[%s] auth 必须是非空数组' % tag)
        else:
            for a in auth:
                if a not in AUTH_OK:
                    errs.append('[%s] auth 非法值：%s' % (tag, a))

        d = s.get('difficulty')
        if not isinstance(d, int) or not (1 <= d <= 5):
            errs.append('[%s] difficulty 必须 1-5 整数' % tag)

        acts = s.get('activities')
        if not isinstance(acts, list) or not acts:
            errs.append('[%s] activities 必须是非空数组' % tag)

        # 条件校验
        if s.get('status') == 'adapted':
            ls = s.get('local_script')
            if not ls:
                errs.append('[%s] status=adapted 必须填 local_script' % tag)
            elif not os.path.exists(os.path.join(BASE, ls)):
                errs.append('[%s] local_script 文件不存在：%s' % (tag, ls))
        if isinstance(auth, list) and 'code' in auth:
            cs = s.get('code_source')
            if not cs:
                errs.append('[%s] auth 含 code 但缺 code_source（local/yyb/none）' % tag)
            elif cs not in CODE_SOURCE_OK:
                errs.append('[%s] code_source 非法：%s' % (tag, cs))
            elif cs in ('local', 'yyb') and not s.get('appid'):
                errs.append('[%s] code_source=%s 但缺 appid' % (tag, cs))
        aid = s.get('appid')
        if aid and not re.fullmatch(r'wx[0-9a-f]{16}', str(aid)):
            errs.append('[%s] appid 格式非法：%s' % (tag, aid))
    return errs


# ------------------------------------------------------------------
# 生成
# ------------------------------------------------------------------
def gen(sites):
    active = [s for s in sites if s.get('status') not in ('dropped', 'merged')]
    adapted = [s for s in active if s['status'] == 'adapted']
    todo = [s for s in active if s['status'] == 'todo']
    dropped = [s for s in sites if s.get('status') == 'dropped']
    merged = [s for s in sites if s.get('status') == 'merged']

    def sortkey(s):
        return (CAT_ORDER.index(s['category']), s['name'])

    adapted.sort(key=sortkey)
    todo.sort(key=sortkey)

    AUTH_CN = {'code': 'code 服务', 'token': 'Token', 'cookie': 'Cookie',
               'password': '账号密码', 'qrcode': '扫码', 'client': '客户端凭据',
               'appid': 'AppID', 'refreshtoken': 'RefreshToken', 'none': '—'}

    def auth_str(s):
        return ' / '.join(AUTH_CN.get(a, a) for a in s['auth'])

    def act_str(s):
        return ' + '.join(s['activities'])

    from collections import Counter
    cat_cnt = Counter(s['category'] for s in active)

    # ---------- 活动清单.md ----------
    o = []
    o.append('# 活动清单（站点注册表生成）\n')
    o.append('> **唯一数据源**：`服务/registry/sites.yaml`')
    o.append('> **生成命令**：`python 服务/registry/build.py`（请勿手工编辑本文件）')
    o.append('> **规约文档**：`服务/docs/RULES.md`\n')
    o.append('## 总览\n')
    o.append('| 分类 | 站点数 |')
    o.append('|---|---:|')
    for c in CAT_ORDER:
        if cat_cnt.get(c):
            o.append('| %s | %d |' % (CAT_NAME[c], cat_cnt[c]))
    o.append('| **合计** | **%d** |\n' % len(active))
    o.append('> 保留 **%d 站**（已适配 %d / 待开发 %d） · 已剔除 **%d 站** · 已合并 **%d 项**\n'
             % (len(active), len(adapted), len(todo), len(dropped), len(merged)))

    o.append('## A 组 · 已完成适配（%d 站）\n' % len(adapted))
    o.append('| # | 分类 | 站点 | 活动 | 本地脚本 | 凭据 | 难度 |')
    o.append('|---:|---|---|---|---|---|---:|')
    for i, s in enumerate(adapted, 1):
        o.append('| %d | %s | %s | %s | `%s` | %s | %d |'
                 % (i, CAT_NAME[s['category']], s['name'], act_str(s),
                    s['local_script'], auth_str(s), s['difficulty']))
    o.append('')

    o.append('## B 组 · 待开发（%d 站）\n' % len(todo))
    for c in CAT_ORDER:
        sub = [s for s in todo if s['category'] == c]
        if not sub:
            continue
        o.append('### %s（%d 站）\n' % (CAT_NAME[c], len(sub)))
        o.append('| # | 站点 | 活动 | 凭据 | 难度 | 备注 |')
        o.append('|---:|---|---|---|---:|---|')
        for j, s in enumerate(sub, 1):
            o.append('| %d | %s | %s | %s | %d | %s |'
                     % (j, s['name'], act_str(s), auth_str(s),
                        s['difficulty'], s.get('notes', '')))
        o.append('')

    if dropped:
        o.append('## 附录一：已剔除（%d 站）\n' % len(dropped))
        o.append('> 审核决定不做，记录保留以便追溯；重跑扫描时按此名单过滤，不会复活。\n')
        o.append('| # | 分类 | 站点 | 剔除原因 |')
        o.append('|---:|---|---|---|')
        for i, s in enumerate(sorted(dropped, key=sortkey), 1):
            o.append('| %d | %s | %s | %s |'
                     % (i, CAT_NAME[s['category']], s['name'], s.get('notes', '')))
        o.append('')

    if merged:
        o.append('## 附录二：已合并（%d 项）\n' % len(merged))
        o.append('> 与主站重复，已并入主站，不单独计数。\n')
        o.append('| # | 原名称 | 并入目标 | 说明 |')
        o.append('|---:|---|---|---|')
        for i, s in enumerate(sorted(merged, key=lambda x: x['name']), 1):
            o.append('| %d | %s | %s | %s |'
                     % (i, s['name'], s.get('merged_into', ''), s.get('notes', '')))
        o.append('')

    os.makedirs(OUT_DIR, exist_ok=True)
    io.open(os.path.join(OUT_DIR, '活动清单.md'), 'w', encoding='utf-8').write('\n'.join(o))

    # ---------- 活动明细.md ----------
    o = []
    o.append('# 活动明细（站点注册表生成）\n')
    o.append('> **唯一数据源**：`服务/registry/sites.yaml`，请勿手工编辑\n')
    o.append('## 全表\n')
    for c in CAT_ORDER:
        sub = [s for s in active if s['category'] == c]
        if not sub:
            continue
        o.append('### %s（%d 站）\n' % (CAT_NAME[c], len(sub)))
        o.append('| # | 站点 | 活动项 | 活动明细 | 凭据 | 难度 |')
        o.append('|---:|---|---:|---|---|---:|')
        for j, s in enumerate(sub, 1):
            mark = ' ✔' if s['status'] == 'adapted' else ''
            o.append('| %d | %s%s | %d | %s | %s | %d |'
                     % (j, s['name'], mark, len(s['activities']),
                        act_str(s), auth_str(s), s['difficulty']))
        o.append('')
    o.append('> ✔ = 根目录已完成适配\n')
    io.open(os.path.join(OUT_DIR, '活动明细.md'), 'w', encoding='utf-8').write('\n'.join(o))

    # ---------- 评审表 ----------
    RULES = [
        ('书亦烧仙草', '剔除', '滑块 OCR+AES-ECB，难度 4，投入产出比低'),
        ('益禾堂', '备选', '混淆 JS + duiba 还原，实际难度高于标注'),
        ('喜茶', '备选', '登录接口为推断，未经真机验证'),
        ('小米社区', '备选', '账密登录有封号风险'),
        ('杜蕾斯', '备选', '登录接口为推断，需抓包核对'),
        ('杰士邦安心', '备选', '登录接口为推断，需抓包核对'),
        ('桃色', '备选', '登录接口为推断，需抓包核对'),
        ('香蕉视频', '备选', '扫码凭据，需人工介入续期'),
        ('夸克网盘', '备选', 'PC 端 baxia 设备风控，需改移动端签名'),
    ]
    CAT_DEFAULT = {'B': ('保留', '券/福利金/里程可抵现'),
                   'C': ('保留', '会员权益，硬度高'),
                   'D': ('保留', '免费饮品券/实物，硬度最高'),
                   'E': ('保留', '保号刚需'),
                   'F': ('保留', '积分可换实物'),
                   'G': ('保留', '活动发现渠道'),
                   'H': ('保留', '独立站点')}

    def judge(s):
        for kw, sug, why in RULES:
            if kw in s['name']:
                return sug, why
        sug, why = CAT_DEFAULT.get(s['category'], ('保留', ''))
        if s['status'] == 'adapted':
            return '保留', '已完成适配'
        if s['difficulty'] == 5:
            return '备选', '难度 5，投入产出比低'
        if s['difficulty'] == 4:
            return '备选', '难度 4，需抓包/OCR/浏览器'
        return sug, why

    rows = []
    for s in active:
        sug, why = judge(s)
        rows.append((s, sug, why))
    cnt = Counter(r[1] for r in rows)

    o = []
    o.append('# 活动评审表（站点注册表生成）\n')
    o.append('> **唯一数据源**：`服务/registry/sites.yaml`，请勿手工编辑')
    o.append('> **建议分布**：保留 %d · 备选 %d · 剔除 %d\n'
             % (cnt['保留'], cnt['备选'], cnt['剔除']))
    o.append('| # | 分类 | 站点 | 活动 | 凭据 | 难度 | 建议 | 理由 | **决定** |')
    o.append('|---:|---|---|---|---|---:|---|---|---|')
    for i, (s, sug, why) in enumerate(rows, 1):
        mark = ' ✔' if s['status'] == 'adapted' else ''
        o.append('| %d | %s | %s%s | %s | %s | %d | **%s** | %s |  |'
                 % (i, CAT_NAME[s['category']], s['name'], mark,
                    act_str(s)[:50], auth_str(s), s['difficulty'], sug, why))
    o.append('')
    o.append('> ✔ = 根目录已完成适配\n')
    io.open(os.path.join(OUT_DIR, '活动评审表.md'), 'w', encoding='utf-8').write('\n'.join(o))

    with io.open(os.path.join(OUT_DIR, '活动评审表.csv'), 'w',
                 encoding='utf-8-sig', newline='') as f:
        w = csv.writer(f)
        w.writerow(['#', '分类', '站点', '活动', '凭据', '难度', '建议', '理由', '决定'])
        for i, (s, sug, why) in enumerate(rows, 1):
            w.writerow([i, CAT_NAME[s['category']], s['name'], act_str(s),
                        auth_str(s), s['difficulty'], sug, why, ''])

    return len(active), len(adapted), len(todo)


def main():
    only_check = '--check' in sys.argv
    text = io.open(REG, encoding='utf-8').read()
    doc = parse_yaml(text)
    errs = validate(doc)
    if errs:
        print('校验失败，共 %d 处问题：\n' % len(errs))
        for e in errs:
            print('  ✗', e)
        print('\n未生成任何文件。请修正 sites.yaml 后重试。')
        return 1
    print('校验通过：%d 个站点' % len(doc['sites']))
    if only_check:
        return 0
    n, a, t = gen(doc['sites'])
    print('生成完成：%d 站（已适配 %d / 待开发 %d）' % (n, a, t))
    for f in ('活动清单.md', '活动明细.md', '活动评审表.md', '活动评审表.csv'):
        print('  →', os.path.join('采集/清单', f))
    return 0


if __name__ == '__main__':
    sys.exit(main())
