# -*- coding: utf-8 -*-
"""
name: 顾家家居 全活动（签到+社区互动+积分）
cron: 35 9 * * *

顾家家居会员小程序全套任务，一个脚本跑完：

1. 查询用户信息 (POST /club-server/api/user/info)
2. 每日签到 (POST /integral-server/scenePoint/scene/point)
3. 拉取文章列表 (POST /club-server/applet/waterfall/newWaterfall)
4. 文章点赞 (POST /club-server/front/postOrder/like)
5. 文章收藏 (POST /club-server/front/postOrder/collect)
6. 文章分享 (POST /club-server/front/postOrder/share)
7. 领互动积分 (POST /club-server/front/member/likeSendPoint)
8. 查询积分 (POST /integral-server/... 积分接口)

依赖: pip install requests

环境变量:
    KUKA_ACCOUNTS   必填, 多账号用换行分隔
        格式: AccessToken#X-Customer
        获取方式: 抓包「顾家家居」小程序任一 mc.kukahome.com 请求
                 从请求头复制 AccessToken 与 X-Customer

    可选:
    KUKA_SKIP=社区   跳过社区互动（只签到）

示例:
    export KUKA_ACCOUNTS="abc123#456789"
"""

import os
import sys
import time
import random
import traceback

try:
    import requests
except ImportError:
    print('缺少依赖: pip install requests')
    sys.exit(1)

SITE_NAME = '顾家家居'
BASE = 'https://mc.kukahome.com'
USER_URL = BASE + '/club-server/api/user/info'
SIGN_URL = BASE + '/integral-server/scenePoint/scene/point'
ARTICLE_URL = BASE + '/club-server/applet/waterfall/newWaterfall'
LIKE_URL = BASE + '/club-server/front/postOrder/like'
COLLECT_URL = BASE + '/club-server/front/postOrder/collect'
SHARE_URL = BASE + '/club-server/front/postOrder/share'
POINT_URL = BASE + '/club-server/front/member/likeSendPoint'
TIMEOUT = 20

UA = ('Mozilla/5.0 (Linux; Android 13; SM-G9910) AppleWebKit/537.36 '
      '(KHTML, like Gecko) Chrome/119.0.0.0 Mobile Safari/537.36 '
      'MicroMessenger/8.0.49 NetType/WIFI Language/zh_CN miniProgram')


def notify(title, content):
    try:
        from notify import send
        send(title, content)
    except Exception:
        print('[通知] 未加载 notify 模块，跳过')


def mask(s):
    s = str(s or '')
    return s[:4] + '***' if len(s) > 6 else '***'


def get_skip():
    return {x.strip() for x in (os.getenv('KUKA_SKIP') or '').split(',') if x.strip()}


def parse_accounts(raw):
    out = []
    for line in raw.replace('&', '\n').split('\n'):
        line = line.strip()
        if not line:
            continue
        p = line.split('#')
        if len(p) < 2:
            print('[跳过] 格式错误（需 AccessToken#X-Customer）: %s' % mask(line))
            continue
        out.append({'token': p[0].strip(), 'customer': p[1].strip()})
    return out


def headers_of(a):
    return {
        'User-Agent': UA,
        'Content-Type': 'application/json',
        'AccessToken': a['token'],
        'X-Customer': a['customer'],
    }


def call(session, url, a, body=None):
    try:
        r = session.post(url, json=body or {}, headers=headers_of(a),
                         timeout=TIMEOUT)
        if r.status_code >= 400:
            return {'code': r.status_code, 'msg': 'HTTP %d' % r.status_code}
        return r.json()
    except Exception as e:
        return {'code': -1, 'msg': str(e)}


def is_ok(d):
    if not isinstance(d, dict):
        return False
    for k in ('code', 'status', 'resultCode'):
        if str(d.get(k)) in ('0', '200', '20000'):
            return True
    if d.get('success') is True:
        return True
    return False


def msg_of(d):
    if not isinstance(d, dict):
        return str(d)[:100]
    return d.get('msg') or d.get('message') or ''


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


