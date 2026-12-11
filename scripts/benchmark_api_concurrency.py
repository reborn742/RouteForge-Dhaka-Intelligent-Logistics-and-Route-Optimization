
import asyncio
import getpass
import math
import statistics
import time

import httpx


BASE_URL = "http://127.0.0.1:8000"

ENDPOINTS = [
    "/api/v1/fleet/vehicles?limit=100",
    "/api/v1/deliveries?limit=100",
    "/api/v1/analytics/overview",
]

CONCURRENCY_LEVELS = [1, 2, 5]
REQUESTS_PER_ENDPOINT = 20
WARMUP_REQUESTS = 2
TIMEOUT_SECONDS = 30.0


def percentile(values: list[float], percentile_value: float) -> float:
    ordered = sorted(values)
    index = max(
        0,
        math.ceil(percentile_value / 100 * len(ordered)) - 1,
    )
    return ordered[index]


def authenticate() -> str:
    print("RouteForge API concurrency benchmark")
    print("------------------------------------")

    username = input("Account email: ").strip()
    password = getpass.getpass("Password: ")

    if not username or not password:
        raise SystemExit("Email and password are required.")

    try:
        response = httpx.post(
            f"{BASE_URL}/api/v1/auth/token",
            data={
                "username": username,
                "password": password,
            },
            timeout=TIMEOUT_SECONDS,
        )
    except httpx.HTTPError as exc:
        raise SystemExit(
            f"Authentication request failed: {type(exc).__name__}"
        )

    if response.status_code != 200:
        raise SystemExit(
            f"Authentication failed with HTTP {response.status_code}. "
            "Check the credentials and account status."
        )

    try:
        token = response.json()["access_token"]
    except (ValueError, KeyError, TypeError):
        raise SystemExit(
            "Authentication response did not contain access_token."
        )

    if not isinstance(token, str) or not token:
        raise SystemExit("Authentication returned an invalid token.")

    print("Authentication successful. Token will not be displayed.")
    return token


async def perform_request(
    client: httpx.AsyncClient,
    endpoint: str,
    semaphore: asyncio.Semaphore,
) -> tuple[float, int | None]:
    async with semaphore:
        started = time.perf_counter()

        try:
            response = await client.get(endpoint)
            elapsed_ms = (time.perf_counter() - started) * 1000
            return elapsed_ms, response.status_code

        except httpx.HTTPError:
            elapsed_ms = (time.perf_counter() - started) * 1000
            return elapsed_ms, None


async def run_endpoint_benchmark(
    client: httpx.AsyncClient,
    endpoint: str,
    concurrency: int,
) -> None:
    semaphore = asyncio.Semaphore(concurrency)

    tasks = [
        perform_request(client, endpoint, semaphore)
        for _ in range(REQUESTS_PER_ENDPOINT)
    ]

    started = time.perf_counter()
    results = await asyncio.gather(*tasks)
    total_seconds = time.perf_counter() - started

    latencies = [result[0] for result in results]
    statuses = [result[1] for result in results]

    successful = sum(
        1 for status in statuses
        if status is not None and 200 <= status < 300
    )

    failed = len(statuses) - successful

    status_counts: dict[str, int] = {}

    for status in statuses:
        label = str(status) if status is not None else "NETWORK_ERROR"
        status_counts[label] = status_counts.get(label, 0) + 1

    print(f"\nEndpoint: {endpoint}")
    print(f"Concurrency: {concurrency}")
    print(f"Requests: {len(results)}")
    print(f"Successful: {successful}")
    print(f"Failed: {failed}")
    print(f"HTTP results: {status_counts}")
    print(f"Median: {statistics.median(latencies):.2f} ms")
    print(f"P95: {percentile(latencies, 95):.2f} ms")
    print(f"Maximum: {max(latencies):.2f} ms")
    print(
        f"Throughput: "
        f"{len(results) / total_seconds:.2f} requests/second"
    )


async def run_benchmark(token: str) -> None:
    headers = {
        "Authorization": f"Bearer {token}",
        "Accept": "application/json",
    }

    timeout = httpx.Timeout(TIMEOUT_SECONDS)

    limits = httpx.Limits(
        max_connections=10,
        max_keepalive_connections=10,
    )

    async with httpx.AsyncClient(
        base_url=BASE_URL,
        headers=headers,
        timeout=timeout,
        limits=limits,
    ) as client:

        print("\nWarm-up requests")

        for endpoint in ENDPOINTS:
            for _ in range(WARMUP_REQUESTS):
                response = await client.get(endpoint)

                if not 200 <= response.status_code < 300:
                    raise SystemExit(
                        f"Warm-up failed for {endpoint}: "
                        f"HTTP {response.status_code}. "
                        "Benchmark stopped."
                    )

        print("Warm-up successful.")

        print("\nStarting benchmark")
        print("==================")

        for concurrency in CONCURRENCY_LEVELS:
            print(f"\n{'=' * 65}")
            print(f"CONCURRENCY LEVEL: {concurrency}")
            print(f"{'=' * 65}")

            for endpoint in ENDPOINTS:
                await run_endpoint_benchmark(
                    client=client,
                    endpoint=endpoint,
                    concurrency=concurrency,
                )

    print("\nBenchmark finished.")
    print("No business records were created or modified.")


def main() -> None:
    token = authenticate()

    try:
        asyncio.run(run_benchmark(token))
    except KeyboardInterrupt:
        print("\nBenchmark interrupted by user.")


if __name__ == "__main__":
    main()
