"""FloeScholar 独立免环境打包后端启动入口（供 PyInstaller 冻结为 standalone 可执行文件）。"""

from __future__ import annotations

import argparse
import multiprocessing
import os
from pathlib import Path


def _configure_tls_certificates() -> None:
    """在脱离宿主 Python 环境时自动绑定 certifi 根证书，确保外网 HTTPS 请求可靠验证。"""
    try:
        import certifi

        ca_bundle = certifi.where()
    except Exception:
        ca_bundle = ""
    if not ca_bundle or not Path(ca_bundle).is_file():
        return
    for env_key in ("SSL_CERT_FILE", "REQUESTS_CA_BUNDLE"):
        cur = os.environ.get(env_key, "").strip()
        if not cur or not Path(cur).is_file():
            os.environ[env_key] = ca_bundle


_configure_tls_certificates()

# 显式引入 uvicorn 动态加载子模块与核心依赖，确保 PyInstaller 冻结时完整收集
import uvicorn  # noqa: E402
import uvicorn.lifespan  # noqa: E402
import uvicorn.lifespan.on  # noqa: E402
import uvicorn.logging  # noqa: E402
import uvicorn.loops  # noqa: E402
import uvicorn.loops.auto  # noqa: E402
import uvicorn.protocols  # noqa: E402
import uvicorn.protocols.http  # noqa: E402
import uvicorn.protocols.http.auto  # noqa: E402
import uvicorn.protocols.websockets  # noqa: E402
import uvicorn.protocols.websockets.auto  # noqa: E402

from backend.main import app  # noqa: E402


def main() -> None:
    """解析启动参数并运行 FastAPI/Uvicorn 服务。"""
    parser = argparse.ArgumentParser(description="FloeScholar Standalone Backend Server")
    parser.add_argument("--host", default="127.0.0.1", help="监听地址")
    parser.add_argument(
        "--port",
        type=int,
        default=int(os.environ.get("FLOESCHOLAR_PORT", "18960")),
        help="监听端口",
    )
    args, _ = parser.parse_known_args()
    uvicorn.run(app, host=args.host, port=args.port, log_level="warning")


if __name__ == "__main__":
    multiprocessing.freeze_support()
    main()
