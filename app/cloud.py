"""Shared protocol for the public room service. No deployment credentials."""
import re


PUBLIC_ORIGIN = "wss://129.211.229.177"
HOST_PATH = "/host"


def is_guest_path(path):
    return isinstance(path, str) and re.fullmatch(r"/room/[A-Za-z0-9_-]{43}", path) is not None


class CloudHost:
    """A hosted room on the public service has no local listener or subprocess."""
    lan = False

    def __init__(self):
        self.origin = PUBLIC_ORIGIN
        self.url = self.origin + HOST_PATH

    def guest_endpoint(self, path):
        if not is_guest_path(path):
            raise ValueError("Invalid room invitation path")
        return self.origin + path
