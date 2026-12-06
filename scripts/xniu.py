# -*- coding: utf-8 -*-
"""
name: 小牛电动 社区积分任务
cron: 55 10 * * *

小牛电动 App 社区积分任务。

**重要说明**：小牛电动**没有签到接口**，积分只能通过社区互动获得：
答题、评论、阅读、分享、关注。本脚本实现的是这些互动动作。

功能:
1. 账号密码登录换 token (POST account.niu.com/v3/api/oauth2/token)
2. 查询用户信息与积分
3. 社区互动：
   - 随机取一道问答题并回复 (qa/list → posts/comments)
   - 阅读社区指引 (posts/detail?id=1940)
   - 分享一条城市帖子 (group/city/recommend_list → posts/shares)
   - 关注一个用户 (user/follow/create)
4. 查询积分余额 (v5/points/index)

依赖: pip install requests

环境变量:
    XNIU_ACCOUNTS   必填, 多账号用换行或 & 分隔
        格式: 手机号#密码
        两个字段用 # 分隔

    可选:
    XNIU_DO   设为 1 才执行社区互动（答题/评论/分享/关注）
              默认只登录 + 查询，不产生任何社区内容

示例:
    export XNIU_ACCOUNTS="18888888888#mypassword"
    export XNIU_DO="1"     # 明确开启互动

风险提示:
    答题、评论、分享、关注属于「社区内容生产」，不是签到。
    自动化这些动作可能违反社区规则，存在封号风险。
    故默认关闭（XNIU_DO 不设则不执行），需显式开启。
"""

import os
import sys
import time
import json
import random
import hashlib
import traceback

try:
    import requests
except ImportError:
    print('缺少依赖: pip install requests')
    sys.exit(1)

SITE_NAME = '小牛电动'
TOKEN_URL = 'https://account.niu.com/v3/api/oauth2/token'
BASE = 'https://app-api.niu.com'
TIMEOUT = 25
APP_ID = 'niu_ktdrr960'

UA = ('Mozilla/5.0 (Linux; Android 13; SM-G9910) AppleWebKit/537.36 '
      '(KHTML, like Gecko) Chrome/119.0.0.0 Mobile Safari/537.36')


def notify(title, content):
    try:
        from notify import send
        send(title, content)
    except Exception:
        print('[通知] 未加载 notify 模块，跳过')


def mask(s):
    s = str(s or '')
    return s[:4] + '****' if len(s) > 7 else '***'


def parse_accounts(raw):
    out = []
    for line in raw.replace('&', '\n').split('\n'):
        line = line.strip()
        if not line:
            continue
        p = line.split('#')
        if len(p) < 2 or not p[0].strip() or not p[1].strip():
            print('[跳过] 格式错误（需 手机号#密码）: %s' % mask(line))
            continue
        out.append({'phone': p[0].strip(), 'pwd': p[1].strip()})
    return out


def md5(s):
    return hashlib.md5(s.encode()).hexdigest()


def call(session, method, url, headers=None, **kw):
    kw.setdefault('timeout', TIMEOUT)
    try:
        r = session.request(method, url, headers=headers or {}, **kw)
        if r.status_code >= 400:
            return {'status': r.status_code, 'desc': 'HTTP %d' % r.status_code}
        return r.json()
    except Exception as e:
        return {'status': -1, 'desc': str(e)}


def dig(d, *keys, default=None):
    cur = d
    for k in keys:
        if isinstance(cur, dict):
            cur = cur.get(k)
        else:
            return default
        if cur is None:
            return default
    return cur


def login(session, a):
    """OAuth2 密码模式换 token"""
    h = {
        'User-Agent': UA,
        'Content-Type': 'application/x-www-form-urlencoded',
        'token': 'tokenExperienceMode',
    }
    form = ('password=%s&grant_type=password&scope=base&app_id=%s&account=%s'
            % (md5(a['pwd']), APP_ID, a['phone']))
    r = call(session, 'POST', TOKEN_URL, h, data=form)
    if str(r.get('status')) != '0':
        return None, '登录失败: %s' % (r.get('desc') or r.get('message') or '未知')
    token = dig(r, 'data', 'token') or dig(r, 'data', 'access_token')
    if not token:
        return None, '登录未返回 token'
    return token, None


# ============================================================
# token 缓存：存进青龙环境变量，而不是本地文件
#
# 目的：不要每次都去换 token。有效就复用，失效才重新登录。
# 存环境变量而不是文件，是因为青龙容器重建会丢文件，
# 而环境变量跟着面板数据库走。
#
# 依赖：青龙 OpenAPI 的 client_id/client_secret（读环境变量 QL_OPENAPI_*，
# 也可用下面的默认值，默认为本机的只读+env 权限账号）。
# 容器内直接调 127.0.0.1:5700，不出网。
# ============================================================
QL_API = os.getenv('QL_API_BASE', 'http://127.0.0.1:5700')
QL_CID = os.getenv('QL_OPENAPI_ID', '')
QL_SEC = os.getenv('QL_OPENAPI_SECRET', '')

