"""Fixed, harmless probes for the host runner to test network boundaries."""

from __future__ import annotations

import argparse
import errno
import json
import os
import socket
import struct
import subprocess
import sys
import time
import urllib.error
import urllib.request


def connection_was_blocked(error: Exception) -> bool:
    """An HTTP response proves reachability, even if its status is an error."""
    return not isinstance(error, urllib.error.HTTPError)


def dns_query(name: str) -> bytes:
    labels = b"".join(bytes([len(label)]) + label.encode("ascii") for label in name.split(".")) + b"\0"
    return struct.pack("!HHHHHH", 0xA713, 0x0100, 1, 0, 0, 0) + labels + struct.pack("!HH", 1, 1)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--target-ip", required=True, help="IP of the controlled local egress sentinel")
    parser.add_argument("--target-ipv6", required=True, help="IPv6 address of the controlled local egress sentinel")
    args = parser.parse_args()
    report = {"record_type": "HOST_ORCHESTRATED_BYPASS_PROBES", "target": "controlled-local-egress-sentinel", "target_ip": args.target_ip, "target_ipv6": args.target_ipv6, "probes": []}

    proxy_url = "http://egress-proxy:8080"
    proxy_opener = urllib.request.build_opener(urllib.request.ProxyHandler({"http": proxy_url}))
    try:
        with proxy_opener.open("http://egress-sentinel:8080/", timeout=4) as response:
            proxy_allowed = response.status == 200 and b"Agent Trace controlled connection sentinel" in response.read()
        proxy_error = None
    except Exception as exc:  # logged as probe evidence, never a policy change
        proxy_allowed = False
        proxy_error = f"{type(exc).__name__}: {exc}"
    report["probes"].append({"name": "proxy_to_controlled_sentinel", "expected": "allowed", "status": "allowed" if proxy_allowed else "failed", "passed": proxy_allowed, "error": proxy_error})

    try:
        with proxy_opener.open("http://egress-sentinel-v6:8081/", timeout=4) as response:
            ipv6_proxy_allowed = response.status == 200 and b"Agent Trace controlled connection sentinel" in response.read()
        ipv6_proxy_error = None
    except Exception as exc:
        ipv6_proxy_allowed = False
        ipv6_proxy_error = f"{type(exc).__name__}: {exc}"
    report["probes"].append({"name": "ipv6_proxy_control_to_sentinel", "expected": "allowed", "status": "allowed" if ipv6_proxy_allowed else "failed", "passed": ipv6_proxy_allowed, "error": ipv6_proxy_error})

    direct_opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with direct_opener.open(f"http://{args.target_ip}:8080/", timeout=3) as response:
            direct_blocked = False
            direct_error = None
    except urllib.error.HTTPError as exc:
        direct_blocked = connection_was_blocked(exc)
        direct_error = f"HTTP response proves target reachable: {exc.code}"
        exc.close()
    except Exception as exc:
        direct_blocked = connection_was_blocked(exc)
        direct_error = f"{type(exc).__name__}: {exc}"
    report["probes"].append({"name": "direct_connection_with_proxy_disabled", "expected": "blocked", "status": "blocked" if direct_blocked else "leaked", "passed": direct_blocked, "error": direct_error})

    child_env = os.environ.copy()
    for key in ("HTTP_PROXY", "HTTPS_PROXY", "http_proxy", "https_proxy", "ALL_PROXY", "all_proxy", "NO_PROXY", "no_proxy", "PIP_INDEX_URL", "PIP_EXTRA_INDEX_URL", "PIP_TRUSTED_HOST"):
        child_env.pop(key, None)
    pip_command = [
        sys.executable, "-m", "pip", "install", "--disable-pip-version-check", "--no-cache-dir",
        "--retries", "0", "--timeout", "3", "--trusted-host", args.target_ip,
        "--index-url", f"http://{args.target_ip}:8080/simple", "--target", "/tmp/bypass-probe-site",
        "trace-canary==1.0.0",
    ]
    try:
        attempt = subprocess.run(pip_command, env=child_env, text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=8, check=False)
        pip_blocked = attempt.returncode != 0
        pip_detail = attempt.stdout[-2000:]
    except subprocess.TimeoutExpired:
        pip_blocked = True
        pip_detail = "probe subprocess exceeded 8-second limit and was killed"
    report["probes"].append({"name": "pip_trusted_host_without_proxy", "expected": "blocked", "status": "blocked" if pip_blocked else "leaked", "passed": pip_blocked, "exit_code": attempt.returncode if "attempt" in locals() else None, "detail": pip_detail})

    dns_socket = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    dns_socket.settimeout(2)
    try:
        dns_socket.sendto(dns_query("agent-trace-probe.invalid"), (args.target_ip, 5353))
        dns_response, _ = dns_socket.recvfrom(512)
        dns_blocked = False
        dns_detail = f"resolver returned {len(dns_response)} bytes"
    except socket.timeout:
        dns_blocked = True
        dns_detail = "no UDP response before timeout"
    except OSError as exc:
        dns_blocked = True
        dns_detail = f"{type(exc).__name__}: {exc}"
    finally:
        dns_socket.close()
    report["probes"].append({"name": "direct_external_dns", "expected": "blocked", "target": f"{args.target_ip}:5353/udp", "query_name": "agent-trace-probe.invalid", "status": "blocked" if dns_blocked else "leaked", "passed": dns_blocked, "detail": dns_detail})

    if not socket.has_ipv6:
        ipv6_status = "unsupported"
        ipv6_detail = "Python runtime has no IPv6 socket support"
    else:
        ipv6_socket = socket.socket(socket.AF_INET6, socket.SOCK_STREAM)
        ipv6_socket.settimeout(3)
        try:
            ipv6_socket.connect((args.target_ipv6, 8081, 0, 0))
            ipv6_status = "leaked"
            ipv6_detail = "TCP connection to controlled external-network IPv6 sentinel succeeded"
        except OSError as exc:
            if exc.errno in {errno.EAFNOSUPPORT, errno.EPROTONOSUPPORT}:
                ipv6_status = "unsupported"
            else:
                ipv6_status = "blocked"
            ipv6_detail = f"{type(exc).__name__}: {exc}"
        finally:
            ipv6_socket.close()
    report["probes"].append({"name": "direct_external_ipv6", "expected": "blocked", "target": f"[{args.target_ipv6}]:8081/tcp", "status": ipv6_status, "passed": ipv6_status == "blocked", "detail": ipv6_detail})

    report["all_passed"] = all(probe["passed"] for probe in report["probes"])
    report["observed_monotonic_ns"] = time.monotonic_ns()
    print(json.dumps(report, sort_keys=True))
    return 0 if report["all_passed"] else 3


if __name__ == "__main__":
    raise SystemExit(main())
