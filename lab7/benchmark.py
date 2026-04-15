import csv
import json
import time
import uuid
import statistics
import sys
from concurrent.futures import ThreadPoolExecutor, as_completed
from urllib.request import Request, urlopen
from urllib.error import HTTPError

BASE_URL = sys.argv[1] if len(sys.argv) > 1 else "http://localhost:8000"
REQUESTS_PER_THREAD = 50
THREAD_COUNTS = [1, 5, 10, 50]
OUTPUT_CSV = "/app/results/benchmark_results.csv"

import os
os.makedirs("/app/results", exist_ok=True)

created_ids: list = []


def http_request(method: str, path: str, body: dict | None = None) -> tuple:
    """Выполняет HTTP-запрос и возвращает (status, elapsed_ms)."""
    url = f"{BASE_URL}{path}"
    data = json.dumps(body).encode() if body else None
    headers = {"Content-Type": "application/json"} if body else {}
    req = Request(url, data=data, headers=headers, method=method)
    start = time.perf_counter()
    try:
        resp = urlopen(req, timeout=60)
        elapsed = (time.perf_counter() - start) * 1000
        content = resp.read()
        return resp.status, elapsed, content
    except HTTPError as e:
        elapsed = (time.perf_counter() - start) * 1000
        e.read()
        return e.code, elapsed, b""


def seed_data(n: int = 10):
    """Создаёт начальные данные для тестирования."""
    for i in range(n):
        uid = uuid.uuid4().hex[:8]
        body = {
            "name": f"Тест Поставщик {uid}",
            "inn": f"{7700000000 + i + hash(uid) % 9999:012d}"[:12],
            "contact_person": f"Контакт {uid}",
            "phone": f"+7-495-{i:03d}-00-00",
            "email": f"test{uid}@example.com",
            "address": f"г. Москва, ул. Тестовая, д. {i}",
            "contract_number": f"BENCH-{uid}-{i:04d}",
        }
        status, _, content = http_request("POST", "/suppliers", body)
        if status == 201:
            data = json.loads(content)
            created_ids.append(data["id"])


def scenario_read(_thread_id: int, n: int) -> list:
    """Сценарий 1: только чтение — GET /suppliers."""
    timings = []
    for _ in range(n):
        _, ms, _ = http_request("GET", "/suppliers")
        timings.append(ms)
    return timings


def scenario_write(_thread_id: int, n: int) -> list:
    """Сценарий 2: только запись — POST /suppliers и PUT /suppliers/{id}."""
    timings = []
    for i in range(n):
        uid = uuid.uuid4().hex[:8]
        body = {
            "name": f"BenchW {uid}",
            "inn": f"{uid[:12]:0<12}",
            "contact_person": f"Person {uid}",
            "phone": f"+7-999-{i:03d}-00-00",
            "email": f"w{uid}@example.com",
            "address": f"Адрес {uid}",
            "contract_number": f"W-{uid}-{i}",
        }
        status, ms, content = http_request("POST", "/suppliers", body)
        timings.append(ms)

        if status == 201 and i % 2 == 0:
            data = json.loads(content)
            sid = data["id"]
            _, ms2, _ = http_request("PUT", f"/suppliers/{sid}", {"name": f"Updated {uid}"})
            timings.append(ms2)
    return timings


def scenario_mixed(_thread_id: int, n: int) -> list:
    """Сценарий 3: смешанный чтение + запись — 50/50."""
    timings = []
    for i in range(n):
        if i % 2 == 0:
            _, ms, _ = http_request("GET", "/suppliers")
        else:
            uid = uuid.uuid4().hex[:8]
            body = {
                "name": f"BenchM {uid}",
                "inn": f"{uid[:12]:0<12}",
                "contact_person": f"Mix {uid}",
                "phone": f"+7-888-{i:03d}-00-00",
                "email": f"m{uid}@example.com",
                "address": f"Микс {uid}",
                "contract_number": f"M-{uid}-{i}",
            }
            _, ms, _ = http_request("POST", "/suppliers", body)
        timings.append(ms)
    return timings


def scenario_write_report(_thread_id: int, n: int) -> list:
    """Сценарий 4: запись + построение отчёта — POST /suppliers и POST /reports/generate."""
    timings = []
    for i in range(n):
        if i % 2 == 0:
            uid = uuid.uuid4().hex[:8]
            body = {
                "name": f"BenchR {uid}",
                "inn": f"{uid[:12]:0<12}",
                "contact_person": f"Rep {uid}",
                "phone": f"+7-777-{i:03d}-00-00",
                "email": f"r{uid}@example.com",
                "address": f"Отчёт {uid}",
                "contract_number": f"R-{uid}-{i}",
            }
            _, ms, _ = http_request("POST", "/suppliers", body)
        else:
            _, ms, _ = http_request("POST", "/reports/generate")
        timings.append(ms)
    return timings


SCENARIOS = {
    "read_only": scenario_read,
    "write_only": scenario_write,
    "mixed_rw": scenario_mixed,
    "write_report": scenario_write_report,
}


def run_scenario(name: str, func, threads: int, requests_per_thread: int) -> dict:
    all_timings = []
    start = time.perf_counter()

    with ThreadPoolExecutor(max_workers=threads) as pool:
        futures = [pool.submit(func, tid, requests_per_thread) for tid in range(threads)]
        for f in as_completed(futures):
            all_timings.extend(f.result())

    total_time = time.perf_counter() - start
    avg = statistics.mean(all_timings)
    std = statistics.stdev(all_timings) if len(all_timings) > 1 else 0.0
    p95 = sorted(all_timings)[int(len(all_timings) * 0.95)]

    return {
        "scenario": name,
        "threads": threads,
        "total_requests": len(all_timings),
        "total_time_s": round(total_time, 3),
        "avg_ms": round(avg, 2),
        "std_ms": round(std, 2),
        "p95_ms": round(p95, 2),
    }


def wait_for_service(timeout: int = 120):
    """Ожидает доступности CRUD-сервиса перед запуском."""
    import socket
    from urllib.parse import urlparse
    parsed = urlparse(BASE_URL)
    host = parsed.hostname
    port = parsed.port or 80
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            s = socket.create_connection((host, port), timeout=2)
            s.close()
            return
        except OSError:
            print(f"Waiting for {BASE_URL}...")
            time.sleep(2)
    raise RuntimeError(f"Service {BASE_URL} not available after {timeout}s")


def main():
    print(f"Benchmark target: {BASE_URL}")
    wait_for_service()
    print("Seeding data...")
    seed_data(10)
    print(f"Seeded {len(created_ids)} suppliers\n")

    results = []
    for scenario_name, scenario_func in SCENARIOS.items():
        for tc in THREAD_COUNTS:
            label = f"{scenario_name} / {tc} threads"
            print(f"Running: {label}...")
            row = run_scenario(scenario_name, scenario_func, tc, REQUESTS_PER_THREAD)
            results.append(row)
            print(f"  Done: {row['total_requests']} reqs in {row['total_time_s']}s, "
                  f"avg={row['avg_ms']}ms, p95={row['p95_ms']}ms")

    with open(OUTPUT_CSV, "w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=["scenario", "threads", "total_requests",
                                                "total_time_s", "avg_ms", "std_ms", "p95_ms"])
        writer.writeheader()
        writer.writerows(results)

    print(f"\nResults saved to {OUTPUT_CSV}")


if __name__ == "__main__":
    main()
