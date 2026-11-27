"""An isolated Compose project for the Lab 3 integration checks."""

import contextlib
import os
from pathlib import Path
import secrets
import signal
import subprocess
import tempfile


ROOT = Path(__file__).resolve().parents[1]


def check(condition, message):
    if not condition:
        raise RuntimeError(message)


@contextlib.contextmanager
def test_project(name, compose_file, override, settings=None):
    project = f"onit-lr3-{name}-{secrets.token_hex(4)}"
    env = dict(os.environ, **(settings or {}))
    env.pop("COMPOSE_PROFILES", None)
    env["APP_VERSION"] = project

    with tempfile.TemporaryDirectory(prefix=project + "-") as scratch:
        override_path = Path(scratch, "compose.yaml")
        override_path.write_text(override, encoding="utf-8")
        command = [
            "docker", "compose", "--env-file", os.devnull, "-p", project,
            "-f", str(ROOT / compose_file), "-f", str(override_path),
            "--profile", "sec",
        ]

        def compose(*args, capture=False, settings=None, input_text=None):
            args_env = dict(env, **(settings or {}))
            return subprocess.run(
                [*command, *args], cwd=ROOT, env=args_env, check=True,
                text=True, stdout=subprocess.PIPE if capture else None,
                input=input_text,
            ).stdout

        print(f"Тестовый проект {project}", flush=True)
        try:
            yield project, compose
        finally:
            compose("down", "--volumes", "--timeout", "5", capture=True)


def run_checks(main):
    def interrupt(signum, frame):
        raise KeyboardInterrupt

    signal.signal(signal.SIGTERM, interrupt)
    try:
        main()
    except KeyboardInterrupt:
        print("Проверка прервана.", flush=True)
        return 130
    except (OSError, RuntimeError, subprocess.CalledProcessError) as error:
        print(f"Ошибка проверки: {error}", flush=True)
        return 1
    return 0
