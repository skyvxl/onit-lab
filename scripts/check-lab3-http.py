#!/usr/bin/env python3
"""Check limits, safe search and WAF modes against a disposable local stack."""

from collections import Counter
import json
import secrets
import subprocess
import time
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener

from lab3_check import check, run_checks, test_project


OVERRIDE = """
services:
  caddy:
    ports: !override
      - target: 80
        host_ip: 127.0.0.1
  waf:
    ports: !override
      - target: 8080
        host_ip: 127.0.0.1
"""


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


HTTP = build_opener(ProxyHandler({}), NoRedirect())


def request(origin, path, expected=None, message=None, content_type="application/json"):
    data = json.dumps({"message": message}).encode() if message is not None else None
    headers = {"Content-Type": content_type} if data is not None else {}
    try:
        response = HTTP.open(Request(origin + path, data=data, headers=headers), timeout=5)
    except HTTPError as error:
        response = error
    except URLError as error:
        raise RuntimeError(f"{origin + path}: {error.reason}") from error
    with response:
        status = response.code
        check(expected is None or expected == status,
              f"{path}: ожидался HTTP {expected}, получен {status}.")
        return status, response.headers, response.read().decode("utf-8", errors="replace")


def endpoint(compose, service, target):
    address = compose("port", service, target, capture=True).strip()
    host, separator, port = address.rpartition(":")
    check(separator and host == "127.0.0.1" and port.isdecimal() and 0 < int(port) <= 65535,
          f"Ожидался локальный адрес тестового {service}, получен {address!r}.")
    return f"http://{address}"


def check_version(origin, version):
    _, headers, body = request(origin, "/version", 200)
    check(json.loads(body).get("version") == version and headers.get("X-App-Version") == version,
          "Версия HTTP-сервиса не совпадает с версией тестового проекта.")


def check_limits(compose):
    for service, count, expected in (
        ("my_backend", 3, "500000000 268435456"),
        ("postgres", 1, "1000000000 536870912"),
    ):
        ids = compose("ps", "-q", service, capture=True).split()
        check(len(ids) == count, f"{service}: ожидалось {count} контейнеров, найдено {len(ids)}.")
        result = subprocess.check_output(
            ["docker", "inspect", "--format", "{{.HostConfig.NanoCpus}} {{.HostConfig.Memory}}", *ids],
            text=True,
        ).splitlines()
        check(result == [expected] * count, f"{service}: неверные лимиты Docker: {result}.")
    print("Docker: три реплики по 0,5 CPU / 256 МиБ, PostgreSQL — 1 CPU / 512 МиБ.", flush=True)


def check_rate(origin, limit, expected):
    time.sleep(1.1)
    start = time.monotonic()
    counts = Counter(request(origin, "/")[0] for _ in range(8))
    check(time.monotonic() - start < 1,
          "Восемь запросов заняли больше секунды, сравнивать секундный лимит нельзя.")
    check(counts == expected, f"Порог {limit}: ожидалось {expected}, получено {dict(counts)}.")
    print(f"Порог {limit}/с, 8 обычных GET /: {dict(sorted(counts.items()))}.", flush=True)
    time.sleep(1.1)


def check_search(origin):
    request(origin, "/messages", 201, message="<b>Чай & кофе</b>")
    request(origin, "/messages", 201, message="Готовность 50%")
    request(origin, "/messages", 201, message="Готовность 50 единиц")
    _, headers, body = request(origin, "/search?" + urlencode({"q": "чай"}), 200)
    check("&lt;b&gt;Чай &amp; кофе&lt;/b&gt;" in body and "<b>Чай" not in body,
          "Поиск по слову «чай» не вернул экранированное сообщение.")
    _, _, body = request(origin, "/search?" + urlencode({"q": "50%"}), 200)
    check("Готовность 50%" in body and "Готовность 50 единиц" not in body,
          "Символ процента должен обрабатываться как часть поисковой строки.")
    check("script-src 'self'" in headers.get("Content-Security-Policy", "") and
          headers.get("X-Frame-Options") == "DENY", "Защитные заголовки не пришли через WAF.")
    print("Поиск: без учёта регистра, HTML экранирован, % ищется буквально, CSP присутствует.", flush=True)


def check_waf(compose, version):
    for mode, expected in (("On", 403), ("DetectionOnly", 400), ("On", 403)):
        compose("up", "-d", "--no-deps", "--force-recreate", "--wait", "--wait-timeout", "60",
                "waf", settings={"WAF_MODE": mode})
        origin = endpoint(compose, "waf", "8080")
        check_version(origin, version)
        _, headers, _ = request(origin, "/messages", expected, message="",
                                content_type="application/x-onit-lab")
        check(bool(headers.get("X-Served-By")) == (mode == "DetectionOnly"),
              f"{mode}: заголовки не подтверждают ожидаемый источник ответа.")
        logs = compose("logs", "--no-color", "--tail", "80", "waf", capture=True)
        check('"ruleId":"920420"' in logs and '"ruleId":"949110"' in logs,
              f"{mode}: в журнале нет ожидаемых правил CRS 920420 и 949110.")
        print(f"WAF {mode}: HTTP {expected}, срабатывание CRS найдено в журнале.", flush=True)


def main():
    settings = {
        "APP_IMAGE": "onit-lr3-app:check",
        "CADDY_IMAGE": "onit-lr3-caddy:check",
        "MIGRATE_IMAGE": "onit-lr3-migrate:check",
        "DB_USER": "guestbook", "DB_NAME": "guestbook", "DB_PASSWORD": secrets.token_hex(24),
        "WAF_PROXY_SUBNET": "172.30.54.0/29", "WAF_PROXY_POOL": "172.30.54.4/30",
        "WAF_PROXY_IP": "172.30.54.2", "RATE_LIMIT_EVENTS": "50", "LB_POLICY": "round_robin",
        "WAF_MODE": "On",
    }
    with test_project("http", "docker-compose.yaml", OVERRIDE, settings) as (version, compose):
        compose("up", "-d", "--build", "--wait", "--wait-timeout", "120", "caddy")
        check_limits(compose)
        direct = endpoint(compose, "caddy", "80")
        check_version(direct, version)
        check_rate(direct, 50, {200: 8})

        compose("up", "-d", "--no-deps", "--no-build", "--force-recreate", "--wait",
                "caddy", settings={"RATE_LIMIT_EVENTS": "5"})
        direct = endpoint(compose, "caddy", "80")
        check_version(direct, version)
        check_rate(direct, 5, {200: 5, 429: 3})

        compose("up", "-d", "--no-deps", "--wait", "--wait-timeout", "60", "waf")
        protected = endpoint(compose, "waf", "8080")
        check_version(protected, version)
        time.sleep(1.1)
        check_search(protected)
        check_waf(compose, version)

    print("Проверка HTTP пройдена, тестовый проект удалён.", flush=True)


if __name__ == "__main__":
    raise SystemExit(run_checks(main))