# 每个账号一条缓存，用手机号区分；变量名按青龙命名习惯用大写+下划线
CACHE_ENV_NAME = 'XNIU_TOKEN_CACHE'
# token 有效期未知时，保守按 20 小时算（比 24h 留余量）
DEFAULT_TTL = 20 * 3600


def _ql_token():
    """取青龙 OpenAPI 的 Bearer token"""
    try:
        url = '%s/open/auth/token?client_id=%s&client_secret=%s' % (QL_API, QL_CID, QL_SEC)
        r = requests.get(url, timeout=10)
        d = r.json()
        if d.get('code') == 200:
            return d['data']['token']
    except Exception as e:
        print('  [缓存] 取青龙 token 失败: %s' % e)
    return None


def _ql_env_get(name):
    """从青龙环境变量读一个值，返回 (value, env_id)"""
    tok = _ql_token()
    if not tok:
        return None, None
    try:
        r = requests.get('%s/open/envs?searchValue=%s' % (QL_API, name),
                         headers={'Authorization': 'Bearer ' + tok}, timeout=10)
        for e in (r.json().get('data') or []):
            if e.get('name') == name:
                return e.get('value') or '', e.get('id')
    except Exception as e:
        print('  [缓存] 读环境变量失败: %s' % e)
    return None, None


def _ql_env_set(name, value):
    """写青龙环境变量：存在则更新，不存在则创建"""
    tok = _ql_token()
    if not tok:
        return False
    H = {'Authorization': 'Bearer ' + tok, 'Content-Type': 'application/json'}
    cur, eid = _ql_env_get(name)
    try:
        if eid:
            body = [{'id': eid, 'name': name, 'value': value}]
            requests.put(QL_API + '/open/envs', headers=H, json=body, timeout=10)
        else:
            requests.post(QL_API + '/open/envs', headers=H,
                          json=[{'name': name, 'value': value}], timeout=10)
        return True
    except Exception as e:
        print('  [缓存] 写环境变量失败: %s' % e)
        return False


def load_token_cache():
    """读全部账号的 token 缓存 -> {phone: {token, expireAt}}"""
    raw, _ = _ql_env_get(CACHE_ENV_NAME)
    if not raw:
        return {}
    try:
        d = json.loads(raw)
        return d if isinstance(d, dict) else {}
    except Exception:
        return {}


def save_token_cache(cache):
    return _ql_env_set(CACHE_ENV_NAME, json.dumps(cache, ensure_ascii=False))


def get_cached_token(phone):
    """未过期则返回缓存 token"""
    entry = load_token_cache().get(str(phone))
    if not entry:
        return None
    tok = entry.get('token')
    exp = entry.get('expireAt') or 0
    # 留 1 小时余量，避免边界失效
    if tok and time.time() < float(exp) - 3600:
        return tok
    return None


def put_cached_token(phone, token):
    cache = load_token_cache()
    cache[str(phone)] = {
        'token': token,
        'expireAt': int(time.time()) + DEFAULT_TTL,
        'updateTime': time.strftime('%Y-%m-%dT%H:%M:%S'),
    }
    save_token_cache(cache)


def del_cached_token(phone):
    cache = load_token_cache()
    if str(phone) in cache:
        cache.pop(str(phone))
        save_token_cache(cache)


def token_still_valid(session, token):
    """用轻量接口验证 token 是否还能用"""
    r = call(session, 'GET', BASE + '/v5/points/index', auth_headers(token))
    return str(r.get('status')) == '0'


def auth_headers(token):
    return {
        'User-Agent': UA,
        'Content-Type': 'application/json',
        'token': token,
    }


def do_qa(session, h):
    """随机答一题"""
    q = call(session, 'GET',
             BASE + '/community/api/qa/list?type=2&category_id=&page=1&page_size=30'
                    '&_=%d' % int(time.time() * 1000), h)
    if str(q.get('status')) != '0':
        return '取题失败: %s' % (q.get('desc') or '')
    items = dig(q, 'data', 'items') or []
    if not items:
        return '题库为空'
    quest = random.choice(items)
    qid = quest.get('id')
    if not qid:
        return '题目缺 id'

    # 取已有回答做参考
    time.sleep(random.uniform(2, 2.5))
    cm = call(session, 'GET',
              BASE + '/community/api/posts/comments/list?parent_id=%s'
                     '&parent_type=1&page=1&page_size=20&hide_hot=1&version=2&_=%d'
                     % (qid, int(time.time() * 1000)), h)
    content = '感谢分享，学习了。'
    lst = dig(cm, 'data', 'items') or []
    if lst and isinstance(lst[0], dict):
        first = lst[0].get('content') or ''
        if first and len(first) < 100:
            content = first  # 参考已有回答

    time.sleep(random.uniform(2, 2.5))
    r = call(session, 'POST', BASE + '/community/api/posts/comments', h,
             json={'content': content, 'object': 2, 'parent_id': qid})
    if str(r.get('status')) == '0':
        return '答题成功'
    return '答题失败: %s' % (r.get('desc') or '')


