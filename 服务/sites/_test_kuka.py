# -*- coding: utf-8 -*-
import os, sys
sys.path.insert(0, '服务/sites')
from _testlib import load, chk, summary
M = load('服务/sites/kuka.py', 'kuka')

print('== 解析 ==')
a = M.parse_accounts('tok#cust')
chk('两字段', len(a)==1 and a[0]['token']=='tok' and a[0]['customer']=='cust', a)
chk('多账号', len(M.parse_accounts('t1#c1\nt2#c2'))==2)
chk('缺字段跳过', len(M.parse_accounts('onlytok'))==0)

def mock(handlers):
    orig = M.requests.Session
    class R:
        status_code=200
        def __init__(s,d): s._d=d
        def json(s): return s._d
    class S:
        trust_env=True
        def post(s,url,json=None,headers=None,timeout=None):
            for sub,d in handlers:
                if sub in url: return R(d)
            return R({'code':0,'data':{}})
        def close(s): pass
    M.requests.Session=S
    return orig

ACC = M.parse_accounts('tk#cu')[0]

print('== 全活动 ==')
o = mock([
    ('user/info', {'code':0,'data':{'nickName':'顾家','mobile':'13800138000'}}),
    ('scene/point', {'code':0,'data':5}),
    ('newWaterfall', {'code':0,'data':[{'id':'p1','title':'装修技巧'}]}),
    ('postOrder/like', {'code':0}),
    ('postOrder/collect', {'code':0}),
    ('postOrder/share', {'code':0}),
    ('likeSendPoint', {'code':0,'data':3}),
])
try: ok,msg = M.run_account(ACC,1)
finally: M.requests.Session=o
chk('全成功', ok, msg.replace('\n',' / '))
chk('用户', '顾家' in msg, msg.replace('\n',' / '))
chk('签到加分', '+5' in msg, msg.replace('\n',' / '))
chk('文章', '装修技巧' in msg, msg.replace('\n',' / '))
chk('点赞', '点赞: 成功' in msg, msg.replace('\n',' / '))
chk('收藏', '收藏: 成功' in msg, msg.replace('\n',' / '))
chk('分享', '分享: 成功' in msg, msg.replace('\n',' / '))
chk('互动积分', '+3' in msg, msg.replace('\n',' / '))

print('== 跳过社区 ==')
os.environ['KUKA_SKIP']='社区'
o = mock([('user/info',{'code':0,'data':{}}),('scene/point',{'code':0,'data':1})])
try: ok,msg = M.run_account(ACC,1)
finally: M.requests.Session=o; os.environ.pop('KUKA_SKIP',None)
chk('跳过', '已跳过' in msg, msg.replace('\n',' / '))
chk('无文章请求', '文章' not in msg, msg.replace('\n',' / '))

print('== 异常分支 ==')
o = mock([('user/info',{'code':401,'msg':'token失效'})])
try: ok,msg = M.run_account(ACC,1)
finally: M.requests.Session=o
chk('凭据失效', not ok and '重新抓包' in msg, msg)

o = mock([('user/info',{'code':0,'data':{}}),('scene/point',{'code':500,'msg':'活动结束'})])
try: ok,msg = M.run_account(ACC,1)
finally: M.requests.Session=o
chk('签到失败', not ok and '活动结束' in msg, msg.replace('\n',' / '))

os.environ['KUKA_ACCOUNTS']=''
chk('无配置', M.main()==0)
os.environ.pop('KUKA_ACCOUNTS',None)
sys.exit(summary())
