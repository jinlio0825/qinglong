# Qinglong 签到脚本

**93 个保留站点 · 92 个可运行脚本**（领克缺密钥无法实现）

## 用法

把 `scripts/` 下的 `.py` 复制到青龙的 `/ql/data/scripts/`，每站建一条定时任务。

## 依赖

```bash
pip3 install requests pycryptodome
```

## 站点构成

| 类别 | 数量 | 说明 |
|---|---:|---|
| 不需 code | 46 | Cookie / Token / 账密登录 |
| 需 code | 47 | 走微信小程序，需 YYB 取码 |

合计 93 站，其中 92 站有脚本。

## 环境变量

### 通用

| 变量 | 说明 |
|---|---|
| `PLUSPLUS_TOKEN` | PushPlus 推送（可选） |
| `QYWX_TOKEN` | 企业微信机器人（可选） |

### code 站必需（47 个）

```
YYB_BASE = http://192.168.x.x:8000
YYB_REF  = 1
YYB_TOKEN = 你的协议令牌（YYB 开启鉴权时）
```

未配置时脚本直接报错退出，不会回退到任何地址。

### 特定脚本

| 变量 | 脚本 |
|---|---|
| `YILI_SECRET` | yili.py |
| `HUARUNTONG_SECRET` | crv_wx.py |

## 状态说明

| 标记 | 含义 |
|---|---|
| ✅ | 实测签到成功 |
| ⚠️ | 脚本可运行，但需账号注册或额外条件 |
| ❌ | 上游接口已失效，脚本保留但大概率跑不通 |

### code 站实测状态

**✅ 跑通（14 站）**

voolga（敷尔佳）、xinchoyin（心相印）、purcotton（全棉时代）、
tencentmap（腾讯地图）、ctrip（携程）、chinamacro（万家乐）、
faw_toyota（一汽丰田）、dongfeng_nissan（东风日产）、
gac_toyota（广汽丰田）、baiwucha（白雾茶）、mawuwang（马伍旺）

其余 33 站的失败原因见下方「已知问题」。

**⚠️ 需额外条件**

- `mi_community.py` 小米社区 — 需真机登录一次生成首登票据
- `yeye_bupaocha.py` 爷爷不泡茶 — 签到成功但判定逻辑有误
- `myfoodie.py` 麦富迪 — 需先注册会员

**❌ 接口已失效**

| 脚本 | 站点 | 原因 |
|---|---|---|
| haagendazs.py | 哈根达斯 | 域名超时 |
| durex.py | 杜蕾斯 | 域名超时 |
| ambp.py | 安慕希 | 腾讯 WAF 拦截 |
| auntea_jenny.py | 沪上阿姨 | 接口缺参数 |
| taose.py | 桃色 | 登录接口已变 |
| qualcomm_fans.py | 骁龙骁友会 | 第三方服务下线 |
| yili.py | 伊利 | 接口方法不存在 |
| heytea.py | 喜茶 | 登录接口是推测的（401） |
| haidilao.py | 海底捞 | 登录需 openId 而非 code |
| mixue.py | 蜜雪冰城 | 签到被版本闸门拦截 |
| yihetang.py | 益禾堂 | 兑吧混淆方案变更 |

## 缓存

部分脚本在 `~/Documents/写代码/` 缓存 token。

**换微信号后必须清空该目录**，否则会读到旧会话导致误判：

```bash
rm -f ~/Documents/写代码/*.json
```

## 定时建议

错峰执行，相邻任务间隔 ≥3 分钟，避免同时取码触发 YYB 限流。

## 免责声明

仅用于技术学习，请勿用于商业用途。使用风险自负。
