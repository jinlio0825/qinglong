# 适配进度

> 由 `sites.yaml` 状态驱动。改注册表后跑 `python 服务/registry/build.py` 自动更新清单。
> 本文件记录人工维护的批次说明，**不替代注册表**。

## 当前进度

| 状态 | 数量 |
|---|---:|
| 已适配 adapted | 12 |
| 待开发 todo | 82 |
| 合计保留 | 94 |

## 已完成（12）

### 原有 7 站（根目录已有脚本）

| 站点 | 脚本 | 凭据 |
|---|---|---|
| 顺丰速运 | `sfsy.py` | Token |
| 夸克网盘 | `checkIn_Quark.py` | Cookie |
| 移动云盘 | `移动全任务.py` | Token |
| 吾爱破解 | `52破解签到.py` | Cookie |
| 中国电信 | `电信全任务.py` | 账号密码 |
| 中国联通 | `联通全套任务本.py` | 账号密码 |
| 什么值得买 | `SMZDM_checkin.py` | Token/Cookie |

### 本轮新适配 5 站（服务/sites/）

| 站点 | 脚本 | 凭据 | 测试 | 关键点 |
|---|---|---|---|---|
| 九号出行 | `ninebot.py` | deviceId#token#UA | 14 项 | 先查状态再签到，避免重复 |
| 日清体验馆 | `nissin.py` | Token | 17 项 | 签到+加购+抽奖+积分 |
| 华润通Ole | `crv_ole.py` | 5 字段 | 16 项 | 5 个请求头字段缺一不可 |
| 华润通999答题 | `crv_999.py` | token#mobile | 17 项 | 题目自带正确答案，自动作答 |
| 华润通微信版 | `crv_wx.py` | Token | 21 项 | AES-CBC + RSA-OAEP + HMAC-MD5 |

**合计 85 项测试全部通过。**

## 适配规范

所有脚本遵循 `服务/sites/_TEMPLATE.py` 结构：

1. 中文注释头（name/cron/功能/依赖/环境变量/获取方式/示例）
2. `notify()` 兼容青龙，无 notify 模块时降级为打印
3. `mask()` 日志脱敏
4. 多账号支持（换行 / `&` / 站点特定的 `#`）
5. 单账号函数返回 `(bool, 描述)`，主流程统一汇总
6. 成功返回 0，有失败返回 1

### 测试规范

每站配 `_test_<站点>.py`，用 `_testlib.py` 的 `load/chk/with_mock/summary`：

- 账号解析：单/多账号/分隔符/异常输入
- 业务分支：全成功、已签到、Token 失效、网络异常
- 主流程：无配置、全成功、有失败
- 全部 mock，不需要真账号

跑全量回归：

```bash
python 服务/sites/_regression_all.py
```

## 剩余 82 站分批计划

### 第一批：不需 code，难度 ≤2（20 站，可立即开工）

| 站点 | 凭据 | 脚本 |
|---|---|---|
| Epic免费游戏 | — | EpicFreeGames.py |
| WPS天天领福利 | Token | daily_benefits.py |
| vx健达福利社 | Token | jdfls.js |
| vx海天美味馆 | Token | htmwg.js |
| 嘉立创 | Token | sudojia_jlc.js |
| 奈雪的茶 | Token | sudojia_naixue.js |
| 得物森林 | Token | 得物森林.py |
| 微信读书 | Token/Cookie | weread.js |
| 极氪 | Token | gen_configs.py |
| 美团 | Token | mt.js |
| 美的会员 | Cookie | sudojia_midea.js |
| 金典 | Token | sudojia_jindian.js |
| 雀巢 | Token | sudojia_nestle.js |
| 霸王茶姬 | AppID | sudojia_bwtea.js |
| 顾家家居 | AppID | sudojia_kukahome.js |
| 麦当劳 | Token | maimen_signin.js |
| 七彩虹 | Token | 多彩商城_code版.py |
| 南方航空 | Token | sudojia_nfhk.js |
| 同程旅行 | Token | TongchengTravel.py |
| 小牛电动 | 账号密码 | sudojia_xniu.js |

### 第二批：依赖 code 服务（47 站，暂缓）

服务端已实现并通过测试，但 **code 的真实来源未定**（手机 Hook / 手动上报 / 上游拉取）。
**这是当前最大阻塞点**，需要先决策。

### 第三批：高难度（15 站）

| 站点 | 难度 | 阻塞原因 |
|---|---:|---|
| WPS任务中心 | 4 | 客户端凭据 |
| WPS签到抽奖 | 4 | 客户端凭据 |
| 爱奇艺 | 4 | Cookie + 风控 |
| 香蕉视频 | 3 | 扫码，需人工续期 |
| 森空岛 | 5 | 客户端凭据 |
| 海澜之家 | 4 | 客户端凭据 |
| 龙湖天街 | 5 | 客户端凭据 |
| 小黑盒 | 3 | 扫码 |
| 联想 | 4 | 客户端凭据 |
| 鸿星尔克 | 4 | 客户端凭据 |
| 滴滴 | 1 | 多脚本需筛选 |
| 领克 | 3 | 7 个脚本，最复杂 |
| 林里 | 3 | 用 YYB 第三方取码 |
| 名创优品 | 3 | 用 YYB 第三方取码 |
| 华润通文体未来荟 | 2 | 依赖 code |

## 已知风险

1. **code 服务阻塞 47 站**（占剩余 57%），不解决则这批无法落地
2. **7 站登录接口为推断未验证**：杜蕾斯、杰士邦安心、桃色、喜茶、捂碳星球、绿地尊享会、赚转鱼
3. **所有测试均为 mock**，真实接口可用性需真账号验证
