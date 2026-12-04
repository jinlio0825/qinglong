# -*- coding: utf-8 -*-
"""
name: Epic 免费游戏提醒
cron: 0 8 * * 6

Epic Games 每周免费游戏查询与提醒。直接调用 Epic Store GraphQL 接口，
无需任何凭据；输出本周免费与下周即将免费的清单。

功能:
1. 查询免费游戏列表 (GET /freeGamesPromotions)
2. 筛选「本周免费」（discountPrice == 0）
3. 筛选「即将免费」（upcomingPromotionalOffers）
4. 推送清单（不再合成图片，改为纯文字，降低依赖）

依赖: pip install requests

环境变量（全部可选）:
    EPIC_LOCALE    语言地区，默认 zh-CN
    EPIC_COUNTRY   国家代码，默认 CN

说明:
    原脚本会下载字体、合成封面图推送到 Telegram。
    本适配版去掉了图片合成（依赖 PIL + 字体下载，易失败），
    改为纯文字清单，信息完整且稳定。
"""

import os
import sys
import traceback
from datetime import datetime, timezone, timedelta

try:
    import requests
except ImportError:
    print('缺少依赖: pip install requests')
    sys.exit(1)

SITE_NAME = 'Epic免费游戏'
LOCALE = os.environ.get('EPIC_LOCALE', 'zh-CN')
COUNTRY = os.environ.get('EPIC_COUNTRY', 'CN')
URL = 'https://store-site-backend-static-ipv4.ak.epicgames.com/freeGamesPromotions'
TIMEOUT = 30
_TZ_BJ = timezone(timedelta(hours=8))


def notify(title, content):
    try:
        from notify import send
        send(title, content)
    except Exception:
        print('[通知] 未加载 notify 模块，跳过')


def bj_time(iso_str):
    """ISO 时间转北京时间 MM-DD HH:MM"""
    try:
        dt = datetime.fromisoformat(iso_str.replace('Z', '+00:00'))
        return dt.astimezone(_TZ_BJ).strftime('%m-%d %H:%M')
    except Exception:
        return iso_str or ''


def find_image(images):
    """按优先级挑一张封面图"""
    if not images:
        return ''
    pref = {'DieselStoreFrontWide': 0, 'OfferImageTall': 1,
            'Thumbnail': 2, 'OfferImageWide': 3, 'featuredMedia': 4}
    best, best_rank = '', 99
    for img in images:
        t = img.get('type', '')
        rank = pref.get(t, 50)
        if rank < best_rank and img.get('url'):
            best, best_rank = img['url'], rank
    return best


def extract_price(elem):
    """取原价（分）"""
    try:
        return elem.get('price', {}).get('totalPrice', {}).get('originalPrice', 0) / 100
    except Exception:
        return 0


def extract_free_dates(offers):
    """从促销 offers 提取 (开始, 结束) 列表"""
    out = []
    for offer in offers or []:
        for promo in offer.get('promotionalOffers', []) or []:
            start = promo.get('startDate', '')
            end = promo.get('endDate', '')
            if start and end:
                out.append((bj_time(start), bj_time(end)))
    return out


def fetch_data():
    params = {'locale': LOCALE, 'country': COUNTRY, 'allowCountries': COUNTRY}
    r = requests.get(URL, params=params, timeout=TIMEOUT)
    r.raise_for_status()
    return r.json()


def parse_games(data):
    """返回 (本周免费, 即将免费)"""
    if not data:
        return [], []
    elements = (data.get('data', {}).get('Catalog', {})
                .get('searchStore', {}).get('elements', []) or [])

    current, upcoming = [], []
    seen = set()

    for elem in elements:
        if elem.get('offerType') != 'BASE_GAME' or elem.get('status') != 'ACTIVE':
            continue

        title = elem.get('title', 'Unknown')
        slug = elem.get('urlSlug') or (elem.get('productSlug') or '').replace('/home', '')
        url = 'https://store.epicgames.com/zh-CN/p/%s' % slug if slug else ''

        game = {
            'title': title,
            'url': url,
            'price': extract_price(elem),
        }

        promotions = elem.get('promotions')
        if not promotions:
            continue

        # 本周免费：折扣价为 0
        offers = promotions.get('promotionalOffers') or []
        if offers:
            dp = elem.get('price', {}).get('totalPrice', {}).get('discountPrice', -1)
            if dp == 0:
                dates = extract_free_dates(offers)
                if dates:
                    game['start'], game['end'] = dates[0]
                    current.append(game)
                    seen.add(title)

        # 即将免费
        up = promotions.get('upcomingPromotionalOffers') or []
        if up:
            dates = extract_free_dates(up)
            if dates and title not in seen:
                game['start'], game['end'] = dates[0]
                upcoming.append(game)

    return current, upcoming


def render(current, upcoming):
    """生成文字清单"""
    lines = []

    if current:
        lines.append('【本周免费】共 %d 款' % len(current))
        for g in current:
            price = ('  原价 ¥%.0f' % g['price']) if g.get('price') else ''
            lines.append('· %s%s' % (g['title'], price))
            lines.append('  领取期: %s ~ %s' % (g.get('start', ''), g.get('end', '')))
            if g.get('url'):
                lines.append('  %s' % g['url'])
    else:
        lines.append('【本周免费】暂无')

    if upcoming:
        lines.append('')
        lines.append('【即将免费】共 %d 款' % len(upcoming))
        for g in upcoming:
            price = ('  原价 ¥%.0f' % g['price']) if g.get('price') else ''
            lines.append('· %s%s' % (g['title'], price))
            lines.append('  免费期: %s ~ %s' % (g.get('start', ''), g.get('end', '')))
            if g.get('url'):
                lines.append('  %s' % g['url'])

    return '\n'.join(lines)


def main():
    print('%s：查询中...' % SITE_NAME)
    try:
        data = fetch_data()
    except Exception as e:
        msg = '查询失败: %s: %s' % (type(e).__name__, e)
        print(msg)
        notify(SITE_NAME, msg)
        return 1

    current, upcoming = parse_games(data)
    print('本周免费 %d 款，即将免费 %d 款\n' % (len(current), len(upcoming)))

    content = render(current, upcoming)
    print(content)
    notify(SITE_NAME, content)

    # 无游戏也不算失败（可能本周确实没有）
    return 0


if __name__ == '__main__':
    try:
        sys.exit(main())
    except Exception:
        traceback.print_exc()
        sys.exit(1)
