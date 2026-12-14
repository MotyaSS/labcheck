"""Проверка релиза в изолированном Compose-проекте. Нужны Python 3 и Docker Compose v2."""

import argparse
import json
import os
import platform
import secrets
import socket
import subprocess
import sys
import time
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.error import HTTPError, URLError
from urllib.request import ProxyHandler, build_opener

ROOT = Path(__file__).resolve().parents[1]


def verify(record: Path) -> None:
    record.parent.mkdir(parents=True, exist_ok=True)
    name = "labcheck-test-" + secrets.token_hex(5)
    env = {
        k: v
        for k, v in os.environ.items()
        if not k.startswith(("LABCHECK_", "COMPOSE_", "POSTGRES_", "LAB_"))
    }
    with TemporaryDirectory() as tmp, record.open("x", encoding="utf-8") as file:

        def note(value: str) -> None:
            print(value, flush=True)
            print(value, file=file, flush=True)

        note("UTC " + time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()))
        note(platform.platform())
        settings = str(Path(tmp) / "test.env")
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        subprocess.run(
            [sys.executable, "scripts/setup_env.py", "--out", settings, "--port", str(port)],
            cwd=ROOT,
            check=True,
            stdout=subprocess.DEVNULL,
        )
        config = dict(line.split("=", 1) for line in Path(settings).read_text().splitlines())

        def compose(*args: str) -> str:
            note("$ docker compose " + " ".join(args))
            result = subprocess.run(
                [
                    "docker",
                    "compose",
                    "-p",
                    name,
                    "--env-file",
                    settings,
                    "--profile",
                    "checks",
                    *args,
                ],
                cwd=ROOT,
                env=env,
                capture_output=True,
                text=True,
            )
            if result.returncode:
                error = result.stderr[-1200:] + "\n" + result.stdout[-1600:]
                for value in config.values():
                    error = error.replace(value, "***")
                note(error)
                raise RuntimeError("Сбой Docker Compose")
            return result.stdout.strip()

        opener = build_opener(ProxyHandler({}))

        def expect(path: str, status: int) -> None:
            end = time.monotonic() + 35
            while time.monotonic() < end:
                try:
                    with opener.open(
                        f"http://127.0.0.1:{port}/health/{path}", timeout=6
                    ) as response:
                        code = response.status
                except HTTPError as exc:
                    code = exc.code
                except (URLError, TimeoutError):
                    code = 0
                if code == status:
                    note(f"/health/{path} HTTP {code}")
                    return
                time.sleep(0.3)
            raise RuntimeError(f"Нет ожидаемого HTTP {status} для {path}")

        try:
            note(compose("version"))
            compose("config", "--quiet")
            compose("build", "api", "checks")
            compose("up", "-d", "--wait", "--wait-timeout", "120", "api", "test-db")
            expect("ready", 200)
            note(compose("exec", "-T", "api", "alembic", "check"))
            note(compose("exec", "-T", "api", "python", "-m", "pip", "check"))
            note(compose("run", "--rm", "checks"))
            demo = compose("run", "--rm", "checks", "python", "scripts/demo_release.py")
            stats = json.loads(demo[demo.index("{") :])
            if stats["reports"] != 1 or stats["decisions"] != 2 or stats["acknowledged"] != 1:
                raise RuntimeError("Не пройдена проверка восстановления")
            note(demo)
            compose("stop", "db")
            expect("live", 200)
            expect("ready", 503)
            compose("up", "-d", "--wait", "--wait-timeout", "90", "db")
            expect("ready", 200)
        finally:
            # Имя создаётся заново при каждом запуске. Основной проект не затрагивается.
            compose("down", "--volumes", "--rmi", "local")
            # Для run --rm в Compose 2.31 может остаться тег образа без контейнера.
            for service in ("checks", "api"):
                image = f"{name}-{service}:latest"
                if subprocess.check_output(["docker", "image", "ls", "-q", image], env=env).strip():
                    subprocess.run(
                        ["docker", "image", "rm", image],
                        env=env,
                        check=True,
                        stdout=subprocess.DEVNULL,
                    )
        note("PASS")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--out", type=Path, default=ROOT / "build" / ("check-" + secrets.token_hex(4) + ".txt")
    )
    args = parser.parse_args()
    print("Протокол", args.out, flush=True)
    verify(args.out)
