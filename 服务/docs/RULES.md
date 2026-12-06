# 项目规约（RULES）

> 本文件是**唯一权威约定**。任何代码、清单、数据格式的改动，先改这里，再改实现。
> 目的：避免改到一半回头重做，避免 94 站的配置散落在多处。

---

## 1. 目录结构

```
qinglong/
├── 服务/                          # 本项目自建的支撑服务（入库）
│   ├── docs/                      # 规约与设计文档
│   │   ├── RULES.md               # 本文件：唯一权威约定
│   │   ├── YYB部署说明.md          # YYB Go 部署与配置
│   │   └── 环境变量说明.md         # 所有环境变量清单
│   ├── registry/                  # 站点注册表（唯一数据源）
│   │   ├── sites.yaml             # 94 站主数据 —— 人工维护，唯一真相
│   │   ├── schema.json            # 字段定义与校验规则
│   │   └── build.py               # 由 sites.yaml 生成三份清单
│   └── code_sites/                # code 站脚本（直连 YYB 取码）
├── 采集/                          # 外部仓库克隆（gitignore，非本项目代码）
├── pending/                       # 待适配论坛（gitignore）
│
├── <站点名>.py                    # 根目录：已适配的成品脚本（扁平，历史约定）
└── .ai/                           # AI 协作参数备忘（gitignore）
```

### 1.1 命名规则

| 对象 | 规则 | 例 |
|---|---|---|
| 站点 ID | 小写英文/拼音，下划线分隔，全局唯一 | `opposhop`、`yili` |
| 站点显示名 | 中文，与小程序/App 内名称一致 | `OPPO商城` |
| 已适配脚本 | 中文站点名 `.py`，扁平放根目录 | `电信全任务.py` |
| 待开发脚本 | 放 `服务/sites/<站点ID>/` 下 | `服务/sites/opposhop/main.py` |
| 环境变量 | 站点ID 大写 + 语义后缀 | `OPPOSHOP_TOKEN` |

---

## 2. 站点注册表（唯一数据源）

**所有站点信息只允许写在 `服务/registry/sites.yaml`。** 不得在脚本、清单、文档中重复硬编码。

### 2.1 字段定义

```yaml
- id: opposhop                    # 必填，唯一 ID
  name: OPPO商城                   # 必填，显示名
  category: F-品牌积分             # 必填，见 §2.2
  status: adapted                 # 必填 adapted | todo | dropped
  appid: wxe705c556754a1de2       # 选填，小程序 appid（code 服务用）
  host: hd.opposhop.cn            # 选填，业务主域名
  auth: [code, cookie]            # 必填，见 §2.3
  difficulty: 5                   # 必填 1-5
  activities:                     # 必填，活动项（中文）
    - 签到
    - 抽奖
  notes: 需 code 服务           # 选填，风险/前置条件说明
  local_script: 电信全任务.py      # 选填，仅 status=adapted 时填
  source:                         # 选填，参考实现
    - 采集/code-collection-share/code/待测试/OPPO会员中心_code版.py
```

### 2.2 分类枚举（固定，不新增）

| ID | 显示名 |
|---|---|
| `B` | 出行服务 |
| `C` | 网盘/会员权益 |
| `D` | 茶饮餐饮 |
| `E` | 论坛保号 |
| `F` | 品牌积分 |
| `G` | 情报提醒 |
| `H` | 其他品牌 |

### 2.3 认证方式枚举（固定）

| 值 | 含义 | 能否无人值守 |
|---|---|---|
| `code` | 微信小程序 code（需取码服务） | 依赖取码服务 |
| `token` | 静态 Token / Bearer | 是 |
| `cookie` | Cookie 串 | 是（会过期） |
| `password` | 账号密码 | 是 |
| `qrcode` | 扫码 | 否，需人工介入 |
| `client` | 客户端凭据（抓包） | 是（会过期） |
| `appid` | AppID + 签名 | 是 |
| `refreshtoken` | RefreshToken | 是 |
| `none` | 无需凭据 | 是 |

### 2.3.1 取码来源（`code_source`，仅 auth 含 code 时有效）

**存在两套互不兼容的取码协议，必须在注册表里显式区分。**

| 值 | 协议 | 是否有现成实现 |
|---|---|---|
| `local` | `GET http://127.0.0.1:8088/login?appId=` → `{"err":0,"code":""}` | 本项目待实现 |
| `yyb` | `POST {YYB_SERVER}/wxapp/getCode` body `{ref,app_id}` | 第三方账号托管服务，需自备 |
| `none` | 脚本自行处理（如内置登录链路），无需外部取码 | 无需实现 |

约束：`auth` 含 `code` 时**必须**同时给出 `appid` 与 `code_source`。

### 2.4 状态定义

| 状态 | 含义 | 是否计入待办 |
|---|---|---|
| `adapted` | 根目录已有可运行脚本 | 否 |
| `todo` | 需改造，尚未实现 | 是 |
| `dropped` | 审核后决定不做 | 否（保留记录） |

---

## 3. 清单生成规则

三份产物**全部由 `registry/build.py` 生成**，不得手工编辑：

| 产物 | 来源 | 内容 |
|---|---|---|
| `采集/清单/活动清单.md` | sites.yaml | 站点汇总（A组已适配 / B组待开发） |
| `采集/清单/活动明细.md` | sites.yaml | 活动项拆解 |
| `采集/清单/活动评审表.md` + `.csv` | sites.yaml | 逐行裁决表 |

**校验规则**：build.py 必须验证
- `id` 唯一
- `category` 在枚举内
- `auth` 每个值在枚举内
- `difficulty` 在 1-5
- `status=adapted` 必须有 `local_script` 且文件存在
- `status=todo` 且有 `code` 认证必须有 `appid`

任何一条不过 → 构建失败，不产出文件。

---

## 4. code 服务协议

### 4.1 契约（不可更改，139 个脚本依赖）

```
GET http://<host>:8088/login?appId=<appid>

成功: {"err": 0, "code": "<微信临时code>"}
失败: {"err": <非0>, "msg": "<原因>"}
```

- 端口默认 `8088`，可用 `CODE_SERVER` 环境变量覆盖
- `code` 有效期 5 分钟，一次性使用
- 同一 appid 并发请求应复用未过期的 code

### 4.2 实现约束

- 服务端**不负责产生 code**（无法凭空生成），只负责接收、缓存、分发
- code 来源：脚本直连 YYB Go 的 `POST /wxapp/getCode`
- 必须通过环境变量 `YYB_BASE` / `YYB_REF` 配置，**代码中不保存任何地址**
- 未配置环境变量时脚本直接报错退出

详见 `docs/YYB部署说明.md` 与 `docs/环境变量说明.md`。

---

## 5. 改动流程

任何涉及站点信息的改动，必须按此顺序：

1. 改 `服务/registry/sites.yaml`
2. 跑 `python 服务/registry/build.py`（自动校验）
3. 校验通过后，三份清单自动更新
4. **禁止**直接编辑 `采集/清单/*.md`（会被下次构建覆盖）

---

## 6. 已知边界

- `采集/` 下的脚本是外部仓库，不修改、不提交
- code 服务只能解决 `auth` 含 `code` 的站点，其余认证方式不受益
- 站点被判定失效时，把 `status` 改为 `dropped` 并写 `notes`，不删除记录
