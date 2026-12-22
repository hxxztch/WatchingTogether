"""Build a local, standalone Win64 trial from one verified checkpoint. Never publish it."""
import argparse
from hashlib import sha256
from importlib.metadata import distribution
import json
import os
from pathlib import Path
import platform
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
from zipfile import ZIP_STORED, ZipFile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from tools.yachiyo_checkpoints import files_from
from tools.yachiyo_feedback import verify
from tools.yachiyo_portable import EXTRA_RESOURCES, RESOURCES

RUNTIME_DLLS = ('concrt140.dll', 'msvcp140.dll', 'msvcp140_1.dll', 'msvcp140_2.dll',
                'msvcp140_codecvt_ids.dll', 'vcruntime140.dll', 'vcruntime140_1.dll')
README = """八千代 · 独立体验版   {slot}   ·   {commit}

Windows 10 / 11（x64）
请先解压，再双击「{name}」。只需这个 EXE，无需安装 Python 或会夜机。
首次打开需要几秒钟，请稍候。

离线体验
  • 「离线演示逐句回复」会播放三句预写对白。等待时可以打草稿，也可以点「停止」。
  • 「我来改对白」可逐轮修改、预览逐句节奏并保存。点「复制本段已评内容」可带回开发对话。
  • 支持多组试写时，可切回上一组。选「换题」表示这个问题不合适，清空对白代表删答。
  • 原电脑上有对照实验时，可用「同题盲选」比较真实回答。历史回答和选择不会随 EXE 转移。

在线试聊
  • 在左下角选择 DeepSeek、千问或自定义服务，点「设置接口」。官方接口只需填自己的 API Key。
  • 如需更换模型，可以填写账号支持的模型名。自定义服务需填写完整的 HTTPS 接口地址。
  • 保存后点击「发送」或按回车才会请求模型。消息和试聊前文会发给所选服务，可能计费。
  • 「填入话题」可先看示例再修改。「评价这句」可保存反馈，「我的评价」可回看和删除。

本机数据
  API Key、评价和改稿保存在本机 Windows 账户下，不随 EXE 迁移，不会自动上传到开发端。
  保存位置为 %LOCALAPPDATA%\\WatchingTogether\\ai\\experience。试聊不会改写主程序的长期记忆。
  如果换电脑或换 Windows 账户，请重新填写 API Key。可在「设置接口」里删除该服务的密钥。
"""


def prepare(source, stage):
    meta = verify(source)
    # Read only the checkpoint's reviewed, committed public files. No working directory copy.
    files = files_from(meta['commit'])
    for name, raw in files.items():
        if sha256(raw).hexdigest() != meta['files'][name]:
            raise ValueError('固定版与提交内容不一致。')
        target = stage / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(raw)
    public = {k: meta[k] for k in ('slot', 'commit', 'topics', 'focus')}
    resources = (*RESOURCES, *(p for p in EXTRA_RESOURCES if p in files))
    public['files'] = {name: meta['files'][name] for name in resources}
    (stage / 'trial.json').write_text(json.dumps(public, ensure_ascii=False), 'utf-8')
    (stage / 'tools/__init__.py').touch()
    shutil.copyfile(ROOT / 'tools/yachiyo_portable.py', stage / 'tools/yachiyo_portable.py')
    shutil.copyfile(ROOT / 'assets/app_icon.ico', stage / 'assets/app_icon.ico')
    (stage / 'launcher.py').write_text(
        'from tools.yachiyo_portable import main\nraise SystemExit(main())\n', 'utf-8')
    return public


def freeze(stage, resources):
    import PySide6

    qt = Path(PySide6.__file__).parent
    args = [sys.executable, '-I', '-B', '-m', 'PyInstaller', '--name', 'YachiyoTrial',
            '--onefile', '--windowed', '--noupx', '--log-level', 'WARN',
            '--paths', str(stage), '--icon', 'assets/app_icon.ico', '--exclude-module', 'tkinter']
    for name in (*resources, 'assets/app_icon.ico', 'trial.json'):
        args.extend(['--add-data', name + os.pathsep + str(Path(name).parent)])
    for name in RUNTIME_DLLS:
        args.extend(['--add-binary', str(qt / name) + os.pathsep + '.'])
    env = {k: v for k, v in os.environ.items() if not k.startswith(('PYTHON', 'QT_', 'QML'))}
    subprocess.run([*args, 'launcher.py'], cwd=stage, env=env, check=True)
    return stage / 'dist/YachiyoTrial.exe'


