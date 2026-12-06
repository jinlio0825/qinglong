# -*- coding: utf-8 -*-
"""
name: WPS 任务中心 + 天天领福利
cron: 25 10 * * *

WPS 任务中心全套动作：
  1. 每日签到（personal-bus.wps.cn，RSA+AES 双重加密）
  2. 任务中心抽奖（personal-act.wps.cn，lottery_v2.exec，按剩余次数抽）

两套接口域名与鉴权方式不同，但共用同一个 WPS 账号 Cookie。

流程:
1. 取 RSA 公钥 (GET /sign_in/v1/encrypt/key)
2. 生成 AES 密钥，加密 {user_id, platform} → extra
3. RSA 加密 AES 密钥 → token
4. 签到 (POST /sign_in/v1/sign_in)

依赖: pip install requests pycryptodome

环境变量:
    WPS_TC_ACCOUNTS   必填, 多账号用换行分隔
        格式: user_id#Cookie完整串

        user_id   WPS 用户 ID（数字）
        Cookie    完整 Cookie 串

    获取方式:
        浏览器登录 WPS → 打开任务中心页面
        F12 → 请求头 Cookie 复制全文
        user_id 在 Cookie 中（如 wps_sid 关联的用户）或在接口返回里

示例:
    export WPS_TC_ACCOUNTS="12345678wps_sid=xxx; csrf=yyy"

注意:
    与「WPS天天领福利」是两套不同活动（不同域名 personal-bus.wps.cn
    vs personal-act.wps.cn），不能共用 Cookie 逻辑以外的实现。
"""

import os
import sys
import json
import time
import base64
import random
import string
import traceback

try:
    import requests
    from Crypto.Cipher import AES, PKCS1_v1_5
    from Crypto.PublicKey import RSA
    from Crypto.Util.Padding import pad
except ImportError:
    print('缺少依赖: pip install requests pycryptodome')
    sys.exit(1)

SITE_NAME = 'WPS任务中心'
KEY_URL = 'https://personal-bus.wps.cn/sign_in/v1/encrypt/key'
SIGN_URL = 'https://personal-bus.wps.cn/sign_in/v1/sign_in'
TIMEOUT = 30
PLATFORM = 64

# 任务中心抽奖（personal-act.wps.cn）
LOTTERY_URL = 'https://personal-act.wps.cn/activity-rubik/activity/component_action'
LOT_ACT = 'HD2025031821201822'
LOT_PAGE = 'YM2025041617143388'
LOT_COMP = 'ZJ2025092916515917'
LOT_NODE = 'FN1762346087mJlk'
LOT_MKKEY = 'JkVKsOtv4aCLMdNdAKwUGoz9tfKeFZVKyjEe'
LOT_MAX = int(os.getenv('WPS_TC_MAX_LOTTERY', '5') or 5)

UA = ('Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 '
      '(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36')


def notify(title, content):
    try:
        from notify import send
        send(title, content)
    except Exception:
        print('[通知] 未加载 notify 模块，跳过')


def mask(s):
    s = str(s or '')
    return s[:8] + '***' if len(s) > 12 else '***'


def parse_accounts(raw):
    """user_id#Cookie"""
    out = []
    for line in raw.split('\n'):
        line = line.strip()
        if not line:
            continue
        p = line.split('#', 1)
        if len(p) < 2 or not p[0].strip() or not p[1].strip():
            print('[跳过] 格式错误（需 user_id#Cookie）: %s' % mask(line))
            continue
        out.append({'userId': p[0].strip(), 'cookie': p[1].strip()})
    return out


def parse_cookies(s):
    out = {}
    for item in s.split(';'):
        item = item.strip()
        if '=' in item:
            k, v = item.split('=', 1)
            out[k.strip()] = v.strip()
    return out


def base_headers():
    return {
        'User-Agent': UA,
        'Accept': 'application/json, text/plain, */*',
        'Content-Type': 'application/json',
        'Origin': 'https://personal-bus.wps.cn',
        'Referer': 'https://personal-bus.wps.cn/',
    }


def gen_aes_key(length=32):
    """AES 密钥 = 随机小写字母数字 + 时间戳（共 length 位）"""
    chars = string.ascii_lowercase + string.digits
    rand_part = ''.join(random.choice(chars) for _ in range(length - 10))
    return rand_part + str(int(time.time()))


def aes_encrypt(plain, key):
    """AES-256-CBC，密钥零填充到 32 字节，前 16 位作 IV"""
    kb = key.encode('utf-8')
    key_padded = kb + b'\x00' * (32 - len(kb))
    iv = key[:16].encode('utf-8')
    cipher = AES.new(key_padded, AES.MODE_CBC, iv)
    enc = cipher.encrypt(pad(plain.encode('utf-8'), AES.block_size))
    return base64.b64encode(enc).decode()


def rsa_encrypt(plain, pem):
    pub = RSA.import_key(pem)
    enc = PKCS1_v1_5.new(pub).encrypt(plain.encode('utf-8'))
    return base64.b64encode(enc).decode()


