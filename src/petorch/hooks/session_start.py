import json
import os
import sys
import urllib.request
from collections.abc import Mapping
from pathlib import Path
from typing import TextIO

from petorch.config import app_dirs, load_settings


def main(stdin: TextIO = sys.stdin, env: Mapping = os.environ, port: int | None = None,
         config_dir: Path | None = None) -> int:
    try:
        config_dir = config_dir or app_dirs(env).config_dir
        token = (config_dir / "hook-token").read_text(encoding="utf-8").strip()
        if not token:
            return 0
        body = json.loads(stdin.read())
        for key, var in (("messaging_socket", "CLAUDE_CODE_MESSAGING_SOCKET"),
                         ("messaging_token", "CLAUDE_CODE_MESSAGING_TOKEN")):
            if env.get(var):
                body[key] = env[var]
        port = port or load_settings(config_dir / "settings.json").port
        req = urllib.request.Request(f"http://127.0.0.1:{port}/h/{token}/SessionStart",
                                     data=json.dumps(body).encode("utf-8"), method="POST",
                                     headers={"Content-Type": "application/json"})
        urllib.request.urlopen(req, timeout=0.1).close()
    except Exception:
        pass
    return 0


if __name__ == "__main__":
    sys.stdin.reconfigure(encoding="utf-8")
    sys.exit(main())
