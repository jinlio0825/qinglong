# -*- coding: utf-8 -*-
"""Epic 免费游戏测试"""
import os
import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _testlib import load, chk, summary

M = load('服务/sites/epic.py', 'epic')

print('== 时间转换 ==')
chk('UTC 转北京时间', M.bj_time('2026-01-01T00:00:00.000Z') == '01-01 08:00',
    M.bj_time('2026-01-01T00:00:00.000Z'))
chk('空值不崩', M.bj_time('') == '', M.bj_time(''))
chk('非法值原样返回', M.bj_time('bad') == 'bad')

print('== 图片优先 ==')
imgs = [{'type': 'Thumbnail', 'url': 'a'},
        {'type': 'DieselStoreFrontWide', 'url': 'b'},
        {'type': 'OfferImageTall', 'url': 'c'}]
chk('优先 DieselStoreFrontWide', M.find_image(imgs) == 'b', M.find_image(imgs))
chk('空列表返回空串', M.find_image([]) == '')
chk('无匹配类型取首个', M.find_image([{'type': 'X', 'url': 'z'}]) == 'z')

print('== 促销期提取 ==')
offers = [{'promotionalOffers': [
    {'startDate': '2026-01-01T00:00:00.000Z', 'endDate': '2026-01-08T00:00:00.000Z'}
]}]
d = M.extract_free_dates(offers)
chk('提取一对时间', len(d) == 1 and d[0][0] == '01-01 08:00', d)
chk('空 offers 返回空', M.extract_free_dates([]) == [])
chk('缺字段跳过', M.extract_free_dates([{'promotionalOffers': [{}]}]) == [])

print('== 游戏解析 ==')
DATA = {'data': {'Catalog': {'searchStore': {'elements': [
    # 本周免费
    {'offerType': 'BASE_GAME', 'status': 'ACTIVE', 'title': 'GameA',
     'urlSlug': 'game-a',
     'price': {'totalPrice': {'discountPrice': 0, 'originalPrice': 9900}},
     'promotions': {'promotionalOffers': [
         {'promotionalOffers': [{'startDate': '2026-01-01T00:00:00.000Z',
                                 'endDate': '2026-01-08T00:00:00.000Z'}]}]}},
    # 即将免费
    {'offerType': 'BASE_GAME', 'status': 'ACTIVE', 'title': 'GameB',
     'productSlug': 'game-b/home',
     'price': {'totalPrice': {'discountPrice': 5000, 'originalPrice': 5000}},
     'promotions': {'upcomingPromotionalOffers': [
         {'promotionalOffers': [{'startDate': '2026-01-08T00:00:00.000Z',
                                 'endDate': '2026-01-15T00:00:00.000Z'}]}]}},
    # 非 0 价，不算免费
    {'offerType': 'BASE_GAME', 'status': 'ACTIVE', 'title': 'GameC',
     'price': {'totalPrice': {'discountPrice': 9900, 'originalPrice': 9900}},
     'promotions': {'promotionalOffers': [
         {'promotionalOffers': [{'startDate': '2026-01-01T00:00:00.000Z',
                                 'endDate': '2026-01-08T00:00:00.000Z'}]}]}},
    # 非 GAME 类型，忽略
    {'offerType': 'DLC', 'status': 'ACTIVE', 'title': 'DLC1'},
]}}}}

cur, up = M.parse_games(DATA)
chk('本周免费 1 款', len(cur) == 1, len(cur))
chk('识别 GameA', cur[0]['title'] == 'GameA', cur)
chk('原价换算正确', cur[0]['price'] == 99, cur[0]['price'])
chk('URL 正确', cur[0]['url'].endswith('game-a'), cur[0]['url'])
chk('即将免费 1 款', len(up) == 1, len(up))
chk('识别 GameB', up[0]['title'] == 'GameB', up)
chk('productSlug 去掉 /home', up[0]['url'].endswith('game-b'), up[0]['url'])
chk('非 0 价不进本周', all(g['title'] != 'GameC' for g in cur))
chk('DLC 被忽略', all(g['title'] != 'DLC1' for g in cur + up))

print('== 空数据 ==')
chk('None 不崩', M.parse_games(None) == ([], []))
chk('空 elements 不崩', M.parse_games({'data': {'Catalog': {'searchStore': {'elements': []}}}}) == ([], []))

print('== 渲染 ==')
txt = M.render(cur, up)
chk('含本周免费标题', '【本周免费】' in txt, txt[:60])
chk('含即将免费标题', '【即将免费】' in txt, txt[:60])
chk('含游戏名 GameA', 'GameA' in txt)
chk('含原价', '99' in txt, txt[:120])
chk('空列表渲染不崩', isinstance(M.render([], []), str))

print('== 主流程（mock）==')
def mock_fetch(resp):
    orig = M.fetch_data
    def fake():
        if isinstance(resp, Exception):
            raise resp
        return resp
    M.fetch_data = fake
    return orig

o = mock_fetch(DATA)
try:
    rc = M.main()
finally:
    M.fetch_data = o
chk('正常查询返回 0', rc == 0, rc)

o = mock_fetch(RuntimeError('网络不通'))
try:
    rc = M.main()
finally:
    M.fetch_data = o
chk('查询失败返回 1', rc == 1, rc)

o = mock_fetch({'data': {'Catalog': {'searchStore': {'elements': []}}}})
try:
    rc = M.main()
finally:
    M.fetch_data = o
chk('本周无游戏仍返回 0', rc == 0, rc)

sys.exit(summary())