def run_account(a, index):
    session = requests.Session()
    session.trust_env = False
    lines, ok = [], True
    skip = get_skip()
    try:
        # 1. 用户信息（兼作凭据校验）
        time.sleep(random.uniform(0.5, 1.2))
        ui = call(session, USER_URL, a)
        if not is_ok(ui):
            m = msg_of(ui)
            if any(w in str(m) for w in ('登录', '失效', 'token', '未授权')):
                return False, '凭据失效: %s（需重新抓包）' % m
            lines.append('· 用户信息: %s' % (m or '未返回'))
        else:
            nick = dig(ui, 'data', 'nickName') or ''
            mob = dig(ui, 'data', 'mobile') or ''
            if nick or mob:
                lines.append('· 用户: %s%s' % (nick, ('(%s)' % mask(mob)) if mob else ''))

        # 2. 签到
        time.sleep(random.uniform(0.8, 1.5))
        sg = call(session, SIGN_URL, a, {'scene': 'sign', 'brandCode': 'K001'})
        if is_ok(sg):
            gain = sg.get('data')
            gtxt = ''
            if isinstance(gain, (int, str)) and str(gain).strip() not in ('', 'None'):
                gtxt = ' 积分+%s' % gain
            lines.append('· 签到: 成功%s' % gtxt)
        elif '已签' in str(msg_of(sg)) or '重复' in str(msg_of(sg)):
            lines.append('· 签到: 今日已签到')
        else:
            lines.append('· 签到: 失败 %s' % (msg_of(sg) or '未知'))
            ok = False

        # 3. 社区互动（可跳过）
        if '社区' in skip:
            lines.append('· 社区互动: 已跳过')
            return ok, '\n'.join(lines)

        time.sleep(random.uniform(0.8, 1.5))
        al = call(session, ARTICLE_URL, a,
                  {'pageNum': 1, 'pageSize': 30, 'source': 1})
        arts = []
        if is_ok(al):
            arts = al.get('data') or []
            if isinstance(arts, dict):
                arts = arts.get('list') or []
        if not arts:
            lines.append('· 社区互动: 无文章可互动')
            return ok, '\n'.join(lines)

        # 随机取一篇做互动
        art = random.choice(arts)
        pid = art.get('id') if isinstance(art, dict) else None
        title = (art.get('title') or '') if isinstance(art, dict) else ''
        if not pid:
            lines.append('· 社区互动: 文章缺 id')
            return ok, '\n'.join(lines)
        lines.append('· 文章: %s' % (title[:30] or pid))

        # 4. 点赞
        time.sleep(random.uniform(1.2, 2))
        lk = call(session, LIKE_URL, a, {'id': pid})
        lines.append('· 点赞: %s' % ('成功' if is_ok(lk) else (msg_of(lk) or '失败')))

        # 5. 收藏
        time.sleep(random.uniform(1.2, 2))
        co = call(session, COLLECT_URL, a, {'id': pid})
        lines.append('· 收藏: %s' % ('成功' if is_ok(co) else (msg_of(co) or '失败')))

        # 6. 分享
        time.sleep(random.uniform(1.2, 2))
        sh = call(session, SHARE_URL, a, {'id': pid})
        lines.append('· 分享: %s' % ('成功' if is_ok(sh) else (msg_of(sh) or '失败')))

        # 7. 领互动积分
        time.sleep(random.uniform(1.2, 2))
        pt = call(session, POINT_URL, a, {'postOrderId': pid})
        if is_ok(pt):
            gain = pt.get('data')
            gtxt = (' +%s' % gain) if isinstance(gain, (int, str)) and str(gain).strip() not in ('', 'None') else ''
            lines.append('· 互动积分: 已领取%s' % gtxt)
        else:
            lines.append('· 互动积分: %s' % (msg_of(pt) or '无'))

        return ok, '\n'.join(lines)

    except Exception as e:
        return False, '异常 %s: %s' % (type(e).__name__, e)
    finally:
        session.close()


def main():
    raw = (os.getenv('KUKA_ACCOUNTS') or '').strip()
    if not raw:
        print('未配置 KUKA_ACCOUNTS，退出')
        return 0
    accounts = parse_accounts(raw)
    if not accounts:
        print('没有有效账号配置')
        return 1

    sk = get_skip()
    print('%s：共 %d 个账号（跳过：%s）\n'
          % (SITE_NAME, len(accounts), '、'.join(sk) if sk else '无'))

    results, ok_cnt = [], 0
    for i, a in enumerate(accounts, 1):
        good, msg = run_account(a, i)
        ok_cnt += 1 if good else 0
        block = '账号%d [%s]\n%s' % (i, mask(a['customer']), msg)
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
