#!/usr/bin/env python3
"""
ComfyUI Remote Access — 连通性测试工具

用于验证 Tailscale 网络中的 ComfyUI 实例是否可正常访问。
支持端口可达性检测、HTTP 响应验证、监听地址分析。

用法:
    # 测试默认地址 (127.0.0.1:8188, 8000)
    python test_server.py

    # 测试 Tailscale 远程地址
    python test_server.py --target 100.106.211.116 --ports 8188 8000

    # 详细输出模式
    python test_server.py -v

    # JSON 输出（适合脚本调用）
    python test_server.py --json
"""

import argparse
import json
import platform
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field, asdict
from typing import List, Optional, Dict


# ────────────────────────────────────────────────────────────
#  数据模型
# ────────────────────────────────────────────────────────────


@dataclass
class PortCheckResult:
    """单个端口的检查结果"""
    port: int
    host: str
    reachable: bool = False
    http_ok: bool = False
    listen_address: str = ""
    response_time_ms: float = 0.0
    error: str = ""
    headers: Dict[str, str] = field(default_factory=dict)


@dataclass
class SystemInfo:
    """系统环境信息"""
    hostname: str = ""
    platform: str = ""
    python_version: str = ""
    tailscale_ips: List[str] = field(default_factory=list)
    tailscale_status: str = ""


# ────────────────────────────────────────────────────────────
#  辅助函数
# ────────────────────────────────────────────────────────────


def get_system_info() -> SystemInfo:
    """收集当前系统的环境信息"""
    info = SystemInfo(
        hostname=socket.gethostname(),
        platform=f"{platform.system()} {platform.release()}",
        python_version=sys.version.split()[0],
    )

    # 尝试获取 Tailscale IP
    try:
        if platform.system() == "Windows":
            result = subprocess.run(
                ["tailscale", "ip", "-4"],
                capture_output=True, text=True, timeout=5
            )
        else:
            result = subprocess.run(
                ["tailscale", "ip", "-4"],
                capture_output=True, text=True, timeout=5
            )
        if result.returncode == 0:
            ip = result.stdout.strip()
            if ip:
                info.tailscale_ips = [ip]
    except (FileNotFoundError, subprocess.TimeoutExpired, subprocess.CalledProcessError):
        pass

    # 尝试获取 Tailscale 状态
    try:
        result = subprocess.run(
            ["tailscale", "status"],
            capture_output=True, text=True, timeout=5
        )
        if result.returncode == 0:
            info.tailscale_status = result.stdout.strip()
    except (FileNotFoundError, subprocess.TimeoutExpired, subprocess.CalledProcessError):
        info.tailscale_status = "tailscale CLI not found or not running"

    return info


def get_listen_address(port: int) -> str:
    """
    通过 netstat 检查端口在哪个地址上监听。

    Returns:
        "0.0.0.0", "127.0.0.1", "::", 或空字符串（未找到）
    """
    try:
        if platform.system() == "Windows":
            cmd = f"netstat -ano | findstr :{port}"
            result = subprocess.run(cmd, shell=True, capture_output=True, text=True, timeout=10)
        else:
            cmd = ["netstat", "-tlnp"]
            result = subprocess.run(cmd, capture_output=True, text=True, timeout=10)
            # Linux netstat 输出格式不同，交给 grep 风格处理
            lines = result.stdout.splitlines()
            for line in lines:
                if f":{port} " in line or f":{port}\t" in line:
                    parts = line.split()
                    if len(parts) >= 4:
                        addr = parts[3]
                        host = addr.rsplit(":", 1)[0]
                        return host if host != "*" else "0.0.0.0"
            return ""
    except (subprocess.TimeoutExpired, FileNotFoundError):
        pass

    for line in result.stdout.splitlines():
        if "LISTEN" in line and f":{port}" in line:
            parts = line.strip().split()
            if len(parts) >= 2:
                addr = parts[1]
                host = addr.rsplit(":", 1)[0]
                return host if host != "*" else "0.0.0.0"

    return ""


