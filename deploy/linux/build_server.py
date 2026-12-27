"""Build the stable room server as an offline Python zip application."""
import argparse
import hashlib
from io import BytesIO
from pathlib import Path
import re
import urllib.request
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo


HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
WHEEL = "websockets-13.1-py3-none-any.whl"
WHEEL_URL = ("https://files.pythonhosted.org/packages/56/27/"
             "96a5cd2626d11c8280656c6c71d8ab50fe006490ef9971ccd154e0c42cd2/" + WHEEL)
WHEEL_HASH = "a9a396a6ad26130cdae92ae10c36af09d9bfe6cafe69670fd3b6da9b07b4044f"
SOURCES = ("server.py", "app/__init__.py", "app/chat_media.py", "app/cloud.py", "app/version.py",
           "app/catalog_protocol.py")


def wheel_data():
    lock = (ROOT / "packaging/requirements-lock.txt").read_text(encoding="utf-8-sig")
    if "websockets==13.1" not in lock.splitlines():
        raise ValueError("Review the pinned server dependency before packaging")
    cached = ROOT / "build/cloud-stable" / WHEEL
    if cached.is_file():
        data = cached.read_bytes()
    else:
        with urllib.request.urlopen(WHEEL_URL, timeout=30) as response:
            data = response.read(1024 * 1024)
    if hashlib.sha256(data).hexdigest() != WHEEL_HASH:
        raise ValueError("Unexpected websockets wheel digest")
    return data


def build():
    files = {name: (ROOT / name).read_bytes().replace(b"\r\n", b"\n") for name in SOURCES}
    version = re.search(rb'CLIENT_VERSION\s*=\s*"(beta\d+\.\d+\.\d+)"', files["app/version.py"])
    if not version:
        raise ValueError("Only a stable beta checkout can be packaged")
    files["__main__.py"] = (HERE / "entrypoint.py").read_bytes().replace(b"\r\n", b"\n")
    with ZipFile(BytesIO(wheel_data())) as wheel:
        for item in wheel.namelist():
            if (item.startswith("websockets/") and item.endswith(".py")) or item.endswith(".dist-info/LICENSE"):
                files[item] = wheel.read(item)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=ROOT / "dist" / "linux")
    output = parser.parse_args().output / version[1].decode() / "server.pyz"
    output.parent.mkdir(parents=True, exist_ok=True)
    with ZipFile(output, "w") as archive:
        for name, data in sorted(files.items()):
            archive.writestr(ZipInfo(name), data, compress_type=ZIP_DEFLATED)
    digest = hashlib.sha256(output.read_bytes()).hexdigest()
    output.with_suffix(".pyz.sha256").write_text(digest + "  server.pyz\n", encoding="ascii")
    print(output, digest)


if __name__ == "__main__":
    build()
