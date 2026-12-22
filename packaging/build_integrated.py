"""Portable client with public room service and local LAN hosting."""
import argparse
import shutil
from pathlib import Path
import build_release as release
from app.version import CLIENT_FOLDER_NAME

release.DIST = release.ROOT / 'dist' / release.CLIENT_VERSION
release.WORK = release.ROOT / 'build' / release.CLIENT_VERSION
release.CLIENT_HELP = f'''超时空会夜机 {release.CLIENT_VERSION}
Windows 10 / 11 64 位；无需安装 Python、Qt、mpv 或独立服务端。

1. 完整解压后进入「超时空会夜机」文件夹运行 EXE，保留 _internal 文件夹。
2. 先在「个人中心」填写昵称，离开输入框即自动保存。再到「房间」选「公共通道」，创建后复制邀请链接给朋友。
   朋友粘贴完整邀请链接即可加入，无需自行部署服务器或配置内网穿透。
   公共通道直接连接项目的房间服务器。连接期间可随时取消。
3. 同一 Wi-Fi / 有线局域网可选择「直接连接」。多网卡时选择朋友可访问的网卡。
   Windows 防火墙若询问，请允许所用的专用网络；本软件不会修改防火墙规则。
4. 原服务器和外部穿透仍在「原服务器 / 外部内网穿透」模式，使用原地址及四位房间号。
5. 公共通道和局域网中，房主主动离开或关闭软件会解散房间。短暂掉线会自动重连。
   公共通道中房主断线超过 60 秒，房间自动解散，需重新创建并分享邀请。
6. 普通同步观影时，每位成员在「播放影厅」自行打开相同视频，房间只传播放控制与聊天，不共享视频文件。
   底部单行控制栏悬停显示、离开延迟隐藏，支持输入弹幕并回车发送。右侧可选画质、音轨、分 P。
   点击时间块输入时间回车跳转，左右键每次 5 秒并同步；点击喇叭静音 / 恢复。
7. 邀请含房间密钥，只分享给想邀请的人；会话与邀请不写入配置。
   个人登录保存到 EXE 旁 config.json，重新分发时请移除 config.json 和 crash.log。
8. 「个人中心」管理昵称和 Bilibili 登录；空昵称不能入房，新昵称从下一次加入生效。
   小窗标题显示影片名，底部显示播放进度；长标题按完整行省略，悬停查看全名。
9. 影厅右侧「导入字幕」支持 SRT / ASS / SSA / SUB / VTT / TXT，亦可拖入。
   「撤销字幕」移除最近手动导入的外挂字幕，不删除原文件、不影响内嵌字幕。
10. 创建公共通道时显示转圈提示并锁定其他操作，可用提示框内「取消」中止。
11. 视频底部控制栏的「弹」图标开关只影响本机显示；蓝色对勾为开启、灰色叉号为关闭。关闭立即清空，再开启只显示新收到的弹幕，聊天室仍保留消息。
12. 聊天室输入框旁的「表情」可点系统emoji插入文字；点自定义或导入的图片直接单独发送，分类栏「+」可上传图片发送。底部控制栏仅发送文字弹幕。
    个人中心的「表情包管理」可添加自定义图片、导入文件夹/ZIP外部表情包集，统一通过「重命名表情包」修改选中表情的名称、删除图片；系统emoji不可改动。
    影厅「收起视频功能」可收起登录、音轨、分P和字幕，增加聊天空间；右上角「详情」查看成员，离开房间请前往侧栏「房间」。
    PNG/JPG/WebP/BMP/GIF均可导入；原文件最多10MB，静态图自动压缩至1024像素/512KB以内。GIF保留动画，最多240帧/30秒，自动压缩至320像素/1MB以内；保留解码量保护。
    右键聊天室中的图片选「添加到表情」收藏到❤️分类；支持GIF动画、自动去重。旧版已导入的GIF需重新导入原文件才能恢复动画。
    较大图片/GIF需要新版房主/服务器及接收客户端，旧版接收24KB以内的静态预览。聊天室缩略图最长边112像素，支持像素滚动；查看历史时新消息不会强制拉回底部。
    表情保存在EXE旁stickers文件夹，升级时保留；重新分发前请移除个人表情库。图片消息需要新版房主/服务器支持。
13. 播放中最小化主窗口会弹出小窗，已有小窗不会随主窗口最小化；点小窗「返回影厅」恢复主窗口。
14. 在「设置」中检查并下载 GitHub 更新，确认后退出客户端并安装。更新时保留个人配置、登录和表情库。
    更新通道可选“稳定版”和“测试版”。没有适用的差异包时，使用完整便携包安装。
    内置更新无法使用时，请先关闭客户端，再运行软件根目录的“更新修复助手.exe”。
    也可将完整包解压到新目录，再复制旧目录的 config.json 和 stickers。

公共通道使用 WSS 连接项目的房间服务器。服务器同步播放状态，转发文字、图片和 GIF。
每个房间有独立邀请。请只分享给希望加入该房间的朋友。
'''
if release.CLIENT_VERSION.startswith('test'):
    release.CLIENT_HELP += '''\n测试版 P2P：房间选择「同一局域网 · 直接连接」和「房主推流 · P2P」，分享完整邀请链接。
房主打开本地视频即可向成员发送音视频，成员不必打开片源；暂停和跳转由房主控制。
目前不支持网页片源推流或异地 STUN 穿透，异地联机请使用普通同步观影。
'''


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('action', choices=['build', 'archive'])
    parser.add_argument('--output', type=Path, default=release.ROOT / 'dist/beta-archives')
    args = parser.parse_args()
    if args.action == 'build':
        release.build(components=['client'])
    else:
        release.archive(args.output, names=[release.CLIENT_NAME],
                        filenames={release.CLIENT_NAME: release.CLIENT_VERSION + '.zip'},
                        root_names={release.CLIENT_NAME: CLIENT_FOLDER_NAME})