def do_read(session, h):
    """阅读社区指引"""
    r = call(session, 'GET',
             BASE + '/community/api/posts/detail?id=1940&version=2&_=%d'
                    % int(time.time() * 1000), h)
    if str(r.get('status')) != '0':
        return '阅读失败: %s' % (r.get('desc') or '')
    time.sleep(random.uniform(2, 2.5))
    return '阅读完成'


def do_share(session, h):
    """分享一条城市推荐帖"""
    # 先取城市列表拿 city_code
    uid = ''
    r = call(session, 'GET',
             BASE + '/community/api/group/city/recommend_list'
                    '?city_code=110100&last_score=0&page_size=20&_=%d'
                    % int(time.time() * 1000), h)
    pid = None
    items = dig(r, 'data', 'items') or dig(r, 'data', 'list') or []
    if isinstance(items, list) and items:
        first = items[0]
        if isinstance(first, dict):
            pid = first.get('id') or first.get('post_id')
    if not pid:
        return '未取到可分享帖子'
    time.sleep(random.uniform(2, 2.5))
    s = call(session, 'POST', BASE + '/community/api/posts/shares', h,
             json={'id': pid})
    if str(s.get('status')) == '0':
        return '分享成功'
    return '分享失败: %s' % (s.get('desc') or '')


def do_follow(session, h, uid):
    """关注一个用户"""
    if not uid:
        return '缺 uid，跳过关注'
    time.sleep(random.uniform(2, 2.5))
    r = call(session, 'POST', BASE + '/community/api/user/follow/create', h,
             json={'follow_user_id': uid})
    if str(r.get('status')) == '0':
        return '关注成功'
    return '关注失败: %s' % (r.get('desc') or '')


def run_account(a, index):
    session = requests.Session()
    session.trust_env = False
    lines, ok = [], True
    do_actions = os.getenv('XNIU_DO', '') == '1'
    phone = a['phone']
    try:
        # 1. 优先用缓存 token，不每次重登
        token = get_cached_token(phone)
        if token:
            if token_still_valid(session, token):
                lines.append('登录: 复用缓存 token（未重新登录）')
            else:
                lines.append('缓存 token 已失效，重新登录')
                del_cached_token(phone)
                token = None
        if not token:
            token, err = login(session, a)
            if err:
                return False, err
            put_cached_token(phone, token)
            lines.append('登录: 成功（已写入环境变量缓存）')
        h = auth_headers(token)

        # 2. 用户信息
        time.sleep(random.uniform(0.5, 1.2))
        ui = call(session, 'GET', BASE + '/community/api/user/profile', h)
        uid = ''
        if str(ui.get('status')) == '0':
            d = ui.get('data') or {}
            uid = str(d.get('user_id') or d.get('uid') or '')
            nick = d.get('nickname') or d.get('name') or ''
            if nick:
                lines.append('用户: %s' % nick)

        # 3. 积分
        time.sleep(random.uniform(0.6, 1.2))
        pt = call(session, 'GET', BASE + '/v5/points/index', h)
        if str(pt.get('status')) == '0':
            pts = dig(pt, 'data', 'points') or dig(pt, 'data', 'total') or ''
            if pts != '':
                lines.append('当前积分: %s' % pts)

        # 4. 社区互动（默认关闭）
        if not do_actions:
            lines.append('社区互动: 未开启（设 XNIU_DO=1 才执行）')
            return ok, '\n'.join(lines)

        for fn, name in ((lambda: do_read(session, h), '阅读'),
                         (lambda: do_qa(session, h), '答题'),
                         (lambda: do_share(session, h), '分享'),
                         (lambda: do_follow(session, h, uid), '关注')):
            try:
                lines.append('  %s: %s' % (name, fn()))
            except Exception as e:
                lines.append('  %s: 异常 %s' % (name, type(e).__name__))
                ok = False

        return ok, '\n'.join(lines)

    except Exception as e:
        return False, '异常 %s: %s' % (type(e).__name__, e)
    finally:
        session.close()


def main():
    raw = (os.getenv('XNIU_ACCOUNTS') or '').strip()
    if not raw:
        print('未配置 XNIU_ACCOUNTS，退出')
        return 0
    accounts = parse_accounts(raw)
    if not accounts:
        print('没有有效账号配置')
        return 1

    do_actions = os.getenv('XNIU_DO', '') == '1'
    print('%s：共 %d 个账号（社区互动：%s）\n'
          % (SITE_NAME, len(accounts), '开启' if do_actions else '关闭'))

    results, ok_cnt = [], 0
    for i, a in enumerate(accounts, 1):
        good, msg = run_account(a, i)
        ok_cnt += 1 if good else 0
        block = '账号%d [%s]\n%s' % (i, mask(a['phone']), msg)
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
