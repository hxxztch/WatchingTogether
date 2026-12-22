"""Bundle the independent Windows updater and publish the same standalone payload."""
from pathlib import Path
import hashlib
import zipfile
import os
import subprocess
import tempfile
from functools import lru_cache

ROOT = Path(__file__).resolve().parent


@lru_cache(maxsize=1)
def executable():
    compiler = Path(os.environ.get('WINDIR', r'C:\Windows')) / 'Microsoft.NET/Framework/v4.0.30319/csc.exe'
    if not compiler.is_file():
        raise RuntimeError('Windows .NET Framework C# compiler is required to build the repair EXE')
    with tempfile.TemporaryDirectory(prefix='wt-repair-build-') as tmp:
        work = Path(tmp)
        target = work / 'repair.exe'
        arguments = [str(compiler), '/nologo', '/target:winexe', '/platform:anycpu',
                     '/optimize+', '/reference:System.Windows.Forms.dll', '/out:' + str(target)]
        for name in ('repair_current.ps1', 'repair_core.ps1', 'apply_update.ps1'):
            source = work / name
            source.write_text((ROOT / name).read_text(encoding='utf-8-sig'), encoding='utf-8-sig')
            arguments.append('/resource:' + str(source) + ',' + name)
        arguments.append(str(ROOT / 'repair_launcher.cs'))
        subprocess.run(arguments, check=True, capture_output=True)
        return target.read_bytes()


def payload():
    result = {'更新修复助手.exe': executable()}
    result['更新修复助手说明.txt'] = (
        '日常更新仍使用客户端设置中的更新功能；独立助手用于内置更新失效或客户端无法启动时修复。\n'
        '退出客户端，双击软件目录中的“更新修复助手.exe”。助手也可单独运行并选择安装目录，支持客户端 EXE 丢失时修复。\n'
        '选择稳定版或测试版，助手自动检查后续版本，下载并校验官方完整包后安装；也支持同版本修复。\n'
        '下载更新需要访问 GitHub。助手可独立运行，保留 config.json、收藏表情及其他个人文件。\n'
        '下载中断后重新运行可继续下载。安装未确认时保留备份。\n'
        '若上次更新中断，关闭客户端后运行助手，按提示离线恢复旧版。也可运行安装目录 .wt-update 中的 recover.cmd。\n'
        '若新版已能正常使用，可在客户端设置中确认保留当前版本，或运行 .wt-update 中的 keep-current.cmd 清理备份。\n'
        '修复助手随软件更新；也可从 GitHub Release 单独下载新版 WatchingTogether-update-repair.zip。\n'
    ).encode('utf-8-sig')
    return result


def install_into(package):
    for name, data in payload().items():
        target = Path(package) / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)


def build(output):
    output = Path(output)
    output.mkdir(parents=True, exist_ok=True)
    target = output / 'WatchingTogether-update-repair.zip'
    with zipfile.ZipFile(target, 'w', compression=zipfile.ZIP_DEFLATED) as archive:
        for name, data in payload().items():
            archive.writestr(name, data)
    target.with_suffix('.zip.sha256.txt').write_text(hashlib.sha256(target.read_bytes()).hexdigest() + '  ' + target.name + '\n', encoding='utf-8')
    return target


if __name__ == '__main__':
    import sys
    print(build(sys.argv[1] if len(sys.argv) > 1 else ROOT.parent / 'dist/update-repair'))
