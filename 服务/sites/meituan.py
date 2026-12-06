# -*- coding: utf-8 -*-
"""
name: 美团外卖 全活动（签到+餐补+神券+分享+红包）
cron: 25 10 * * *

美团外卖全套任务，一个脚本跑完：

1. 每日签到 (GET mediacps.meituan.com/gundam/sign)
2. 三餐领米粒 (POST wx.waimai.meituan.com/.../dinnersignin/sign)
3. 天天神券抢券 (POST mediacps.meituan.com/gundam/gundamGrabV3)
4. 分享卡片取邀请码 (GET promotion-waimai.meituan.com/invite/getsharecard)
5. 领分享红包 (GET promotion-waimai.meituan.com/invite/fetchcoupon)
6. 红包抽奖 (POST i.waimai.meituan.com/.../batchgrabred/drawlottery)

依赖: pip install requests

环境变量:
    MEITUAN_ACCOUNTS   必填, 多账号用换行或 & 分隔
        格式: token#userId[#uuid][#inviteCode]
        token 与 userId 必填；uuid、inviteCode 可选

        token       登录令牌（Cookie 里的 mt_c_token）
        userId      用户 ID
        uuid        设备标识，可选
        inviteCode  邀请码，可选（不填则先调 getsharecard 自动获取）

    可选:
    MT_SKIP=神券,红包   跳过指定模块（逗号分隔）

    获取方式:
        抓包美团外卖小程序任一 waimai 请求
        Cookie 中 mt_c_token 即 token，请求体 userid 即 userId

示例:
    export MEITUAN_ACCOUNTS="abc123#456789"

说明:
    - 神券抢券的 grabKey/couponConfig 是源脚本硬编码，美团会定期更换；
      若返回「活动已结束」属正常，不影响签到与餐补。
    - 红包抽奖需 batchId，源脚本固定值，同样可能过期。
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

SITE_NAME = '美团'
SIGN_URL = 'https://mediacps.meituan.com/gundam/sign'
GRAB_URL = 'https://mediacps.meituan.com/gundam/gundamGrabV3'
DINNER_URL = 'https://wx.waimai.meituan.com/weapp/v1/wlwc/dinnersignin/sign'
SHARE_URL = 'https://promotion-waimai.meituan.com/invite/getsharecard?sourceId=1'
COUPON_URL = ('https://promotion-waimai.meituan.com/invite/fetchcoupon'
              '?version=8.0.14&ctype=wxapp&fpPlatform=13&app=13'
              '&initialLng=113387518&initialLat=22931265')
LOTTERY_URL = 'https://i.waimai.meituan.com/cfeplay/playcenter/batchgrabred/drawlottery'
TIMEOUT = 25

# 源脚本硬编码的活动参数（美团可能随时更换，失效属正常）
GUNDAM_BODY = {
    'gundamId': 20625,
    'grabKey': ('4E35567E5DAB45E5B7CC2B3BDE2E67B7,AA41950DF11D44AA8324A7E0E32CE806,'
                '211BCD47900F43D1AAC3864049DB1400,0084BF0333F844A2846DA0827C21EBF7,'
                '34BCA492BAEA4D2E8CD0394B31D5CB26,AD317E383B064F84ACE3A8DCDC8C2572,'
                'DFEAE6C5C7664DBBB5A64E5F52297B5C,CF56C7F89ADF4933990684F91F88E4A0,'
                '5B4653A4388947249D9DEFBE53BC22E7,30941E32462A42AB9B3D741B77A96A6E'),
    'defaultGrabKey': 'E28198A627324F85B4FF89FA10D093EC',
    'needTj': True,
    'couponConfigIdOrderCommaString': (
        '464617074,464617087,464617110,464617124,464573157,464573265,464574741,'
        '464577259,458043537,459036220,459956075,458056972,458056406,458047734,'
        '392417289,452275501,452275388,452275365,452275482,452447814,452446826,'
        '452446582,452447692,392417317,412809091,446694745,418776149,277807308,'
        '431529548'),
    'couponAllConfigIdOrderString': '',
    'rubikCouponKey': '',
}
LOTTERY_ACT = 'Gh1tkq-wvFU2xEP_ZPzHPQ'
LOTTERY_BATCH = ''

UA_MP = ('Mozilla/5.0 (iPhone; CPU iPhone OS 14_2 like Mac OS X) '
         'AppleWebKit/605.1.15 (KHTML, like Gecko) Mobile/15E148 '
         'MicroMessenger/8.0.3 NetType/4G Language/zh_CN miniProgram')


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
    return {x.strip() for x in (os.getenv('MT_SKIP') or '').split(',') if x.strip()}


def parse_accounts(raw):
    out = []
    for line in raw.replace('&', '\n').split('\n'):
        line = line.strip()
        if not line:
            continue
        p = line.split('#')
        if len(p) < 2 or not p[0] or not p[1]:
            print('[跳过] 格式错误（需 token#userId）: %s' % mask(line))
            continue
        out.append({
            'token': p[0].strip(),
            'userId': p[1].strip(),
            'uuid': (p[2].strip() if len(p) > 2 and p[2].strip() else 'A' * 32),
            'invite': (p[3].strip() if len(p) > 3 and p[3].strip() else ''),
        })
    return out


def sign_headers(token):
    return {
        'Host': 'mediacps.meituan.com',
        'Origin': 'https://market.waimai.meituan.com',
        'Connection': 'keep-alive',
        'Accept': 'application/json, text/plain, */*',
        'User-Agent': UA_MP,
        'Accept-Language': 'zh-cn',
        'Cookie': 'mt_c_token=%s; thirdlogin_token=%s; token=%s;'
                  % (token, token, token),
    }


def plain_headers(token):
    return {
        'Host': 'promotion-waimai.meituan.com',
        'Accept': 'application/json, text/plain, */*',
        'User-Agent': UA_MP,
        'Cookie': 'mt_c_token=%s; thirdlogin_token=%s; token=%s;'
                  % (token, token, token),
    }


def dinner_form(a):
    n = random.randint(100, 999)
    return (
        'wm_dtype=iPhone%2011&wm_dversion=8.0.3&taskStatus=3'
        '&wm_dplatform=ios&wm_uuid=' + a['uuid'] +
        '&wm_longitude=11338' + str(n) + str(n) +
        '&wm_latitude=2293' + str(n) + str(n) +
        '&wm_appversion=7.8.8&wm_logintoken=' + a['token'] +
        '&userToken=' + a['token'] +
        '&waimai_sign=%2F&wm_actual_longitude=113387210'
        '&wm_actual_latitude=2293' + str(n) + str(n) +
        '&userid=' + a['userId'] + '&user_id=' + a['userId'] +
        '&uuid=' + a['uuid'] + '&sdkVersion=2.17.0'
    )


def lottery_form(token):
    n = random.randint(100, 999)
    return ('parActivityId=' + LOTTERY_ACT +
            '&wm_latitude=2293' + str(n) + str(n) +
            '&wm_longitude=11338' + str(n) + str(n) +
            '&token=' + token +
            '&batchId=' + LOTTERY_BATCH +
            '&isShareLink=true&propType=1&propId=2')


def run_account(a, index):
    session = requests.Session()
    session.trust_env = False
    lines, ok = [], True
    skip = get_skip()
    try:
        # 1. 签到
        time.sleep(random.uniform(0.6, 1.2))
        try:
            r = session.get(SIGN_URL, headers=sign_headers(a['token']),
                            timeout=TIMEOUT)
            d = r.json() if r.status_code < 400 else {}
        except Exception:
            d = {}
        code = str(d.get('code', ''))
        m = d.get('msg') or d.get('message') or ''
        if code in ('0', '200') or d.get('success') is True:
            gain = ''
            dd = d.get('data')
            if isinstance(dd, dict):
                gain = dd.get('points') or dd.get('reward') or ''
            lines.append('· 签到: 成功%s' % ((' +%s' % gain) if gain != '' else ''))
        elif '已签' in str(m) or '重复' in str(m):
            lines.append('· 签到: 今日已签到')
        elif not d:
            lines.append('· 签到: 已提交（接口无返回体）')
        else:
            lines.append('· 签到: %s' % (m or ('code=%s' % code)))
            ok = False

        # 2. 三餐米粒
        time.sleep(random.uniform(1, 1.8))
        try:
            r2 = session.post(DINNER_URL, data=dinner_form(a),
                              headers={
                                  'Host': 'wx.waimai.meituan.com',
                                  'Connection': 'keep-alive',
                                  'content-type': 'application/x-www-form-urlencoded',
                                  'wm-ctype': 'wxapp',
                                  'User-Agent': 'MeituanGroup/11.9.208',
                              }, timeout=TIMEOUT)
            d2 = r2.json() if r2.status_code < 400 else {}
            if str(d2.get('code')) == '0':
                cur = ''
                dd = d2.get('data')
                if isinstance(dd, dict):
                    cur = dd.get('current_points') or ''
                lines.append('· 三餐米粒: 成功%s' % ((' 当前%s' % cur) if cur != '' else ''))
            else:
                lines.append('· 三餐米粒: %s'
                             % (d2.get('msg') or d2.get('message') or '未领取'))
        except Exception:
            lines.append('· 三餐米粒: 请求异常')

        if '神券' not in skip:
            # 3. 神券抢券
            time.sleep(random.uniform(1.2, 2))
            body = dict(GUNDAM_BODY)
            n = random.randint(100, 999)
            body['actualLongitude'] = float('1133869%d' % n)
            body['actualLatitude'] = float('229312%d' % n)
            try:
                r3 = session.post(GRAB_URL, json=body, timeout=TIMEOUT,
                                  headers={
                                      'Host': 'mediacps.meituan.com',
                                      'Content-Type': 'application/json;charset=UTF-8',
                                      'Origin': 'https://market.waimai.meituan.com',
                                      'Accept': 'application/json, text/plain, */*',
                                      'User-Agent': UA_MP,
                                      'Cookie': 'token=%s;' % a['token'],
                                  })
                d3 = r3.json() if r3.status_code < 400 else {}
                coupons = []
                dd = d3.get('data')
                if isinstance(dd, dict):
                    coupons = dd.get('coupons') or []
                if coupons:
                    got = []
                    for c in coupons[:6]:
                        if isinstance(c, dict):
                            amt = c.get('couponAmount') or ''
                            nm = c.get('couponName') or ''
                            got.append('%s元%s' % (amt, nm))
                    lines.append('· 神券: 领到 %s' % '、'.join(got))
                else:
                    lines.append('· 神券: %s'
                                 % (d3.get('msg') or d3.get('message') or '无券可领'))
            except Exception:
                lines.append('· 神券: 请求异常')

        # 4. 分享卡取邀请码
        invite = a.get('invite') or ''
        if not invite:
            time.sleep(random.uniform(1, 1.6))
            try:
                r4 = session.get(SHARE_URL, headers=plain_headers(a['token']),
                                 timeout=TIMEOUT)
                d4 = r4.json() if r4.status_code < 400 else {}
                url = ''
                dd = d4.get('data')
                if isinstance(dd, dict):
                    url = dd.get('invitationUrl') or ''
                if 'inviteCode=' in url:
                    invite = url.split('inviteCode=')[1].split('&')[0]
                    lines.append('· 分享卡: 已获取邀请码')
                else:
                    lines.append('· 分享卡: %s'
                                 % (d4.get('msg') or d4.get('message') or '未返回邀请码'))
            except Exception:
                lines.append('· 分享卡: 请求异常')

        # 5. 领分享红包
        if invite:
            time.sleep(random.uniform(1.2, 2))
            try:
                r5 = session.get(COUPON_URL + '&inviteCode=%s&isMini=1&token=%s'
                                 % (invite, a['token']),
                                 headers=plain_headers(a['token']), timeout=TIMEOUT)
                d5 = r5.json() if r5.status_code < 400 else {}
                if str(d5.get('code')) in ('0', '200'):
                    amt = ''
                    dd = d5.get('data')
                    if isinstance(dd, dict):
                        amt = dd.get('couponAmount') or dd.get('amount') or ''
                    lines.append('· 分享红包: 领取成功%s'
                                 % ((' %s元' % amt) if amt != '' else ''))
                else:
                    lines.append('· 分享红包: %s'
                                 % (d5.get('msg') or d5.get('message') or '无可领'))
            except Exception:
                lines.append('· 分享红包: 请求异常')

        # 6. 红包抽奖
        if '红包' not in skip:
            time.sleep(random.uniform(1.2, 2))
            try:
                r6 = session.post(LOTTERY_URL, data=lottery_form(a['token']),
                                  headers={
                                      'Host': 'wx.waimai.meituan.com',
                                      'Connection': 'keep-alive',
                                      'content-type': 'application/x-www-form-urlencoded',
                                      'wm-ctype': 'wxapp',
                                      'User-Agent': 'MeituanGroup/11.9.208',
                                  }, timeout=TIMEOUT)
                d6 = r6.json() if r6.status_code < 400 else {}
                if str(d6.get('code')) in ('0', '200'):
                    amt = ''
                    dd = d6.get('data')
                    if isinstance(dd, dict):
                        amt = dd.get('amount') or dd.get('couponAmount') or ''
                    lines.append('· 红包抽奖: 成功%s'
                                 % ((' %s元' % amt) if amt != '' else ''))
                else:
                    lines.append('· 红包抽奖: %s'
                                 % (d6.get('msg') or d6.get('message') or '无次数'))
            except Exception:
                lines.append('· 红包抽奖: 请求异常')

        return ok, '\n'.join(lines)

    except Exception as e:
        return False, '异常 %s: %s' % (type(e).__name__, e)
    finally:
        session.close()


def main():
    raw = (os.getenv('MEITUAN_ACCOUNTS') or '').strip()
    if not raw:
        print('未配置 MEITUAN_ACCOUNTS，退出')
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
