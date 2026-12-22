# 稳定版公共房间服务

桌面端沿用「异地联机 · 公共通道（试用）」。房主和成员都通过 WSS 连接 Nginx，Nginx 仅向本机的 `127.0.0.1:9877` 转发 WebSocket。局域网仍由房主客户端承载。原服务器模式仍可独立运行 `server.py`。

## 房间和邀请

- 客户端从 `app/cloud.py` 读取公共服务地址。创建房间使用 `/host`，服务端为每个房间生成独立的 `/room/<随机值>`。复制邀请时附带四位房间号。
- 成员加入时同时校验邀请路径和房间号。重连还需要本人的会话令牌。成员邀请中不包含房主会话令牌。
- 房主主动退出会解散房间，网络中断时保留会话 60 秒。服务进程重启会清空内存中的房间、会话和近期聊天。
- 公共通道允许客户端直接建房。Nginx 限制握手频率和并发连接，服务端最多同时承载 32 个房间，每间最多 24 个会话，含暂时离线的成员。
- 客户端各自打开视频。服务器传递播放控制、聊天与图片消息。不要把邀请链接、会话令牌或 SSH 密钥写入日志、截图或仓库。

## 构建与文件

在稳定版仓库根目录运行以下命令。`--output` 指定服务包的输出根目录。

```powershell
python -B deploy/linux/build_server.py --output ..\server-artifacts
```

构建器从 `app/version.py` 读取版本，按 `packaging/requirements-lock.txt` 核对 WebSocket 依赖，校验 wheel 摘要后生成 `<版本>/server.pyz` 和 `server.pyz.sha256`。离线构建可把同版本的纯 Python wheel 放在 `build/cloud-stable/`。服务端只需要系统 Python 3.12 和该文件，无需安装客户端图形依赖。

| 文件 | 服务器位置 |
| --- | --- |
| `server.pyz`、`server.pyz.sha256` | `/opt/watching-together/releases/<版本>-<摘要前12位>/` |
| 当前版本软链接 | `/opt/watching-together/current` |
| `watching-together.service` | `/etc/systemd/system/` |
| `watching-together.conf` | `/etc/nginx/sites-available/watching-together` |
| `watching-together-acme.conf` | `/etc/nginx/sites-available/watching-together-acme` |
| `watching-together-renew.service`、`watching-together-renew.timer` | `/etc/systemd/system/` |
| Certbot 独立环境 | `/opt/watching-together/certbot/` |

## 证书和入口

现有实例使用 Ubuntu 24.04、Nginx 与 Certbot 5.12.1。公网允许 TCP 443，保留 TCP 80 用于 HTTP-01 验证。管理端通过 SSH 登录，9877 仅监听回环地址。两份 Nginx 配置按专用服务器编写，启用前检查是否已有默认站点。

新实例先安装 Nginx 和 `python3-venv`，创建 `/var/www/watchingtogether-acme/.well-known/acme-challenge`，启用 `watching-together-acme.conf` 并检查 80 端口。确认订户协议和公网 IP 后，使用支持 IP 地址及短期证书的 Certbot 签发。证书名称须与站点和续期单元一致。

```bash
sudo /opt/watching-together/certbot/bin/certbot certonly \
  --webroot -w /var/www/watchingtogether-acme \
  --preferred-profile shortlived --ip-address "$PUBLIC_IP" \
  --cert-name watching-together-ip
```

将两个站点从 `sites-available` 链接到 `sites-enabled`，完成服务包与三个 systemd 单元安装后执行以下命令。

```bash
sudo nginx -t && sudo systemctl reload nginx
sudo systemctl daemon-reload
sudo systemctl enable --now nginx watching-together.service watching-together-renew.timer
sudo systemctl list-timers --all watching-together-renew.timer
```

定时器每六小时检查一次，随机延迟最多 15 分钟。续签成功后先验证 Nginx 配置，再平滑重载。参见 [Let’s Encrypt 的 IP 证书说明](https://letsencrypt.org/2026/03/11/shorter-certs-certbot) 和 [Nginx WebSocket 转发说明](https://nginx.org/en/docs/http/websocket.html)。

```bash
sudo /opt/watching-together/certbot/bin/certbot renew \
  --cert-name watching-together-ip --dry-run --run-deploy-hooks \
  --non-interactive --no-random-sleep-on-renew \
  --deploy-hook '/usr/sbin/nginx -t -q && /usr/bin/systemctl reload nginx'
```

## 更新与回退

1. 经 SSH 将两个服务包文件复制到新的暂存目录。比对本机 SHA-256，在 Linux 目录中运行 `sha256sum -c server.pyz.sha256`。部署前可在空闲回环端口启动候选版本。

```bash
python3 -I -B server.pyz --cloud --host 127.0.0.1 --port 19877
# 在同一目录的另一个会话中运行，检查结束后停止候选进程。
printf '%s\n' 'ws://127.0.0.1:19877' | python3 -I -B server.pyz --check-stdin
```

2. 将包安装到新版本目录，文件归 root 所有，目录权限 755，文件权限 644。记录旧链接目标。在房间空闲时切换，`RELEASE_DIR` 填写已核验的新版本绝对路径。

```bash
cd /opt/watching-together
readlink -f current
sudo ln -s "$RELEASE_DIR" current.next && sudo mv -Tf current.next current
sudo systemctl restart watching-together
python3 -I -B current/server.pyz --check
```

3. 若检查失败，将 `RELEASE_DIR` 设为上一步记录的旧目录，恢复配套单元和站点配置，再切回链接。单元变动后执行 `systemctl daemon-reload`，Nginx 变动后执行 `nginx -t` 并重载。重启服务后客户端须重新建房。
4. 只换证书无需重启房间进程。若公网 IP 改变，还需更新证书、`app/cloud.py` 和维护环境里的主机信息，再构建客户端。

## 本机维护

`status.py` 依赖维护机的 Paramiko。`--env-file` 指向本机受限的环境变量文件。脚本只读取 `WT_` 字段，核对 SSH 密钥对、已登记的服务器主机公钥和实例内网 IP，查询服务、续期及文件摘要。不要将环境文件传到云服务器或打入便携包。

```powershell
python -B deploy/linux/status.py --env-file $envFile
python -B tests/cloud_room_smoke.py
```

维护字段为 `WT_SSH_HOST`、`WT_SSH_PORT`、`WT_SSH_USER`、`WT_SSH_HOST_KEY`、`WT_SSH_PUBLIC_KEY`、`WT_SSH_PRIVATE_KEY`、`WT_SERVER_PRIVATE_IP` 与 `WT_ROOM_URL`。私钥在文件中使用单行 JSON 字符串，换行保存为 `\n`。`WT_ROOM_URL` 只存 WSS 服务根地址。客户端从公共通道直接建房，无需读取维护环境。