def check_port(host: str, port: int, timeout: float = 3.0) -> PortCheckResult:
    """
    检查指定端口的 TCP 可达性和 HTTP 响应。

    Args:
        host: 目标 IP 地址
        port: 目标端口
        timeout: 连接超时时间（秒）

    Returns:
        PortCheckResult 包含所有检查结果
    """
    result = PortCheckResult(port=port, host=host)

    # ── TCP 可达性检查 ──
    try:
        start = time.perf_counter()
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        sock.settimeout(timeout)
        sock.connect((host, port))
        sock.close()
        elapsed = (time.perf_counter() - start) * 1000
        result.reachable = True
        result.response_time_ms = round(elapsed, 1)
    except socket.timeout:
        result.error = f"Connection timed out after {timeout}s"
        return result
    except socket.error as e:
        result.error = f"Connection refused or socket error: {e}"
        return result

    # ── HTTP 响应检查 ──
    try:
        req = urllib.request.Request(f"http://{host}:{port}/", method="GET")
        start = time.perf_counter()
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            elapsed = (time.perf_counter() - start) * 1000
            result.http_ok = 200 <= resp.status < 400
            result.response_time_ms = round(elapsed, 1)
            # 提取关键响应头
            for key in ("server", "content-type", "content-length"):
                val = resp.headers.get(key)
                if val:
                    result.headers[key] = val
    except urllib.error.HTTPError as e:
        # 4xx/5xx 也算 HTTP 可到达
        result.http_ok = True
        result.error = f"HTTP {e.code}: {e.reason}"
    except (urllib.error.URLError, socket.error) as e:
        result.error = f"HTTP request failed: {e}"

    # ── 监听地址检查（仅本机有效） ──
    if host in ("127.0.0.1", "localhost", "::1") or host.startswith("100."):
        addr = get_listen_address(port)
        if addr:
            result.listen_address = addr

    return result


# ────────────────────────────────────────────────────────────
#  报告输出
# ────────────────────────────────────────────────────────────


def print_header(text: str, char: str = "=") -> None:
    """打印分隔标题"""
    print(f"\n{char * 60}")
    print(f"  {text}")
    print(f"{char * 60}")


def print_result(result: PortCheckResult, verbose: bool = False) -> None:
    """打印单个端口的检查结果"""
    icon = "✅" if result.reachable else "❌"
    http_icon = "✅" if result.http_ok else ("⚠️" if result.reachable else "—")
    listen_icon = "✅" if result.listen_address == "0.0.0.0" else (
        "⚠️" if result.listen_address == "127.0.0.1" else "—"
    )

    print(f"\n  {icon} 端口 {result.host}:{result.port}")
    print(f"     TCP 可达:    {http_icon}  ({result.response_time_ms}ms)" if result.reachable
          else f"     TCP 可达:    ❌ ({result.error})")
    print(f"     HTTP 响应:   {http_icon}" if result.http_ok or not result.reachable
          else f"     HTTP 响应:   ❌")
    if result.listen_address:
        listen_text = f"{result.listen_address}:{result.port}"
        print(f"     监听地址:    {listen_icon}  {listen_text}")
        if result.listen_address == "127.0.0.1":
            print(f"                    ⚠️  仅本机可访问！远程连接需端口转发")

    if verbose and result.headers:
        print(f"     响应头:")
        for k, v in result.headers.items():
            print(f"       {k}: {v}")

    if verbose and result.error and result.reachable:
        print(f"     备注: {result.error}")


def print_system_info(info: SystemInfo) -> None:
    """打印系统环境信息"""
    print(f"    主机名:      {info.hostname}")
    print(f"    操作系统:    {info.platform}")
    print(f"    Python:      {info.python_version}")
    if info.tailscale_ips:
        for ip in info.tailscale_ips:
            print(f"    Tailscale IP: {ip}")
    print(f"    Tailscale 状态: {info.tailscale_status[:80]}..." if len(info.tailscale_status) > 80
          else f"    Tailscale 状态: {info.tailscale_status}")


