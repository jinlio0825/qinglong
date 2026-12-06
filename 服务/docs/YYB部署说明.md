# YYB Go 部署说明（code 取码服务）

> 目标：让 47 个 code 站脚本能自动拿到微信 `wx.login` code。
> 版本：**v0.3.15**（2026-12-02，最新）
> 项目：[525815266/YYB-Go-Enhanced](https://github.com/525815266/YYB-Go-Enhanced)

---

## 0. 先明确一件事：不需要 Docker

YYB Go **官方提供全平台原生二进制**，解压就能跑，不依赖 Docker：

| 平台 | 文件 |
|---|---|
| Linux x86_64 | `yyb-go-v0.3.15-linux-amd64.tar.gz` |
| Linux ARM64 | `yyb-go-v0.3.15-linux-arm64.tar.gz` |
| Linux ARMv7 | `yyb-go-v0.3.15-linux-armv7.tar.gz` |
| Windows | `yyb-go-v0.3.15-windows-amd64.zip` |
| macOS | `yyb-go-v0.3.15-darwin-amd64.tar.gz` |

Docker 只是"更省事"，不是必需。**下面给原生二进制方案**，Docker 方案放在最后备查。

---

## 1. 部署前你必须知道的三件事

### 1.1 它需要什么

- 一台**常开**的机器（NAS / VPS / 小主机 / 旧电脑都行）
- 能访问 `*.qq.com`、`*.weixin.qq.com`（国内网络）
- 手机微信（**只需扫码一次**）

### 1.2 风险提示（作者原文，不是我加的）

> 通过协议持续获取小程序 `wx.login` code 存在**触发微信上游风控及账号异常限制**的风险
>
> 已知风控表现：返回 `-12030` / `-13000`，**严重时可能导致手机真机端小程序登录临时受限**
>
> 一旦触发，**立即停跑并静置 30–48 小时**，切勿反复删号重扫

**用你自己的小号试，别用主微信。**

### 1.3 它解决什么、不解决什么

| 解决 | 不解决 |
|---|---|
| 扫码一次，之后自动续期 | 账号被微信吊销后仍需重扫 |
| 对任意 appid 换 code | 业务脚本本身的接口失效 |
| 多账号管理 | 47 个站的活动是否还活着 |

---

## 2. 安装（原生二进制，Linux 为例）

### 2.1 下载

```bash
# 建目录
mkdir -p /opt/yyb-go && cd /opt/yyb-go

# 下载（按你的架构选一个）
# x86_64：
wget https://github.com/525815266/YYB-Go-Enhanced/releases/download/v0.3.15/yyb-go-v0.3.15-linux-amd64.tar.gz
# ARM64（如群晖/树莓派）：
# wget https://github.com/525815266/YYB-Go-Enhanced/releases/download/v0.3.15/yyb-go-v0.3.15-linux-arm64.tar.gz

# 解压
tar -xzf yyb-go-v0.3.15-linux-amd64.tar.gz

# 校验（可选但建议）
wget https://github.com/525815266/YYB-Go-Enhanced/releases/download/v0.3.15/checksums.txt
sha256sum -c checksums.txt --ignore-missing
```

### 2.2 配置

```bash
cp .env.example .env
vi .env
```

**最小配置**（改这几项就够）：

```ini
# 监听地址：0.0.0.0 才能被其他机器访问
YYB_BIND_ADDRESS=0.0.0.0
YYB_PORT=8000

# 数据库（默认 SQLite，不用改）
YYB_AUTH_DRIVER=sqlite
YYB_AUTH_DSN=

# 协议令牌（强烈建议设置，否则任何能访问的人都能取码）
YYB_PROTOCOL_TOKEN=换成你自己的随机字符串

# 公网/HTTPS 部署才开，内网 HTTP 用 false
YYB_COOKIE_SECURE=false
```

### 2.3 启动

```bash
chmod +x yyb-go-linux-amd64
./yyb-go-linux-amd64
```

看到监听 8000 端口的日志就成了。

### 2.4 设为开机自启（systemd）

```bash
sudo tee /etc/systemd/system/yyb-go.service > /dev/null <<'EOF'
[Unit]
Description=YYB Go Enhanced
After=network.target

[Service]
Type=simple
WorkingDirectory=/opt/yyb-go
ExecStart=/opt/yyb-go/yyb-go-linux-amd64
Restart=always
RestartSec=5

[Install]
WantedBy=multi-user.target
EOF

sudo systemctl daemon-reload
sudo systemctl enable --now yyb-go
sudo systemctl status yyb-go
```

---

## 3. 扫码授权（关键步骤）

1. 浏览器打开 `http://你的服务器IP:8000`
2. **第一个注册的账号自动成为管理员**，设好密码
3. 进入「账号管理」→「扫码添加」
4. 选择渠道（**默认用「应用宝 YYB」**）
5. 手机微信扫码 → 确认登录
6. 扫码成功后，页面会显示账号 ID（如 `1`）

**这个账号 ID 后面要用到。**

---

## 4. 验证取码

在服务器上执行（把 `<TOKEN>` 和 `<APPID>` 换成实际值）：

```bash
curl -X POST http://127.0.0.1:8000/wxapp/getCode \
  -H 'Content-Type: application/json' \
  -H 'Authorization: Bearer <TOKEN>' \
  -d '{"ref":"1","app_id":"wx4080846d0cec2fd5"}'
```

成功返回类似：

```json
{"code": "081abc...", "data": {"code": "081abc..."}}
```

`wx4080846d0cec2fd5` 是益禾堂的 appid，可以拿来测试。

**失败对照**：

| 现象 | 原因 |
|---|---|
| `401` | 协议令牌没配或填错 |
| `409 rescan_required` | 账号失效，需重新扫码 |
| `502` | 该 appid 没授权，或上游拒绝 |
| `-12030 / -13000` | **触发风控**，立刻停跑静置 30-48 小时 |

---

## 5. 接到站点脚本上（已内置支持）

脚本已改为**直连 YYB**，不需要额外的中间服务。

```
站点脚本 → POST {YYB_BASE}/wxapp/getCode → YYB Go → 微信
```

### 5.1 脚本侧配置

只需两个环境变量：

```bash
export YYB_BASE="http://192.168.x.x:8000"   # YYB 地址，局域网即可
export YYB_REF="1"                          # YYB 里的账号 ID
export YYB_TOKEN="你的协议令牌"              # 若开启了协议鉴权
```

**不配置会直接报错退出**，不会连到任何硬编码地址。

### 5.2 验证

```bash
# 直接测试 YYB 取码
curl -X POST http://192.168.x.x:8000/wxapp/getCode   -H 'Content-Type: application/json'   -H 'Authorization: Bearer <你的协议令牌>'   -d '{"ref":"1","app_id":"wx0e6ed4f51db9d078"}'
```

成功返回：

```json
{"code":0,"msg":"success","data":{"result":{"code":"0d1BHQkl220ZTi4jWPll2VRJDm2BHQk0"}}}
```

### 5.3 青龙面板配置

在面板「环境变量」中新建：

```
YYB_BASE = http://192.168.x.x:8000
YYB_REF  = 1
```

`YYB_BASE` 用**局域网地址**即可，无需公网暴露。
青龙容器需能访问该地址。

### 5.4 多账号

`YYB_REF` 指定用哪个 YYB 账号。多账号场景可：
- 起多个任务，各自设置不同的 `YYB_REF`
- 或按站点拆分到不同容器的环境变量

---

## 6. Docker 方案（备查）

如果你更喜欢 Docker：

```bash
git clone https://github.com/525815266/YYB-Go-Enhanced.git
cd YYB-Go-Enhanced
cp .env.example .env

docker network create qinglong_default 2>/dev/null || true

mkdir -p data/db data/avatars data/qr
docker run --rm --user 0 --entrypoint sh \
  -v "$PWD/data:/data" ghcr.io/525815266/yyb-go-enhanced:latest \
  -c 'chown -R yyb:yyb /data/db /data/avatars /data/qr'

docker compose up -d --no-build
```

---

## 7. 常用运维

```bash
# 看日志
sudo journalctl -u yyb-go -f

# 重启
sudo systemctl restart yyb-go

# 备份数据（账号凭据都在这）
cp /opt/yyb-go/data/db/*.db /你的备份位置/

# 升级（替换二进制即可，数据不动）
# 1. 停服务  2. 下新版本  3. 替换二进制  4. 启服务
```

---

## 8. 安全建议

1. **不要暴露到公网**。内网 / VPN / Tailscale 访问即可
2. **必须设 `YYB_PROTOCOL_TOKEN`**，否则谁都能拿你的号取码
3. 如果非要公网，套 HTTPS 反向代理，并设 `YYB_COOKIE_SECURE=true`
4. `.env` 和 `data/` 目录**不要提交到任何仓库**

---

## 9. 排障速查

| 问题 | 处理 |
|---|---|
| 页面打不开 | 检查 `YYB_BIND_ADDRESS=0.0.0.0` 和防火墙 |
| 扫码后立刻失效 | 检查服务器时间是否准确（差太多会失败） |
| 取码一直 502 | 换一个 appid 试；可能是该小程序未授权 |
| 触发 `-12030` | **停跑，静置 30-48 小时**，期间不要重扫 |
| 面板连不上 | 确认 `YYB_QINGLONG_SERVER` 和方向（一个是 YYB 访问面板，一个是面板回连 YYB） |

---

## 附：官方文档索引

- 主 README：https://github.com/525815266/YYB-Go-Enhanced
- 协议接口说明：`docs/protocol-api.md`
- 部署排错：`docs/` 目录下对应文档
- 在线演示（虚构数据）：README 里的「在线演示」链接
