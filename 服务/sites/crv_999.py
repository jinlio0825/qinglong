# -*- coding: utf-8 -*-
"""
name: 华润通 999 答题
cron: 30 9 * * *

华润通「999」健康知识答题，每日答题得积分（5 分/次）。
题目接口会直接返回正确答案标记，脚本自动作答。

功能:
1. 获取题目 (POST /business-knowledge-challenges)
2. 自动选出正确答案 (读取 option.right 字段)
3. 提交答案 (POST /knowledge-challenges/user-choice)

依赖: pip install requests

环境变量:
    CRV_999_ACCOUNTS   必填, 多账号用换行分隔
        格式: token#mobile
        两个字段用 # 分隔

        token   认证令牌, 抓包请求头 token 的值
        mobile  手机号, 同时也是请求体里的 userId

    获取方式:
        抓包「华润通」小程序 999 答题页面
        筛选 apps.jiankangyouyi.com 域名的请求
        从请求头取 token，从请求体取 mobile

示例:
    export CRV_999_ACCOUNTS="abc123token#13800138000"

注意:
    token 有效期有限，失效会返回 resultCode != 0，需重新抓包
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

SITE_NAME = '华润通999答题'
ENV_KEY = 'CRV_999_ACCOUNTS'
BASE = 'https://api4.jiankangyouyi.com/base-data/v1/api/gadgets'
Q_URL = BASE + '/business-knowledge-challenges?bizType=160107'
A_URL = BASE + '/knowledge-challenges/user-choice?bizType=160107'
TIMEOUT = 20

UA = ('Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 '
      '(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36 '
      'MicroMessenger/7.0.20.1781 NetType/WIFI MiniProgramEnv/Mac XWEB/13910')


def notify(title, content):
    try:
        from notify import send
        send(title, content)
    except Exception:
        print('[通知] 未加载 notify 模块，跳过')


def mask(s):
    s = str(s or '')
    return s[:4] + '***' if len(s) > 6 else '***'


def parse_accounts(raw):
    """token#mobile"""
    out = []
    for line in raw.replace('&', '\n').split('\n'):
        line = line.strip()
        if not line:
            continue
        p = line.split('#')
        if len(p) < 2:
            print('[跳过] 格式错误（需 token#mobile）: %s' % mask(line))
            continue
        out.append({'token': p[0].strip(), 'mobile': p[1].strip()})
    return out


def headers_of(a):
    return {
        'User-Agent': UA,
        'Accept': 'application/json, text/plain, */*',
        'Content-Type': 'application/json',
        'customdata': '{"mobile":"%s","point":5,"entrance":"huarun-sj-mryt"}'
                      % a['mobile'],
        'token': a['token'],
        'origin': 'https://apps.jiankangyouyi.com',
        'referer': 'https://apps.jiankangyouyi.com/',
        'accept-language': 'zh-CN,zh;q=0.9',
    }


def pick_correct(question):
    """从题目数据里挑出正确选项的 optionCode 列表"""
    q = (question or {}).get('question') or {}
    opts = q.get('options') or []
    return [o.get('optionCode') for o in opts if o.get('right')]


def run_account(a, index):
    """返回 (是否成功, 多行描述)"""
    session = requests.Session()
    session.trust_env = False
    lines = []
    try:
        time.sleep(random.uniform(0.5, 1.5))
        # 1. 取题
        payload = {
            'userId': a['mobile'],
            'strategy': '1',
            'customerParams': ['huarun-sanjiu-prointsRewardScore'],
            'customers': ['050205'],
            'configId': '',
        }
        r = session.post(Q_URL, json=payload, headers=headers_of(a), timeout=TIMEOUT)
        if r.status_code >= 400:
            return False, 'HTTP %d' % r.status_code
        qd = r.json()

        rc = str(qd.get('resultCode', ''))
        if rc not in ('0', '200', ''):
            return False, '取题失败 %s' % (qd.get('message') or qd.get('msg') or rc)

        data = qd.get('data') or qd
        question = data.get('question') or {}
        qid = question.get('questionId') or data.get('questionId')
        if not qid:
            return False, '未取到题目 ID'

        opts = question.get('options') or []
        lines.append('题目: %s' % (question.get('questionContents') or question.get('title') or '')[:40])
        lines.append('选项数: %d' % len(opts))

        # 2. 选答案
        correct = pick_correct(data)
        if not correct:
            return False, '题目未返回正确答案标记（可能题目结构变化）'
        lines.append('正确答案: %s' % ', '.join(map(str, correct)))

        time.sleep(random.uniform(1, 2))

        # 3. 提交
        ap = {
            'userId': a['mobile'],
            'questionId': qid,
            'userOptionCodes': correct,
            'customerParams': ['huarun-sanjiu-prointsRewardScore'],
            'mobile': a['mobile'],
            'configId': '',
        }
        r2 = session.post(A_URL, json=ap, headers=headers_of(a), timeout=TIMEOUT)
        if r2.status_code >= 400:
            return False, 'HTTP %d（提交）' % r2.status_code
        ad = r2.json()
        arc = str(ad.get('resultCode', ''))
        amsg = ad.get('message') or ad.get('msg') or ''

        if arc in ('0', '200', ''):
            gain = ''
            d2 = ad.get('data')
            if isinstance(d2, dict):
                gain = d2.get('point') or d2.get('integral') or ''
            lines.append('提交: 成功 %s%s' % (amsg, (' +%s分' % gain) if gain else ''))
            return True, '\n'.join(lines)

        if '已答' in str(amsg) or '重复' in str(amsg):
            lines.append('提交: 今日已答题')
            return True, '\n'.join(lines)

        lines.append('提交: 失败 %s' % (amsg or arc))
        return False, '\n'.join(lines)

    except Exception as e:
        return False, '异常 %s: %s' % (type(e).__name__, e)
    finally:
        session.close()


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
    for i, a in enumerate(accounts, 1):
        good, msg = run_account(a, i)
        ok_cnt += 1 if good else 0
        block = '账号%d [%s]\n%s' % (i, mask(a['mobile']), msg)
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
