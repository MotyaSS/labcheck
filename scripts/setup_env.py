"""Создать локальные ключи для Compose без вывода секретов на экран."""

import argparse
import os
import secrets
from pathlib import Path


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path, default=Path(".env"))
    parser.add_argument("--port", type=int, default=8000)
    args = parser.parse_args()
    if not 1024 <= args.port <= 65535:
        parser.error("Нужен порт от 1024 до 65535")
    try:
        fd = os.open(args.out, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError:
        parser.error("Файл уже существует. Оставляем его без изменений.")
    with os.fdopen(fd, "w", encoding="utf-8") as file:
        for name in ("POSTGRES_PASSWORD", "LAB_STUDENT", "LAB_TEACHER"):
            file.write(f"{name}={secrets.token_hex(24)}\n")
        file.write(f"LABCHECK_PORT={args.port}\n")
    print("Файл настроек создан", args.out)


if __name__ == "__main__":
    main()