def smoke(exe):
    # Environment emulates a second Windows account with no checkout or development runtime.
    with TemporaryDirectory(prefix='八千代 试运行 ') as home:
        env = {k: v for k, v in os.environ.items() if k.upper() in
               {'SYSTEMROOT', 'WINDIR', 'COMSPEC', 'SYSTEMDRIVE', 'NUMBER_OF_PROCESSORS', 'OS'}}
        env.update(PATH=os.path.join(os.environ['SystemRoot'], 'System32'), TEMP=home, TMP=home,
                   LOCALAPPDATA=home, APPDATA=home, USERPROFILE=home, QT_QPA_PLATFORM='windows')
        trial = Path(home) / '八千代 体验版.exe'
        shutil.copyfile(exe, trial)
        subprocess.run([str(trial), '--check'], env=env, cwd=home, check=True, timeout=90)


def notices(archive):
    archive.write(Path(sys.base_prefix) / 'LICENSE.txt', 'licenses/Python.txt')
    notes = ['Python ' + sys.version.split()[0] + '  https://www.python.org/']
    for name in ('PySide6_Essentials', 'shiboken6', 'pyinstaller'):
        package = distribution(name)
        notes.append(name + ' ' + package.version + '  ' + (package.metadata.get('License-Expression') or ''))
        for entry in package.files:
            if '.dist-info/licenses/' in str(entry) and 'Commercial' not in entry.name:
                archive.write(entry.locate(), f'licenses/{name}/{entry.name}')
    notes.extend(['Qt for Python  https://code.qt.io/cgit/pyside/pyside-setup.git/',
                  'Qt  https://download.qt.io/official_releases/qt/',
                  'GNU LGPLv3  https://www.gnu.org/licenses/lgpl-3.0.html',
                  'GNU GPLv3  https://www.gnu.org/licenses/gpl-3.0.html',
                  'PyInstaller  https://pyinstaller.org/'])
    archive.writestr('licenses/Components.txt', '\r\n'.join(notes))


def build(source, output):
    output.mkdir(parents=True, exist_ok=True)
    workspace = ROOT / 'build'
    workspace.mkdir(exist_ok=True)
    with TemporaryDirectory(dir=workspace, prefix='trial-') as directory:
        stage = Path(directory)
        meta = prepare(source, stage)
        base = '八千代体验版-' + meta['slot'] + '-Win64'
        exe = output / (base + '.exe')
        package = output / (base + '.zip')
        if exe.exists() or package.exists():
            raise FileExistsError('请指定空的输出位置，避免覆盖已有体验版。')
        built = freeze(stage, meta['files'])
        smoke(built)
        readme = README.format(slot=meta['slot'], commit=meta['commit'][:7], name=exe.name)
        bundle = stage / package.name
        with ZipFile(bundle, 'x', compression=ZIP_STORED) as archive:
            archive.write(built, exe.name)
            archive.writestr('使用说明.txt', readme.replace('\n', '\r\n').encode('utf-8-sig'))
            notices(archive)
        with ZipFile(bundle) as archive:
            if archive.testzip() is not None or archive.read(exe.name) != built.read_bytes():
                raise ValueError('压缩包校验失败。')
        for src, dest in ((built, exe), (bundle, package)):
            with src.open('rb') as inp, dest.open('xb') as out:
                shutil.copyfileobj(inp, out)
            print(dest, sha256(dest.read_bytes()).hexdigest())


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source', type=Path, help='包含 version.json 的固定体验版目录')
    parser.add_argument('--output', type=Path, default=ROOT / 'dist/yachiyo-trial')
    options = parser.parse_args()
    if sys.platform != 'win32' or platform.machine().lower() not in ('amd64', 'x86_64') or sys.maxsize < 2**32:
        parser.error('请使用 Windows x64 构建环境。')
    build(options.source.resolve(), options.output.resolve())
