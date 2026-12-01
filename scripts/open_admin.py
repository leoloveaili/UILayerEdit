"""Open this local deployment's administrator sign-in page on Windows."""
import os
from pathlib import Path
import sys
from urllib.request import urlopen


def open_admin(config):
    lines = config.read_text("utf-8-sig").splitlines() if config.is_file() else []
    settings = dict(line.split("=", 1) for line in lines
                    if "=" in line and not line.lstrip().startswith("#"))
    port = int(settings.get("GAMEUI_HTTP_PORT") or 8002)
    url = f"http://127.0.0.1:{port}/admin"
    with urlopen(url, timeout=5):
        pass
    os.startfile(url)


if __name__ == "__main__":
    try:
        open_admin(Path(__file__).resolve().parents[1] / ".env.m2.local")
    except (OSError, ValueError) as error:
        sys.exit(f"无法打开管理后台，请确认本机服务已启动。{error}")
