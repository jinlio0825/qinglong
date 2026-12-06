# 企迈（qmai）平台脚本修复记录

> 排查日期：2026-12-04
> 涉及：爷爷不泡茶（yeye_bupaocha.py）、沪上阿姨（auntea_jenny.py）

## 平台机制

两家都是**企迈 qmai 白标平台**（`webapi.qmai.cn`），共用一套接口：

| 接口 | 用途 |
|---|---|
| `/web/account-center/oauth/mini-app-login` | code 换 qm-user-token |
| `/web/cmk-center/sign/userSignStatistics` | 查签到统计 |
| `/web/cmk-center/sign/takePartInSign` | 签到 |
| `/web/catering/crm/points-info` | 查积分 |

## 发现的关键机制

### 1. 签到活动 ID 按月轮换

`takePartInSign` 的 `activityId` 不是永久的：
- 「有积分快要失效的下月 1 号会变」（上游脚本注释原文）
- 过期后报 `120015 活动不存在`（沪上阿姨）/ `活动不在进行中`（爷爷不泡茶）
- **只能抓包获取新 ID**，服务端无列表接口可枚举

### 2. 登录协议差异

| 品牌 | 登录方式 | brandId |
|---|---|---|
| 爷爷不泡茶 | **明文 JSON**（code+appid） | 不需要 |
| 沪上阿姨 | AES-GCM 加密 | **必须**（报 10102 品牌Id为空） |

沪上阿姨的 brandId 只能真机抓包登录请求体获得。

### 3. 修复尝试记录

- 沪上阿姨登录体加 `appid`：无效，仍报品牌Id为空 → **必须抓包拿 brandId**
- 换明文协议：无效，该租户被平台配置为加密必须
- 哈根达斯 http 80 走通但登录路径 404：接口是猜的，放弃
- 安慕希：腾讯 WAF 按 IP 信誉拦截，换 chrome/safari TLS 指纹均 403 → 需换出口 IP 或放弃
- 杜蕾斯：443/80 全关，服务器下线 → 放弃

## 待用户抓包项

| 参数 | 站点 | 抓包位置 |
|---|---|---|
| `activityId` | 爷爷不泡茶 | 小程序签到页任意请求体 |
| `activityId` + `brandId` | 沪上阿姨 | 登录请求体 + 签到请求体 |

## 抓包后的配置方式

```bash
# 爷爷不泡茶
export PAOTEA_ACTIVITY_ID="新活动ID"

# 沪上阿姨
export HSAY_BRAND_ID="品牌ID"
export HSAY_ACTIVITY_ID="新活动ID"
```

环境变量优先级高于脚本内默认值，无需改代码。
