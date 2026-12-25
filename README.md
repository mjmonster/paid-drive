# PaidDrive

一个轻量的付费图片集 MVP：在手机上左右滑动一叠图片卡片，先预览三张图片，一次购买固定合集，之后可反复查看和下载。后端使用 Python/FastAPI，数据库使用 SQLite；前端为原生 HTML、CSS 和 JavaScript，不需要 Node 构建流程。

**当前交付状态：**项目可在明确标注的演示模式下运行，内含九幅原创矢量风景占位插画，以及不可扫码的微信客服占位图。插画用于展示，不是实拍照片。目前尚未部署到腾讯云 CVM。部署手册已核对相邻足球项目的权威 `docs/DEPLOYMENT-TENCENT.md`：复用已有腾讯云服务器的宿主机 Nginx、Certbot 和 Docker，为 PaidDrive 增加独立 Compose 项目及回环端口 8091。服务器当前状态仍需上线前复查；真实图片尚未导入。

## 项目位置与部署手册

当前 Mac 工作目录为 **`/Users/mewtwo/Workspace/PaidDrive`**，与 `soccer-match-analyzer` 并列，源码已存入私有仓库 [mjmonster/paid-drive](https://github.com/mjmonster/paid-drive)。现有目录无需再次安装。仅当从源码包安装到一个尚不存在的 Mac 目录时，才使用下面的安装器：

```bash
python3 scripts/install_macos_workspace.py --dry-run
python3 scripts/install_macos_workspace.py
```

安装脚本要求 `/Users/mewtwo/Workspace` 已存在，拒绝覆盖任何已有目标目录；不会修改足球项目或原始图片。实际复制只允许在 macOS 上运行。

- [Mac 工作区安装说明](docs/MAC_WORKSPACE_SETUP.md)：落盘位置、安装范围、本地启动。
- [腾讯云 CVM 与子域名详细部署手册](docs/TENCENT_CVM_DEPLOYMENT.md)：已有服务器检查、域名解析、Docker、目录权限、Nginx、HTTPS、ZPay、邮箱、验证、备份、更新与回滚。
- [验证记录](VALIDATION.md)：已经完成的检查，以及仍需在真实服务器和手机上验证的部分。

**现有 CVM 拓扑已按足球项目文档核对。**足球应用本身使用原生 systemd 和端口 8090，另一站点已经使用 Docker。PaidDrive 使用现成的 Python 3.12 容器，复用宿主机代理。详细手册采用 `/opt/paiddrive` 保存源码、`/var/lib/paiddrive` 保存运行数据和真实内容；其服务器专用 Compose override 会替换下文便携模板的相对目录挂载。

## 已包含的功能

- 每个合集有独立公开链接，以叠卡形式展示图片，支持左右滑动浏览。
- 前三张展示真实的免费预览图片；后续卡片展示合成的剪影／模糊占位画面和解锁提示。
- 一次购买后可反复查看、下载单张图片，或下载整个合集的 ZIP 文件。
- 邮箱为选填项，也可以在仍有购买权限的浏览器里稍后添加。
- 邮箱验证与临时、单次使用的访问恢复链接；无需设置密码或注册账号。
- 当前浏览器记住访问状态；丢失访问时可通过微信客服人工处理。
- 展示订单编号，方便客服查找交易；订单编号本身不能解锁内容。
- 演示模式提供明确标注的模拟支付；真实支付通过单独配置的 ZPay 接口接入。

- 后台「AI 分身（测试）」：为UP主写 AI 人设，以测试粉丝的身份试聊，给回复评分，查看和修改 AI 的记忆。仅限后台，粉丝无法使用；开放前必须完成 [AI_COMPANION.md](docs/AI_COMPANION.md) 里的清单。

本版本不包含创作者注册、网页上传、分账提现、周期订阅或永久兑换码。

## 叠卡画廊与解锁方式

页面围绕一叠可横向滑动的图片卡片展开，购买入口与当前合集放在一起，不使用长图片网格或购买侧栏。买家可以先逐张看完前三张免费图片，再继续滑动查看尚未解锁的卡片位置。

未解锁卡片中的剪影、色块和模糊效果由独立的占位图形合成，**不包含对应付费原图的像素**。网页不会先下载付费原图，再用 CSS 模糊或遮罩隐藏。后端对每次付费图片和合集 ZIP 请求检查购买权限；单纯更改页面样式、猜测文件地址或修改回跳参数都不能代替购买。

一次付款解锁整个固定合集，不需要逐张付费。确认付款后，原来的占位卡片替换为真实图片，仍可在同一叠卡画廊中继续浏览，并使用单张或整套下载入口。购买权限记录在服务器，邮箱恢复和微信人工客服流程保持不变。

这里提供的是付费访问控制，不是 DRM。已购买的用户可以下载图片，因此不承诺阻止其截图、复制或再次分享已取得的文件。

## 手机端使用说明

网站以手机浏览为主要使用场景，桌面端也使用同一套叠卡浏览方式。浏览、预览、购买、恢复访问和联系客服均通过网页完成。横向手势用于切换卡片，纵向滚动用于正常浏览页面；具体设备上的手势和布局检查结果见 `VALIDATION.md`。

- **微信内打开与系统浏览器的会话可能不同。**在微信里购买后，改用 Safari 或 Chrome 打开链接，不一定会直接带上原先的解锁状态。已验证邮箱的买家可以通过邮箱恢复；没有绑定邮箱的买家可以联系微信客服核实订单。
- **ZIP 下载得到的是压缩文件。**它不会直接把整套图片保存到手机相册。买家需要在手机的文件管理应用中打开、解压，再按需保存图片；也可以单独打开和下载图片。
- **真实微信 H5 支付和支付后回跳尚未完成验证。**没有商户配置和真实移动设备验证，不能保证微信内浏览器、Safari、Chrome 的支付跳转行为完全一致。上线前需要用实际域名和支付通道分别检查。
- 同一部手机无法直接用相机扫描自己屏幕上的客服二维码。支持面板显示真实二维码后，用户可以尝试长按图片或保存二维码；如果浏览器只下载到文件目录，可以截图，再在微信扫一扫中从相册选择。当前二维码只是清楚标注的占位图。

## 在 Mac 上本地运行

使用已安装的 Python 3.12，在项目目录中执行；先用 `python3.12 --version` 确认解释器：

```bash
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

打开 [http://localhost:8000/c/slow-days](http://localhost:8000/c/slow-days)。默认配置为 `APP_MODE=demo`、`APP_URL=http://localhost:8000`，邮件写入本地文件。点击页面中的**模拟支付**可以验证解锁流程，不会向任何人收款；真实支付模式下不能调用模拟支付接口。

本地 `uvicorn` 不会自动读取 `.env`，而是使用默认值和已导出的环境变量。例如需要换一个本地端口：

```bash
APP_URL=http://localhost:8010 python -m uvicorn app.main:app --host 127.0.0.1 --port 8010
```

数据库和演示邮件目录位于 `data/`。测试邮箱验证或恢复访问时，可填写测试邮箱，再打开 `data/outbox/` 中生成的 `.eml` 文件，使用其中的链接。演示邮件只保存在本地，不会真的发送到邮箱；该目录没有公开的网页访问入口。打开链接后仍需点击确认，链接预览请求不会直接消耗恢复凭证。

## 导入你的图片集

在存有图片的 Mac 上，进入本项目目录后执行：

```bash
python scripts/import_collection.py /Users/mewtwo/Images --slug my-collection --title "我的图片集" --price-cents 1900
```

脚本会复制支持的图片文件到带版本号的合集目录，并更新 `content/collections.json`。修改目录配置或导入图片后，重启应用，再打开 `/c/my-collection` 查看。

如果手动配置，请参照已有的 `content/collections.json`。每个合集包含 `id`、`slug`、`version`、`title`、`subtitle`、`description`、`creator`、`price_cents`、`currency`、`preview_count` 和有序的 `items` 列表。每张图片包含 `id`、相对于 `content/` 的 `file` 路径、`title`、`width` 和 `height`。价格以整数分表示，例如 `1900` 表示人民币 19.00 元；当前 ZPay 适配器使用人民币。

`items` 的顺序决定哪三张图片可以免费预览。预览数量之外至少要保留一张付费图片。文件路径只能位于 `CONTENT_ROOT` 内；不要通过 nginx 的 `root`/`alias`、静态目录挂载或公开对象存储，把整个原图目录直接暴露出去。

### 固定合集与版本更新

应用首次加载一个合集版本后，该版本的图片文件、排列顺序和预览范围就会固定。直接修改图片字节或图片集合而不更换版本号，应用会拒绝加载。价格和说明文案可以为后续订单调整，已创建的订单保留当时确认的价格。

如果要出售另一套图片，应创建新的版本及独立文件目录。保留旧文件，方便之前的买家继续访问自己购买的版本。不要通过覆盖或删除已售出图片的方式更新合集。

### 替换微信客服占位图

例如，将真实二维码放到 `content/support/wechat.png`。本地运行时，将 `SUPPORT_QR_PATH` 设置为该文件的绝对路径；Docker 内使用 `/app/content/support/wechat.png`。支持面板会显示对应图片。留空时显示明确标注的占位图，该图不能扫码联系客服。

## 使用 Docker 部署到 CVM

**最短路径：**按 [docs/DEPLOY.md](docs/DEPLOY.md) 五步完成，服务器上只需运行 `scripts/deploy.sh check / install / https`，之后用 `update`、`backup`、`status` 日常维护。下文及详细手册保留作原理说明和排错参考。

完整操作顺序见 [腾讯云 CVM 与子域名详细部署手册](docs/TENCENT_CVM_DEPLOYMENT.md)。下文只概述本项目配置。使用前需要与足球分析器实际使用的 Docker/Compose、反向代理、域名和 TLS 配置核对。PaidDrive 使用独立的应用目录和代理站点配置。

默认服务只监听宿主机的 **127.0.0.1:8091**，由 nginx 或已有反向代理将公开子域名转发到该端口。SQLite 数据库持久化在 `./data`，合集文件从 `./content` 以只读方式挂载。此 MVP 使用一个应用工作进程。

**原图目录必须位于所有公开静态根目录之外。**附带的 nginx 模板只将请求转发到 FastAPI，没有把合集目录配置为 `root` 或 `alias`；应用的公开 `/assets` 也只服务 `app/static/`。应用启动时会检查解析符号链接后的路径：如果 `CONTENT_ROOT` 与公开静态目录重合或互相包含，就会拒绝启动。`./content:/app/content:ro` 只是供 Python 读取文件的只读挂载，本身不等于访问控制。适配现有 CVM 配置时，保留这一区分，让付费原图和 ZIP 始终经过后端购买权限检查，并关闭这类响应的共享缓存。

```bash
cp .env.example .env
chmod 600 .env
mkdir -p data
sudo chown -R 10001:10001 data
sudo chmod 700 data
sudo chgrp -R 10001 content
sudo find content -type d -exec chmod 750 {} +
sudo find content -type f -exec chmod 640 {} +
docker compose up -d --build
```

上述文件所有权命令用于 Linux CVM 的首次部署，`.env` 已存在时不要覆盖。容器以 UID/GID `10001` 运行，该身份需要读写数据目录、读取合集目录。导入脚本创建的合集目录默认较私密，因此每次导入或同步后都需重新检查内容组权限；保留运营账号为内容文件所有者。在 Mac 上快速预览时，建议直接使用前面的 Python 启动方式。

示例 `.env` 使用 `APP_URL=http://localhost:8091`，对应 Docker 演示端口。Compose 会读取 `.env`，并将数据库、合集和邮件目录覆盖为容器内路径。可以查看服务状态和启动错误：

```bash
docker compose ps
docker compose logs --tail=100 paid-drive
```

如果演示服务运行在远程 CVM，可使用 SSH 隧道从本机访问，不需要把 8091 端口直接开放到公网：

```bash
ssh -L 8091:127.0.0.1:8091 your-user@your-cvm-host
```

随后打开 [http://localhost:8091](http://localhost:8091)。随包提供的演示配置不用于真实收款，也不应通过公开反向代理暴露；模拟支付能够解锁合集。初始 HTTP 模板仅开放证书验证文件，其余请求返回准备中的 503 页面。

`PAIDDRIVE_PORT` 默认 `8091`；若端口被占用，需要同时调整该变量和 Nginx 上游。`FORWARDED_ALLOW_IPS` 应包含实际连接应用的可信代理地址。宿主机 Nginx 通过 Docker 映射端口访问时，该地址可能是 Docker 网桥网关；必须在该服务器上核实。配置方法见详细手册。修改环境变量后需重建容器配置，单独执行 `docker compose restart` 不会读取新的环境变量。

### 配置真实支付与邮件

在私有 `.env` 中设置：

| 配置项 | 真实运行环境中的值 |
| --- | --- |
| `APP_MODE` | `live` |
| `APP_URL` | 实际 HTTPS 站点源地址，例如 `https://drive.example.com`；不要包含路径或查询参数。 |
| `ZPAY_BASE_URL` | 现有 ZPay 接入实际使用的 HTTPS API 基础地址；代码会追加 `submit.php` 和 `api.php`，不要填写商户后台或完整接口路径。 |
| `ZPAY_PID`、`ZPAY_KEY` | 商户 ID 和商户密钥。 |
| `ZPAY_PAY_TYPE` | 仅支持 `alipay`（支付宝，默认），可留空。买家不选择付款方式。 |
| `MAIL_MODE` | `smtp` 开启邮件恢复；`disabled` 关闭邮箱收集和邮件恢复。 |
| `SMTP_HOST`、`SMTP_PORT`、`SMTP_FROM` | 邮件服务配置。 |
| `SMTP_USER`、`SMTP_PASSWORD` | 邮件服务需要的认证信息。 |
| `SMTP_STARTTLS` | STARTTLS 通常使用端口 587，值为 `true`；隐式 TLS 使用端口 465。 |
| `SUPPORT_QR_PATH` | 容器内真实客服二维码图片的路径。 |

真实支付模式要求 HTTPS 和完整的 ZPay 配置。文件邮件仅用于演示模式。SMTP 邮件任务持久化保存在 SQLite 中，由应用后台任务发送。如果 `MAIL_MODE=disabled`，当前浏览器仍可保留购买权限；需要恢复时使用微信客服人工处理。

ZPay 接入地址如下：

- 服务端通知：`https://your-domain/api/payments/zpay/notify`
- 浏览器回跳：`https://your-domain/payment/return`

支付确认由后端完成（与 soccer-match-analyzer 相同）：异步通知须通过 MD5 签名校验且金额与订单一致才会解锁；浏览器同时每 3 秒向 `api.php?act=order` 查询，两条路径谁先确认谁解锁，另一条自动忽略。支付平台暂时无法连接时订单保持待付款，不会报错。浏览器回跳参数本身不能授予访问权限。重复通知不能重复发放购买权限。

提供两个分阶段的宿主机 Nginx 模板：`deploy/nginx.http.conf.example` 只服务 ACME 验证和准备中页面；`deploy/nginx.conf.example` 在证书已存在后提供正式 HTTPS 反向代理。使用 `scripts/render_deploy_config.py` 替换实际子域名和端口；脚本仅生成新文件，不修改 DNS、不申请证书、不覆盖现有配置。先申请证书、配置正式模式和真实客服二维码，再开放正式代理，具体顺序见详细手册。

重新加载现有代理前先检查配置；修改 `.env` 后重新创建 PaidDrive 容器：

```bash
sudo nginx -t
sudo systemctl reload nginx
docker compose up -d --build --force-recreate
```

由于尚未提供商户和邮件服务配置，真实 ZPay 支付、SMTP 投递以及微信内支付回跳尚未验证。接待真实买家前，应替换图片和二维码占位内容，并在实际域名和支付通道上完成支付、再次访问、下载和邮箱恢复的完整检查。退款后还应撤销相应访问权限；退款操作本身仍由人工处理。

## 页面编辑后台

公开页面为个人主页样式：封面、头像与简介、价格卡、动态时间线（公开动态与上锁动态）。首屏右下角有一个半透明的「下滑」悬浮图标，往下滑就自动淡出，点一下直接滚到动态区；会挡住付款按钮时自动不显示。原底部固定价格条已去掉，买家的订单号和整套 ZIP 下载改在页面内的卡片里。价格卡上的解锁人数来自真实的已付款买家（同一人先买内容再买微信只算一次），可在后台关闭。

**两档价格。**「解锁微信」（价格卡上的价格）解锁所有上锁动态并显示“联系方式”卡片（微信号、二维码、备注）；「解锁内容」只解锁上锁动态，不含联系方式，价格在后台「解锁内容弹窗」里填写，需低于解锁微信的价格，留空则只有一个价格、与以前相同。上锁动态的按钮打开解锁内容弹窗；头像旁绿色按钮和价格卡打开解锁微信弹窗。只买了内容的人之后想要微信，需按解锁微信的全价再付一次。联系方式二维码只有解锁微信的买家能打开。

**每条动态的图片数量不限。**往上锁动态里加的图片默认全部上锁，可在后台逐张「设为预览」或「取消预览」：没付款的人也能看到这些预览图，其余图片显示为锁定方块（最多 9 格，超出部分显示 +N），付款后才能看到。取消预览后立即恢复为付费图片。

后台地址由 `.env` 中的 `ADMIN_PATH` 决定（8–64 位字母、数字、`-`、`_`，可用 `/` 分段，如 `abcdef/123`），不设置则后台完全不存在。登录 Cookie 只在该路径下发送。

最简单的方式是在 `.env` 中同时设置 `ADMIN_USERNAME` 和 `ADMIN_PASSWORD`：应用启动时自动创建该账号；之后修改 `.env` 中的密码并重建容器，即会更新密码并登出旧会话。仓库是公开的，这三个值只写在服务器的 `.env` 里，不要提交。也可以用命令行创建：

```bash
python -m app.admin create-admin --username owner      # 交互输入密码（至少 12 位）
python -m app.admin set-password --username owner      # 改密码，同时登出所有后台会话
```

**置顶。** 每个主页可置顶一条动态：点动态上方的「置顶」，它会移到「最新动态」上面单独的「置顶」栏；取消置顶后回到原来的位置。

**视频。** 编辑器里每条动态都可以「+ 视频」：支持 MP4/MOV，最长 60 秒，最大 200 MB。服务器用 ffmpeg 在后台逐个转成 720p MP4（约 1.1 Mbps），转换完成后删除原文件，视频和封面存放在数据库旁的 `videos/` 目录。页面只加载封面，点击后才加载视频。上锁动态里的视频只有买家能看和下载；标为预览时只公开封面。封面默认不显示，访客只看到模糊背景；点视频上的「显示封面」会显示视频第 1 秒的画面，「换封面」可以换成自己的图片（最大 5 MB），随时可以再隐藏。这些操作立即生效，无需保存。微信里不能保存文件，下载按钮会给出一个 30 分钟内有效的链接，供复制到浏览器打开。整套 ZIP 和 `export-page` 不包含视频。本机预览需要先安装 ffmpeg（`brew install ffmpeg`），否则上传会提示缺少 ffmpeg。

**初始页面随代码一起发布。**`content/pages/<合集 id>.json` 及同名文件夹中的图片是每个合集的初始页面：全新的服务器第一次启动时自动导入；之后管理员在后台的修改保存在数据库中，重新部署不会覆盖。想把后台改好的页面固定为新的初始版本，在 Mac 上运行 `python -m app.admin export-page --slug <slug>`，再提交生成的文件。仓库是公开的：付费内容（联系方式卡片、付费正文、私密二维码）若写进初始页面，任何人都能在仓库中看到，真实的微信号和二维码请只在后台填写。

登录后直接在页面上点击文字修改，点击图片更换，动态可增删、排序、上锁和选图；点“保存”后公开页立即更新。公开动态只能放预览图片；联系方式二维码为私密图片，只有付款后才能访问。编辑内容和上传的图片保存在 SQLite（`pages`、`page_media` 表），随数据库一起备份。

**管理UP主。** 后台「UP主」标签是全站唯一的一份名单，每个主页的“其他UP主”一排都由它生成：头像和名字取自各自的主页，自动去掉本人，点击打开 `/c/<slug>`。在这里可以：

- **添加**：填名字和主页链接，立即得到一个空白主页，不用改 `collections.json`，也不用重新部署。新主页为“未启用”。
- **编辑主页**：填写头像、动态、价格和联系方式，图片直接上传。
- **启用 / 停用**：填好名字、价格、联系方式，并改掉所有标着「占位符」的文字后才能启用。只有已启用的主页可以购买；真实支付模式下，未启用的主页访客打不开，也不出现在名单里（演示模式可以预览）。
- **改链接、调顺序**：改链接后旧链接仍然有效，也不会再分给别人。排在最前的已启用主页同时是网站首页。
- **移除 / 恢复**：移除后主页关闭、停止出售，已付款的买家仍可查看。

`content/collections.json` 只用来导入合集：第一次出现时加入名单（有 `price_cents` 为已启用，没有则为未启用），之后链接、状态和顺序以后台为准。从文件中删掉的合集会自动变为“已移除”。后台添加的主页没有合集原图文件，因此不提供整套 ZIP，买家可逐张下载。自带的桃桃汽水、晚风小鹿、软糖日记是未定价、未启用的示例。

## UP主结算

所有付款都进入平台唯一的 ZPay 账户。后台「结算」标签按UP主列出累计销售、已结算和待结算金额，由站点管理员在站外打款后回来记录：

- **记录打款**：点「结算 / 明细」，填写金额和备注（例如转账单号），再点一次确认。网站只做记录，不会转账；金额不能超过待结算。
- **撤销**：记错时撤销该笔，金额回到待结算，记录仍保留。
- 销售按已付款订单实时汇总，包含此功能上线前的订单。B 页面按钮的销售归所解锁内容的UP主。已移除的UP主仍在列表中，可继续结算。
- 平台不抽成。退款由客服人工处理，不会从待结算中扣除，打款前请自行核对。

## 访客数据与来源

后台「数据」标签按单个主页或全站显示访客、新访客、访问次数、停留时长、很快离开、点了付款、下单、付款人数、转化率和收入，以及每日明细。

- **访客**按浏览器计算，整段时间内每个浏览器只算一次；**转化率** = 访客中付了款的比例。每日数字各自计算，所以相加会大于总数。
- **停留时长**是一位访客一天内实际使用页面的时间，取中位数，避免个别一直开着的页面拉高结果；**很快离开**是不到 10 秒的访问占比。切到后台、或两分钟没有操作就停止计时。此功能上线前的访问没有记录。
- **来源**以访客第一次来时为准，之后不再改变，依次判断：链接上的 `?src=渠道名`、从哪个网站点进来（只记录域名）、在哪个 App 里打开（微信、抖音等）。都没有则为「直接访问 / 未知」；此功能上线前来过的访客为「无来源记录」。
- **推广链接**：在「数据」里选主页、填渠道名，复制专用链接，例如 `/c/xiaoxia?src=douyin`。参数用 `src` 而不是 `from`，因为微信会给分享的链接自动加上 `from=…`。

## A/B 测试

后台「A/B 测试」标签：每个合集页面可单独开启。访客仍打开原来的 `/c/<slug>`，服务器按设定比例把新访客分到 A（现在的页面）或 B（简单的价格按钮页），之后这个浏览器一直看到同一个页面，不跳转、不改网址；改比例不影响已分好的访客，暂停或关闭时所有人看到 A，已付款的人总是看到已解锁的内容。

B 页面在后台编辑：背景图、可拖动的文字框、一组价格按钮（数量不限，每个按钮设置金额和付款后解锁的合集），底部固定一个联系客服链接（内容与 A 页面的客服相同）。金额和解锁内容由服务器从保存的按钮读取，浏览器无法改价。付款仍走 ZPay，完成后显示所解锁合集的内容。

同一标签下方的数据：两边的访客、点付款、下单、付款访客、转化率、收入、每位访客收入，B 页面每个按钮的成交，以及按天的明细。每边不足 100 位访客时显示「数据还不够」；之后用双比例检验判断差别是否只是偶然。只统计测试开始后、在测试中的访客下的订单；演示和正式数据分开。

## 人工客服恢复

恢复访问前，先对照商户交易记录核实付款归属。仅知道订单编号，或仅提供未经核实的截图，都不足以自动解锁。

```bash
python -m app.admin list-orders
python -m app.admin restore --reference ORDER_REFERENCE
python -m app.admin revoke --reference ORDER_REFERENCE
```

在 Docker 中执行时，在命令前加 `docker compose exec paid-drive`：

```bash
docker compose exec paid-drive python -m app.admin list-orders
```

`restore` 仅能为本地状态已确认为 `paid` 的订单生成临时访问链接，应作为私有凭证，通过客服对话人工发给本人。若商户平台显示已付、但应用仍待确认，应先由原购买浏览器查询订单，完成服务端查单；不要手工把待付订单改成已付。`revoke` 撤销访问权限，不会通过 ZPay 发起退款。管理操作仅提供本地命令行入口，没有公开的管理接口。

## 备份

订单数据库和合集原图需要一起备份。SQLite 使用 WAL 时，直接复制数据库主文件可能漏掉已经提交的数据；附带脚本使用 Python 的 SQLite 备份接口生成一致的数据库快照，再与 `content/` 一起打包。

```bash
python scripts/backup.py --output backups/paiddrive-before-update.tar.gz
```

也可以在运行中的容器内执行：

```bash
docker compose exec -T paid-drive python scripts/backup.py --output /data/backups/paiddrive-before-update.tar.gz
```

每次备份使用新的文件名。如果真实二维码位于 `content/` 外，可增加 `--support-qr /absolute/path/to/qr.png`。备份包含客户、订单和会话数据，应私密保管，并另外保存一份到 CVM 之外。脚本不会单独打包 `.env`、日志或邮件目录；商户和 SMTP 配置请通过自己的安全方式另外备份。

容器生成的备份归 UID `10001` 所有且使用私有权限，普通 SSH 账号可能无法直接下载；详细手册提供导出到运营账号专属目录再传出的命令。不要为了下载备份而将数据目录或归档改成公开可读。

备份期间暂停修改合集配置，让图片、配置和数据库保持对应。恢复时，先停止 PaidDrive，将备份解压到空的临时目录，再将数据库及对应的合集文件恢复到空的数据和内容目录，补齐私有配置并修正文件所有权。不要让恢复后的数据库与旧的 `-wal` 或 `-shm` 文件混用。启动后先检查一笔已有购买，再恢复对外服务。

## 检查与项目结构

```bash
python -m unittest discover -s tests -v
```

应用测试主要覆盖支付、访问控制和恢复流程，不依赖真实商户账号。自动化测试不能代替真实支付或 SMTP 投递检查。已完成的检查和剩余限制见 `VALIDATION.md`。

| 路径 | 用途 |
| --- | --- |
| `app/` | FastAPI 接口、SQLite 记录、支付、会话、恢复和客服命令行工具。 |
| `app/static/` | HTML/CSS/JS 和默认客服占位图。 |
| `content/collections.json` | 由运营方维护的合集导入配置；上线后的名单在后台「UP主」管理。 |
| `content/images/` | 私有合集原图和随包提供的占位插画。 |
| `scripts/import_collection.py` | 将本地图片导入到带版本号的合集。 |
| `scripts/backup.py` | 一致的 SQLite 和合集文件备份。 |
| `scripts/install_macos_workspace.py` | 在 Mac 上创建全新的 `/Users/mewtwo/Workspace/PaidDrive`。 |
| `scripts/render_deploy_config.py` | 校验子域名并生成新 Nginx 配置，不直接改动服务器。 |
| `data/` | 运行时数据库及演示邮件，不提交到代码仓库，也不打入镜像。 |
| `deploy/nginx.http.conf.example` | 证书申请阶段，仅开放 ACME 文件。 |
| `deploy/nginx.conf.example` | 证书就绪后的独立子域名 HTTPS 反向代理模板。 |
| `docs/TENCENT_CVM_DEPLOYMENT.md` | 腾讯云 CVM 与子域名详细部署步骤。 |

主要路径包括 `/c/{slug}`、`/api/bootstrap`、`/api/orders`、`/api/email/attach`、`/api/access/request`、`/api/access/redeem` 和 `/health`。付费图片及 ZIP 下载均经过后端权限检查。

### 部署参考资料

- [FastAPI：容器与 Docker](https://fastapi.tiangolo.com/deployment/docker/)
- [Python 3.12：SQLite 数据库备份接口](https://docs.python.org/3.12/library/sqlite3.html#sqlite3.Connection.backup)
- [Docker Compose：环境变量优先级](https://docs.docker.com/compose/how-tos/environment-variables/envvars-precedence/)
