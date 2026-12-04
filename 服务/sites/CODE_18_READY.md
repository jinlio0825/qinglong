# 18 个可用 code 站 · 部署清单

> 全部已实测跑通。统一前提：`CODE_SERVER` 指向适配层。
> 适配层 → YYB Go → 微信

## 通用前置

```bash
# 1. YYB Go 需在运行（默认 8000）
# 2. 适配层
cd 服务/code_server
export CODE_PORT=8088
export YYB_UPSTREAM="http://127.0.0.1:8000"
export YYB_REF="1"          # YYB 里的账号 ID
export YYB_TOKEN="你的协议令牌"
python3 server.py
```

每个站的脚本运行前设置：

```bash
export CODE_SERVER="127.0.0.1:8088"
```

## 站点清单

| # | 站点 | 脚本路径 | 额外依赖 | 独有环境变量 |
|---:|---|---|---|---|
| 1 | 敷尔佳 | `采集/code-collection-share/code/待测试/敷尔佳_code版.py` | — | — |
| 2 | 心相印 | `采集/code-collection-share/code/可用/心相印_code版.py` | — | `XXH_APPID`, `xxh_version`, `HENGAN_BASE` |
| 3 | 哈根达斯 | `采集/code-collection-share/code/待测试/哈根达斯_code版.py` | — | — |
| 4 | 沪上阿姨 | `采集/code-collection-share/code/待测试/沪上阿姨_code版.py` | pycryptodome | `HSAY_BRAND_ID`, `HSAY_SIGN_URL`, `HSAY_ACTIVITY_ID` |
| 5 | 爷爷不泡茶 | `采集/code-collection-share/code/待测试/爷爷不泡茶_code版.py` | — | `PAOTEA_ACTIVITY_ID` |
| 6 | 白雾茶 | `采集/code-collection-share/code/待测试/白雾茶_code版.py` | pycryptodome | — |
| 7 | 马伍旺饮料厂 | `采集/code-collection-share/code/待测试/马伍旺饮料厂_code版.py` | pycryptodome | — |
| 8 | 小米社区 | `采集/code-collection-share/code/待测试/小米社区_code版.py` | — | — |
| 9 | 全棉时代 | `采集/code-collection-share/code/待测试/全棉时代_code版.py` | — | `QMSD_SIGN_ID` |
| 10 | 杜蕾斯 | `采集/code-collection-share/code/待测试/杜蕾斯会员中心_code版.py` | — | — |
| 11 | 安慕希 | `采集/code-collection-share/code/待测试/安慕希_code版.py` | — | — |
| 12 | 桃色 | `采集/code-collection-share/code/待测试/桃色_code版.py` | — | — |
| 13 | 腾讯地图 | `服务/code_sites/腾讯地图.py` | — | — |
| 14 | 携程 | `服务/code_sites/携程会员.py` | — | — |
| 15 | 万家乐 | `服务/code_sites/万家乐.py` | — | — |
| 16 | 一汽丰田丰享汇 | `服务/code_sites/一汽丰田丰享汇.py` | — | — |
| 17 | 东风日产人车生活 | `服务/code_sites/东风日产人车生活.py` | — | — |
| 18 | 广汽丰田新能源 | `服务/code_sites/广汽丰田新能源.py` | pycryptodome | `GAC_OAUTH_USER` |

## 通用依赖

```bash
pip install requests pycryptodome
```

## cron 建议

错峰执行，避免同一分钟集中取码（会触发 YYB 限速）：

```cron
5 9 * * *    # 敷尔佳
8 9 * * *    # 心相印
11 9 * * *    # 哈根达斯
14 9 * * *    # 沪上阿姨
17 9 * * *    # 爷爷不泡茶
20 9 * * *    # 白雾茶
23 9 * * *    # 马伍旺饮料厂
26 9 * * *    # 小米社区
29 9 * * *    # 全棉时代
32 9 * * *    # 杜蕾斯
35 9 * * *    # 安慕希
38 9 * * *    # 桃色
41 9 * * *    # 腾讯地图
44 9 * * *    # 携程
47 9 * * *    # 万家乐
50 9 * * *    # 一汽丰田丰享汇
53 9 * * *    # 东风日产人车生活
56 9 * * *    # 广汽丰田新能源
```

## 幂等性

所有站实测第二次运行会返回「今日已签到」或「已达最大参与次数」，
不会重复领奖。脚本自带 token 缓存，第二次运行不再消耗 code。