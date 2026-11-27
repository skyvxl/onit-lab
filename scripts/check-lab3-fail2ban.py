#!/usr/bin/env python3
"""Check Gitea's Fail2ban jail using synthetic events in a disposable project."""

from datetime import datetime, timezone
import re
import time

from lab3_check import check, run_checks, test_project


OVERRIDE = """
services:
  gitea:
    ports: !reset []
  fail2ban:
    volumes:
      - ./fail2ban/fixtures/gitea.log.sample:/tmp/gitea-fixture.log:ro
"""
TEST_IP = "192.0.2.44"


def wait_for(condition, message):
    deadline = time.monotonic() + 15
    while not condition():
        check(time.monotonic() < deadline, message)
        time.sleep(0.5)


def main():
    with test_project("auth", "infra/docker-compose.yaml", OVERRIDE) as (_, compose):
        compose("up", "-d", "--wait", "--wait-timeout", "90", "fail2ban")

        def fail2ban(*args):
            return compose("exec", "-T", "fail2ban", *args, capture=True)

        report = fail2ban("fail2ban-regex", "/tmp/gitea-fixture.log",
                          "/data/filter.d/gitea.conf")
        check(re.search(r"\b2 matched, 2 missed\b", report), report)
        print("Фильтр: 2 из 4 строк совпали (IPv4 и IPv6).", flush=True)

        def banned():
            return TEST_IP in fail2ban("fail2ban-client", "get", "gitea", "banip").split()

        check(not banned(), "Тестовый адрес уже заблокирован.")
        timestamp = datetime.now(timezone.utc).strftime("%Y/%m/%d %H:%M:%S")
        event = (
            f"{timestamp} routers/web/auth/auth.go:309:SignInPost() [W] "
            f"Failed authentication attempt for lab-fixture from {TEST_IP}: synthetic event\n"
        )
        def write_events(count):
            compose("exec", "-T", "gitea", "sh", "-c", "cat >> /data/gitea/log/gitea.log",
                    input_text=event * count)

        try:
            write_events(4)
            wait_for(
                lambda: re.search(r"Total failed:\s+4\b", fail2ban("fail2ban-client", "status", "gitea")),
                "Jail не посчитал первые четыре записи за 15 секунд.",
            )
            check(not banned(), "Jail заблокировал адрес раньше пятой записи.")
            print("Четыре синтетические записи: блокировки ещё нет.", flush=True)

            write_events(1)
            wait_for(banned, "Jail не заблокировал тестовый адрес после пятой записи.")
            rules = fail2ban("iptables", "-S", "f2b-gitea")
            check(f"-s {TEST_IP}/32" in rules, "Запись о бане есть, но правила для адреса нет.")
            print(f"Пять синтетических записей: правило для {TEST_IP} создано.", flush=True)
        finally:
            if banned():
                fail2ban("fail2ban-client", "set", "gitea", "unbanip", TEST_IP)

        check(not banned(), "Разблокировка не сработала.")
        rules = fail2ban("iptables", "-S", "f2b-gitea")
        check(f"-s {TEST_IP}/32" not in rules, "Правило сохранилось после разблокировки.")
        print("Разблокировка: правило удалено.", flush=True)

    print("Проверка Fail2ban пройдена, тестовый проект удалён.", flush=True)


if __name__ == "__main__":
    raise SystemExit(run_checks(main))