def print_summary(results: List[PortCheckResult]) -> None:
    """打印汇总表格"""
    print(f"\n{'─' * 60}")
    print(f"  {'端口':<12} {'可达':<8} {'HTTP':<8} {'监听地址':<20} {'响应时间':<10}")
    print(f"{'─' * 60}")
    for r in results:
        reachable = "✅" if r.reachable else "❌"
        http = "✅" if r.http_ok else ("❌" if r.reachable else "—")
        addr = r.listen_address if r.listen_address else "—"
        if r.listen_address == "127.0.0.1":
            addr = "127.0.0.1 ⚠️"
        latency = f"{r.response_time_ms}ms" if r.reachable else "—"
        print(f"  {f'{r.host}:{r.port}':<12} {reachable:<8} {http:<8} {addr:<20} {latency:<10}")
    print(f"{'─' * 60}")


def print_json(data: dict) -> None:
    """JSON 格式输出"""
    print(json.dumps(data, ensure_ascii=False, indent=2))


# ────────────────────────────────────────────────────────────
#  CLI 主入口
# ────────────────────────────────────────────────────────────


def parse_args(argv: Optional[List[str]] = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="ComfyUI Remote Access — Tailscale 连通性测试工具",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
示例:
  %(prog)s                             测试本机 8188 和 8000
  %(prog)s --target 100.106.211.116    测试 Tailscale 远程地址
  %(prog)s --ports 8188 8000 7860      测试自定义端口列表
  %(prog)s -v                          详细输出模式
  %(prog)s --json                      JSON 格式输出
        """,
    )
    parser.add_argument(
        "--target", "-t",
        default="127.0.0.1",
        help="目标 IP 地址（默认: 127.0.0.1，使用 Tailscale IP 进行远程测试）"
    )
    parser.add_argument(
        "--ports", "-p",
        type=int, nargs="+",
        default=[8188, 8000],
        help="要检测的端口列表（默认: 8188 8000）"
    )
    parser.add_argument(
        "--verbose", "-v",
        action="store_true",
        help="详细输出模式，显示响应头和额外信息"
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="以 JSON 格式输出结果（适合脚本调用）"
    )
    parser.add_argument(
        "--timeout",
        type=float,
        default=3.0,
        help="单端口超时秒数（默认: 3.0）"
    )
    return parser.parse_args(argv)


def main(argv: Optional[List[str]] = None) -> int:
    args = parse_args(argv)

    # ── 收集环境信息 ──
    sysinfo = get_system_info()

    # ── 执行端口检查 ──
    results: List[PortCheckResult] = []
    for port in args.ports:
        result = check_port(args.target, port, timeout=args.timeout)
        results.append(result)

    # ── 输出结果 ──
    if args.json:
        output = {
            "system": asdict(sysinfo),
            "target": args.target,
            "results": [asdict(r) for r in results],
            "timestamp": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        }
        print_json(output)
        return 0 if any(r.reachable for r in results) else 1

    print_header("ComfyUI 远程访问 — 连通性检测")
    print(f"  检测时间: {time.strftime('%Y-%m-%d %H:%M:%S')}")
    print_system_info(sysinfo)

    print_header("端口检查")
    for result in results:
        print_result(result, verbose=args.verbose)

    print_summary(results)

    # ── 建议 ──
    unreachable = [r for r in results if not r.reachable]
    local_only = [r for r in results if r.listen_address == "127.0.0.1"]

    if unreachable:
        print(f"\n  💡 建议:")
        for r in unreachable:
            print(f"     - {r.host}:{r.port} 不可达。检查：")
            print(f"       1. ComfyUI 是否在运行？")
            print(f"       2. 应用是否绑定了 127.0.0.1 而非 0.0.0.0？")
            print(f"       3. Windows 防火墙是否放行了该端口？")

    if local_only:
        print(f"\n  ⚠️  以下端口仅监听在 127.0.0.1，远程无法直接访问:")
        for r in local_only:
            print(f"     - {r.port} 端口")
        print(f"     解决方案: netsh interface portproxy add v4tov4 "
              f"listenaddress=0.0.0.0 listenport={local_only[0].port} "
              f"connectaddress=127.0.0.1 connectport={local_only[0].port}")

    return 0 if any(r.reachable for r in results) else 1


if __name__ == "__main__":
    sys.exit(main())
