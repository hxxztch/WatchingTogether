# 超时空会夜机

> 基于 WebSocket 的异地同步观影桌面应用

当前稳定版为 **beta0.1.10**，配套服务端版本为 **1.2.0**。客户端提供首页、播放影厅、房间、个人中心和设置，支持同步观影、文字与图片聊天、GIF 动态表情、外挂字幕和版本更新。

**当前源码已加入独立影视库，尚未随上述版本发布。** 从左侧「影视库 → 片源管理」导入已获授权的片源，可浏览每日推荐、豆瓣评分和影片详情，检测站点速度与流量，并用待播放列表连播。房主可维护共享列表，成员同意跟随后用各自的片源观看。[片源配置、房间连播与缓冲排查](docs/影视库使用说明.md)

在「房间」中选择异地公共通道、同一局域网或原服务器连接方式。内置房间通过完整邀请链接加入，房主退出时房间解散。每位成员自行打开影片，房间同步播放状态和进度，不传输视频文件。

![Python](https://img.shields.io/badge/Python-3.8%2B-blue)
![PySide6](https://img.shields.io/badge/PySide6-Qt6-green)
![WebSocket](https://img.shields.io/badge/WebSocket-Async-orange)
![mpv](https://img.shields.io/badge/mpv-libmpv-red)

---

## 简介

超时空会夜机是一款支持**异地同步观影**的桌面应用。支持打开本地视频、视频直链和 bilibili 视频链接，在房间中同步播放、暂停与进度跳转，并通过聊天室和弹幕交流。也可以不加入房间，独自播放视频。

---

## 功能特性

| 功能 | 说明 |
|------|------|
| 房间同步 | 创建或加入房间，同步播放、暂停和进度跳转 |
| 三种连接方式 | 异地公共通道、局域网直接连接、原服务器 / 外部内网穿透 |
| 邀请与成员 | 复制完整邀请链接，查看房间成员和连接延迟 |
| 断线恢复 | 短暂断线后自动重连，恢复有效会话及服务端播放状态 |
| 播放控制 | 进度条、时间输入、音量、静音、音轨切换和全屏 |
| B站视频 | 支持视频链接、分P和画质切换；可用画质取决于视频及账号权限 |
| B站登录 | 使用 bilibili APP 扫码登录，在个人中心查看登录状态或退出登录 |
| 外挂字幕 | 导入或拖入字幕文件，撤销手动添加的字幕 |
| 小窗播放 | 播放时切回首页或最小化主窗口，以小窗继续观看 |
| 聊天与弹幕 | 文字、系统 emoji、图片及 GIF 动态表情；可单独开关本机弹幕显示 |
| 表情包管理 | 添加图片、导入文件夹或 ZIP、重命名与删除，收藏聊天图片 |
| 图片与 GIF | 原文件最大 10 MB；发送静态图片最高 512 KB，GIF 最高 1 MB |
| 快捷键 | 空格播放 / 暂停，左右方向键每次跳转 5 秒 |
| 配置保存 | 保存昵称、服务器地址、bilibili 登录状态及更新通道选择 |
| 客户端更新 | 从 GitHub 下载差异包或完整包，支持断点续传与独立更新修复助手 |

---

## 快速开始

从 [GitHub 发布页](https://github.com/hxxztch/WatchingTogether/releases)获取 Windows x64 客户端便携包。完整解压后运行其中的客户端 EXE，保留同目录的 `_internal` 文件夹。完整包的顶层文件夹为「超时空会夜机」。

使用内置房间时，只需客户端。使用独立服务端方式时，由一人运行服务端，其他成员连接该服务端。

### 环境要求

- 便携版：Windows x64，解压完整客户端包后运行。
- 源码运行：Python 3.8+，安装下列依赖，并准备与 Python 架构匹配的 `libmpv/libmpv-2.dll`。依赖版本需支持所用 Python 版本。
- 异地公共通道使用 WSS 连接项目自建的房间服务器，无需在本机安装穿透工具。
- 局域网或外部服务器：成员之间需能访问房主或服务端的网络地址。

### 安装依赖

在项目目录创建独立 Python 环境并安装依赖：

```bat
py -3 -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
```

从 Gitee 克隆源码时，可设置 `GIT_LFS_SKIP_SMUDGE=1` 跳过 LFS 下载，再从完整便携包的 `_internal/libmpv/libmpv-2.dll` 复制实际 DLL 到源码的 `libmpv/libmpv-2.dll`。LFS 指针文件不能作为运行库使用。

### 客户端更新与自动发布

客户端从 **GitHub** 获取更新清单和安装包。可在「设置 → 更新通道」选择稳定版或测试版，检查更新、下载对应版本或查看发布页。Gitee 仅同步源码。

便携版优先下载差异包，本机文件不匹配时改用完整包。点击「安装更新并重启」后，客户端退出房间并安装更新，保留 `config.json` 和 `stickers` 表情库。源码运行时只下载完整包。

内置更新无法使用时，关闭客户端并运行软件根目录的 `更新修复助手.exe`。需要手动迁移时，将完整便携包解压到新目录，再复制原目录中的 `config.json` 和 `stickers`。

项目在统一的 `beta` 分支开发。发布时修改 `app/version.py` 中的版本，并更新 `更新日志.txt` 首节，推送 `beta` 后由 [GitHub Actions](.github/workflows/release-beta.yml)构建完整包和差异包、创建对应版本标签，以正式 Release（Latest）发布，并刷新 GitHub 更新清单。Gitee 仅通过 `GITEE_TOKEN` Actions Secret 同步源码分支。已发布的版本不会因普通提交而重复打包。

### 启动服务端

异地公共通道由云端服务器承载，局域网房间由房主客户端承载。[Linux 部署说明](deploy/linux/README.md)介绍公共通道的配置与维护。原服务器模式可在已安装依赖的环境运行以下命令。

```bat
.venv\Scripts\python.exe server.py
```

默认端口为 `9877`。同机连接 `ws://127.0.0.1:9877`，局域网成员填写 `ws://服务端IP:9877`。服务端防火墙需允许相应端口入站。

通过外部内网穿透服务访问时，将其提供的 WebSocket 地址填入客户端。例如使用 ngrok：

```bash
ngrok http 9877
```

将得到的 HTTPS 地址以 `wss://` 协议填写到客户端的服务器地址中。

### 配置客户端

先在「个人中心」填写房间昵称，再进入「房间」选择连接方式：

- **异地联机 · 公共通道（试用）** 由客户端直接连接云端房间服务器。创建房间后复制完整邀请链接，朋友粘贴链接加入。
- **同一局域网 · 直接连接**：由房主创建房间，选择可供成员访问的局域网地址，再分享完整邀请链接。
- **原服务器 / 外部内网穿透**：填写服务器地址，连接后创建房间或通过房间号加入。

进入「播放影厅」打开本地视频或粘贴视频链接，各成员分别准备同一影片。在个人中心或影厅点击 bilibili 登录按钮，使用 bilibili APP 扫码确认。

个人设置保存在程序目录的 `config.json`，自定义表情保存在 `stickers` 文件夹。

### 启动客户端

Windows 下可双击「启动界面预览.cmd」，使用 PATH 中的系统 `python` 启动。请先安装 Python 3.8 或更高版本并执行 `python -m pip install -r requirements.txt`；未找到 Python、缺少依赖或运行库加载失败时，脚本会提示手动配置。也可在前文创建的虚拟环境中直接运行：

```bat
.venv\Scripts\python.exe client.py
```

### 稳定版客户端1.3.2 / 服务端1.2.0（原连接模式参考）

历史稳定版位于 [master](https://github.com/hxxztch/WatchingTogether/tree/master)。稳定版使用独立服务端连接方式；当前 beta 客户端同时提供内置房间和原服务器入口。

独立服务端模式下，由一人运行服务端，其余成员填写服务端地址，再创建或加入房间。便携程序需保留 EXE 旁的 `_internal` 目录；源码压缩包需安装 Python 依赖和运行库后运行。

版本变更见[更新日志.txt](更新日志.txt)。

### 联机稳定性与播放更新

- 短暂断线后自动重连，服务端保留离线会话 60 秒；主动离房不自动返回。恢复时以服务端最新播放状态为准。
- 播放进度定期校准；聊天消息包含发送确认、补发和去重，回房时恢复服务端保留的近期消息。
- 公共通道和局域网都使用独立的房间邀请。房主主动退出后房间解散。每位成员自行打开同一影片，房间不分发视频文件。
- 点击「当前时间 / 视频时长」可输入秒数、`分:秒` 或 `时:分:秒`，回车跳转；房间内同步进度操作。
- 音量、静音、音轨、画质及外挂字幕由各客户端本地设置。B站画质选项以当前账号可获得的视频流为准。
- 表情包支持 PNG、JPG、WebP、BMP 和 GIF。静态图发送最长边为 1024 像素，GIF 最长边为 320 像素、最多 240 帧和 30 秒；导入与发送还受解码量限制。
- 聊天图片可通过右键「添加到表情」收藏。较大图片和 GIF 需要新版房主 / 服务端及接收客户端，旧版接收静态预览。
- 网页视频若出现画面卡住而音频正常，可切换一次清晰度。

## 项目结构

```text
watching-together/
├── server.py               # WebSocket 服务端
├── client.py               # 客户端入口
├── requirements.txt        # 源码运行依赖
├── 启动界面预览.cmd         # Windows 源码启动器
├── 更新日志.txt             # 版本记录
├── .github/workflows/      # 自动构建与发布工作流
├── app/                    # 客户端核心模块
│   ├── version.py          # 客户端与服务端版本
│   ├── player.py           # mpv 播放器封装
│   ├── sources/            # 片源配置、推荐、版本匹配、测速与媒体预读
│   ├── catalog_protocol.py # 房间选片和待播放列表消息校验
│   ├── bilibili.py         # B站视频解析与画质选择
│   ├── bili_login.py       # 扫码登录
│   ├── network.py          # WebSocket 通信与重连
│   ├── sync.py             # 播放进度校准
│   ├── hosting.py          # 内置房主服务与邀请链接
│   ├── room_controller.py  # 房间生命周期管理
│   ├── cloud.py            # 公共通道地址与房间邀请路径
│   ├── chat_media.py       # 图片与 GIF 消息处理
│   ├── updates.py          # 更新源与版本清单
│   ├── runtime.py          # Qt 插件与 DLL 路径
│   ├── config.py           # 个人配置保存
│   └── ui/                 # PySide6 界面组件
│       ├── main_window.py  # 主窗口与功能调度
│       ├── catalog.py      # 独立影视库与检索交互
│       ├── catalog_home.py # 继续观看、每日推荐与豆瓣高分
│       ├── catalog_queue.py # 单机和房间待播放列表
│       ├── catalog_room.py # 房间选片、成员确认与进度跟随
│       ├── catalog_playback.py # 播放准备、缓冲状态和线路恢复
│       ├── shell.py        # 首页、导航与小窗
│       ├── controls.py     # 播放控制
│       ├── room_panel.py   # 房间、成员与聊天
│       ├── profile.py      # 昵称与登录状态
│       ├── sticker_library.py # 表情包管理
│       ├── settings.py     # 更新设置
│       └── danmaku.py      # 弹幕浮层
├── packaging/              # 构建、发布与更新脚本
├── tests/                  # 开发检查脚本
├── libmpv/                 # libmpv-2.dll 运行库
├── mpv_config/             # mpv 配置
├── assets/                 # 图标与资源
├── preview/                # 界面预览资源
└── screenshots/            # README 界面截图
```

---

## 界面预览

以下为 beta0.1.6 客户端界面。

### 首页

版本信息、使用引导、房间与播放状态，以及公告说明。

![首页](screenshots/film_homepage.png)

### 加入房间

异地公共通道、局域网和原服务器三种连接入口。

![异地联机房间](screenshots/room2.png)

![局域网房间](screenshots/room-lan.png)

![原服务器连接](screenshots/room-server.png)

### 播放影厅

视频播放区域、影片信息、音轨与分P、外挂字幕，以及聊天室。

![播放影厅](screenshots/theatre.png)

### 个人中心

房间昵称、bilibili 登录状态与表情包管理。

![个人中心](screenshots/profile.png)

### 设置

查看当前版本、选择更新源和检查更新。

![设置](screenshots/settings.png)

---

## 技术栈

| 技术 | 用途 |
|------|------|
| Python + asyncio | 异步服务端与客户端通信 |
| websockets | WebSocket 双向通信 |
| mpv + python-mpv | 视频播放、音轨与字幕控制 |
| PySide6 (Qt6) | 桌面界面 |
| yt-dlp | 视频链接解析与媒体提取 |
| segno | B站登录二维码 |
| Pillow | 图片与 GIF 处理 |
| Nginx / WSS | 云端公共通道的加密连接与 WebSocket 转发 |
| B站 API (WBI) | B站视频信息、画质与播放地址 |

---

## 第三方依赖

| 包 | 版本 | 说明 |
|------|------|------|
| PySide6 | >=6.0 | Qt6 界面框架 |
| python-mpv | >=1.0 | mpv Python 绑定 |
| websockets | >=13.1 | 异步 WebSocket |
| yt-dlp | 未固定 | 视频链接解析 |
| segno | 未固定 | 登录二维码生成 |
| Pillow | >=10.4,<11 | 图片与 GIF 处理 |

源码依赖见 [requirements.txt](requirements.txt)，构建依赖见 [packaging/requirements-lock.txt](packaging/requirements-lock.txt)。mpv 运行库另行准备，公共通道部署文件见 [deploy/linux](deploy/linux/)。

---

## 版本通道

GitHub 更新源提供稳定版和测试版通道。稳定版沿用 `betaX.Y.Z` 标签与 `beta` 主线，测试版使用 `testX.Y.Z` 标签。

两个通道均提供切换入口，允许从较高编号的测试版返回稳定版。存在对应差异包时优先使用差异包，否则校验完整包后安装；安装时退出当前房间并重启，保留个人配置、B站登录与收藏表情。源码运行只下载便携包，不覆盖源码目录。

## 作者

[@hxxztch](https://github.com/hxxztch)
