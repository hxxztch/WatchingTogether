"""Read-only SSH checks for the installed public room service."""
import argparse
import base64
import io
import json
from pathlib import Path
import sys
from urllib.parse import urlsplit

import paramiko


def read_settings(path):
    values = {}
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        name, sep, value = line.strip().partition("=")
        if sep and name.startswith("WT_"):
            if name in values:
                raise ValueError("Duplicate WT setting")
            value = value.strip()
            values[name] = json.loads(value) if value.startswith('"') else value
    return values


CHECK = """
set -eu
systemctl is-enabled watching-together nginx watching-together-renew.timer
systemctl is-active watching-together nginx watching-together-renew.timer
systemctl show watching-together -p NRestarts -p MemoryCurrent
systemctl show watching-together-renew.service -p Result
systemctl show watching-together-renew.timer -p NextElapseUSecRealtime
sudo -n nginx -t -q
sudo -n openssl x509 -in /etc/letsencrypt/live/watching-together-ip/fullchain.pem -noout -dates -checkend 86400
cd /opt/watching-together/current
sha256sum -c server.pyz.sha256
sha256sum server.pyz
"""


def check(values):
    host, port = values["WT_SSH_HOST"], int(values["WT_SSH_PORT"])
    origin = urlsplit(values["WT_ROOM_URL"])
    if origin.scheme != "wss" or origin.hostname != host:
        raise ValueError("Unexpected public origin")
    key = paramiko.RSAKey.from_private_key(io.StringIO(values["WT_SSH_PRIVATE_KEY"].replace("\\n", "\n")))
    if key.get_base64() != values["WT_SSH_PUBLIC_KEY"].split()[1]:
        raise ValueError("Inconsistent SSH key pair")
    algorithm, data = values["WT_SSH_HOST_KEY"].split()[:2]
    if algorithm != "ssh-ed25519":
        raise ValueError("Expected an Ed25519 host key")
    pin = paramiko.Ed25519Key(data=base64.b64decode(data, validate=True))
    with paramiko.SSHClient() as client:
        pin_name = host if port == 22 else "[{}]:{}".format(host, port)
        client.get_host_keys().add(pin_name, algorithm, pin)
        client.connect(host, port=port, username=values["WT_SSH_USER"], pkey=key,
                       allow_agent=False, look_for_keys=False, timeout=10,
                       banner_timeout=10, auth_timeout=10)
        _, addresses, _ = client.exec_command("hostname -I", timeout=10)
        if values["WT_SERVER_PRIVATE_IP"] not in addresses.read().decode().split():
            raise ValueError("Unexpected instance")
        _, stdout, _ = client.exec_command(CHECK, timeout=25)
        output = stdout.read().decode()
        print(output, end="")
        return stdout.channel.recv_exit_status()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--env-file", type=Path, required=True)
    options = parser.parse_args()
    try:
        sys.exit(check(read_settings(options.env_file)))
    except Exception as exc:
        # Never expose values from the environment or remote authentication errors.
        sys.exit("Service check failed: " + type(exc).__name__)