def call(session, method, url, cookies, **kw):
    kw.setdefault('timeout', TIMEOUT)
    kw.setdefault('headers', base_headers())
    kw.setdefault('cookies', cookies)
    try:
        r = session.request(method, url, **kw)
        if r.status_code >= 400:
            return None, 'HTTP %d' % r.status_code
        return r.json(), None
    except Exception as e:
        return None, '%s: %s' % (type(e).__name__, e)


def run_account(a, index):
    session = requests.Session()
    session.trust_env = False
    cookies = parse_cookies(a['cookie'])
    lines, ok = [], True
    try:
        if not cookies:
            return False, 'Cookie 解析失败'

        # 1. 取 RSA 公钥
        time.sleep(random.uniform(0.5, 1.2))
        kd, err = call(session, 'GET', KEY_URL, cookies)
        if err:
            return False, '获取公钥失败: %s' % err
        if not isinstance(kd, dict) or kd.get('result') != 'ok':
            return False, '获取公钥失败: %s' % (
                (kd or {}).get('msg') or '返回异常')

        pub_b64 = kd.get('data')
        if isinstance(pub_b64, dict):
            pub_b64 = pub_b64.get('public_key') or pub_b64.get('publicKey')
        if not pub_b64:
            return False, '公钥为空'
        pub_pem = base64.b64decode(pub_b64).decode('utf-8')

        # 2. 构造加密体
        aes_key = gen_aes_key(32)
        plain = json.dumps({'user_id': int(a['userId']),
                            'platform': PLATFORM}, separators=(',', ':'))
        extra = aes_encrypt(plain, aes_key)
        token = rsa_encrypt(aes_key, pub_pem)

        # 3. 签到
        h = base_headers()
        h['token'] = token
        time.sleep(random.uniform(0.8, 1.5))
        sd, err2 = call(session, 'POST', SIGN_URL, cookies,
                        headers=h,
                        json={'encrypt': True, 'extra': extra,
                              'pay_origin': 'pc_ucs_rwzx_sign'})
        if err2:
            return False, '签到请求失败: %s' % err2

        if isinstance(sd, dict) and sd.get('data'):
            d = sd.get('data') or {}
            times = int(d.get('lottery_times') or 0)
            if times > 0:
                lines.append('· 抽奖次数: %d' % times)
                prizes = do_lottery(session, cookies, min(times, LOT_MAX))
                if prizes:
                    lines.append('· 抽奖: %s' % '、'.join(prizes))
                else:
                    lines.append('· 抽奖: 未中奖')

        if isinstance(sd, dict) and sd.get('result') == 'ok':
            d = sd.get('data') or {}
            gain = d.get('reward') or d.get('points') or d.get('integral') or ''
            lines.append('签到: 成功%s' % ((' +%s' % gain) if gain != '' else ''))
        else:
            m = str((sd or {}).get('msg') or (sd or {}).get('message') or '')
            if any(w in m for w in ('已签', '重复', '已完成')):
                lines.append('签到: 今日已签到')
            else:
                lines.append('签到: 失败 %s' % (m or '未知'))
                ok = False

        return ok, '\n'.join(lines)

    except Exception as e:
        return False, '异常 %s: %s' % (type(e).__name__, e)
    finally:
        session.close()


def do_lottery(session, cookies, times):
    """按次数抽奖，返回中奖名称列表"""
    h = base_headers()
    h['referer'] = ('https://personal-act.wps.cn/rubik2/portal/%s/%s'
                    '?cs_from=&mk_key=%s&position=mac_grzx_sign'
                    % (LOT_ACT, LOT_PAGE, LOT_MKKEY))
    h['sec-fetch-site'] = 'same-origin'
    h['sec-fetch-mode'] = 'cors'
    h['sec-fetch-dest'] = 'empty'

    prizes = []
    for _ in range(max(0, times)):
        time.sleep(random.uniform(1, 3))
        body = {
            'component_uniq_number': {
                'activity_number': LOT_ACT,
                'page_number': LOT_PAGE,
                'component_number': LOT_COMP,
                'component_node_id': LOT_NODE,
                'filter_params': {
                    'cs_from': '',
                    'mk_key': LOT_MKKEY,
                    'position': 'mac_grzx_sign',
                },
            },
            'component_type': 45,
            'component_action': 'lottery_v2.exec',
            'lottery_v2': {'session_id': 2},
        }
        d, err = call(session, 'POST', LOTTERY_URL, cookies,
                      headers=h, json=body)
        if err or not isinstance(d, dict):
            break
        if d.get('result') != 'ok':
            break
        dd = d.get('data') or {}
        name = (dd.get('prize_name') or dd.get('reward_name')
                or dd.get('name') or '')
        if name:
            prizes.append(name)
    return prizes


def main():
    raw = (os.getenv('WPS_TC_ACCOUNTS') or '').strip()
    if not raw:
        print('未配置 WPS_TC_ACCOUNTS，退出')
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
        block = '账号%d [%s]\n%s' % (i, mask(a['userId']), msg)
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
