from __future__ import annotations

import argparse
import importlib
import os
import pathlib
import py_compile
import sys
import tempfile


ROOT = pathlib.Path(__file__).resolve().parents[1]
REQUIRED_MODULES = [
    "streamlit",
    "pandas",
    "numpy",
    "plotly",
    "requests",
    "mysql.connector",
    "redis",
]
PY_FILES = ["testv4.py", "testv4_utils.py", "run_backend_backtest.py"]


def load_dotenv(path: pathlib.Path) -> None:
    if not path.exists():
        return
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


def check_python() -> list[str]:
    errors: list[str] = []
    if sys.version_info < (3, 10):
        errors.append(f"Python 3.10+ required; found {sys.version.split()[0]}")
    return errors


def check_imports() -> list[str]:
    errors: list[str] = []
    for module_name in REQUIRED_MODULES:
        try:
            importlib.import_module(module_name)
        except Exception as exc:
            errors.append(f"Cannot import {module_name}: {exc}")
    return errors


def check_compile() -> list[str]:
    errors: list[str] = []
    cache_dir = pathlib.Path(tempfile.gettempdir()) / "pattern_analysis_verify_pycache"
    cache_dir.mkdir(parents=True, exist_ok=True)
    for name in PY_FILES:
        try:
            output_name = name.replace("\\", "_").replace("/", "_") + ".pyc"
            py_compile.compile(str(ROOT / name), cfile=str(cache_dir / output_name), doraise=True)
        except Exception as exc:
            errors.append(f"Compile failed for {name}: {exc}")
    return errors


def check_optional_services(require_db: bool, require_redis: bool) -> list[str]:
    errors: list[str] = []
    load_dotenv(ROOT / ".env")

    if require_db:
        try:
            import mysql.connector

            conn = mysql.connector.connect(
                host=os.getenv("DB_HOST", "localhost"),
                port=int(os.getenv("DB_PORT", "3307")),
                user=os.getenv("DB_USER", "tradeuser"),
                password=os.getenv("DB_PASSWORD", ""),
                database=os.getenv("DB_NAME", "myts"),
                connection_timeout=5,
            )
            conn.close()
        except Exception as exc:
            errors.append(f"MariaDB check failed: {exc}")

    if require_redis:
        try:
            import redis

            client = redis.Redis.from_url(os.getenv("REDIS_URL", "redis://localhost:6379/0"))
            client.ping()
        except Exception as exc:
            errors.append(f"Redis check failed: {exc}")

    return errors


def main() -> int:
    parser = argparse.ArgumentParser(description="Verify Pattern Analysis installation.")
    parser.add_argument("--require-db", action="store_true", help="Fail if MariaDB is unavailable.")
    parser.add_argument("--require-redis", action="store_true", help="Fail if Redis is unavailable.")
    args = parser.parse_args()

    errors = []
    errors.extend(check_python())
    errors.extend(check_imports())
    errors.extend(check_compile())
    errors.extend(check_optional_services(args.require_db, args.require_redis))

    if errors:
        print("Installation verification failed:")
        for error in errors:
            print(f" - {error}")
        return 1

    print("Installation verification passed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
