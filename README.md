# ComfyUI Remote Access

> 通过 [Tailscale](https://tailscale.com) 安全地远程访问 ComfyUI —— 零配置组网，端到端加密，无需公网 IP。

[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)
[![Tailscale](https://img.shields.io/badge/Tailscale-1.x-blue)](https://tailscale.com)

---

> **免责声明**：本项目源于作者个人环境的实践总结。文档中出现的所有 IP 地址、端口号、实例名称均为**示例**，请根据你的实际环境替换。详见各章节的占位符说明。

---

## 目录

- [背景](#背景)
- [架构概览](#架构概览)
- [快速开始](#快速开始)
- [方案对比](#方案对比)
- [项目结构](#项目结构)
- [排障指南](#排障指南)
- [安全建议](#安全建议)
- [相关链接](#相关链接)

---

## 背景

ComfyUI 是一个强大的 AI 图像生成工具，通常运行在桌面电脑上。当你希望**通过手机、平板或另一台电脑远程访问** ComfyUI WebUI 时，会面临以下问题：

- ❌ 没有公网 IP，无法直接暴露到互联网
- ❌ 端口转发配置复杂，运营商可能封禁
- ❌ 暴露到公网有安全隐患

**Tailscale** 基于 WireGuard 协议，能轻松组建虚拟局域网（Mesh VPN），实现安全的内网穿透。本项目提供了一套基于 Tailscale 远程访问 ComfyUI 的通用方案与排障指南。

### 适用场景

| 场景 | 说明 |
|------|------|
| 🏠 居家 | 手机/平板访问主力机 ComfyUI |
| 🚄 外出 | 笔记本电脑远程连回家里电脑推理 |
| 🏢 办公 | 公司电脑访问家中 GPU 工作站 |
| 👥 协作 | 团队成员共享同一台 ComfyUI 服务器 |

---

## 架构概览

### 典型拓扑

```
┌──────────────────────────────────────────────────┐
│                   Tailscale Mesh                 │
│  ┌─────────────┐         ┌──────────────────┐   │
│  │  远程设备     │◄───────►│   ComfyUI 主机   │   │
│  │ (<手机/平板  │  TLS   │ (<你的电脑       │   │
│  │  Tailscale   │  加密   │  Tailscale IP>)  │   │
│  │  IP>)        │         │                  │   │
│  └─────────────┘         │  ┌────────────┐  │   │
│                           │  │ 实例 A     │  │   │
│                           │  │ :PORT      │  │   │
│                           │  │ 0.0.0.0   │  │   │
│                           │  │ (原生支持)  │  │   │
│                           │  └────────────┘  │   │
│                           │  ┌────────────┐  │   │
│                           │  │ 实例 B     │  │   │
│                           │  │ :PORT      │  │   │
│                           │  │ 127.0.0.1  │◄──┤   │
│                           │  │ (需端口转发)│  │   │
│                           │  └────────────┘  │   │
│                           └──────────────────┘   │
└──────────────────────────────────────────────────┘
```

### 两种常见场景

ComfyUI 有多种安装方式，它们在远程访问上的表现分为两类：

| 类型 | 监听地址 | 能否远程 | 典型场景 |
|------|---------|---------|---------|
| **实例 A — 原生支持远程访问** | `0.0.0.0:PORT` ✅ | ✅ 可直接访问 | 启动参数包含 `--listen 0.0.0.0`（如手动启动的标准版、整合包等） |
| **实例 B — 需端口转发** | `127.0.0.1:PORT` ❌ | ⚠️ 需额外配置 | 启动时硬编码了 `127.0.0.1`（如 Electron 桌面版） |

> **如何判断你的 ComfyUI 属于哪类？** 请参考下方"快速开始 → 第二步"中的 `netstat` 命令。

---

## 快速开始

### 前置条件

- [Tailscale](https://tailscale.com/download) 已安装并登录（ComfyUI 主机 + 远程设备）
- ComfyUI 已在主机上正常运行
- 确认主机的 Tailscale IP（运行 `tailscale status` 或在系统托盘中查看）

### 第一步：验证基础连通性

```bash
# 在主机上 ping 自己的 Tailscale 地址
ping <你的电脑Tailscale IP>

# 查看 Tailscale 网络状态
tailscale status
```

确保远程设备和主机在同一个 Tailscale 网络中。如果 ping 不通，请先解决 Tailscale 组网问题。

### 第二步：检查 ComfyUI 端口监听状态

```powershell
# PowerShell（在 ComfyUI 主机上运行）
# 将 8188 和 8000 替换为你的 ComfyUI 实际端口
netstat -ano | findstr :8188
netstat -ano | findstr :8000
```

**关键看监听地址：**
- `0.0.0.0:端口` ✅ — 所有网卡均可访问，外部能直接连入
- `127.0.0.1:端口` ❌ — 仅本机可访问，外部无法连接

> 💡 **提示**：端口号以你的 ComfyUI 实际配置为准。如果只有一个实例，只需检查对应的单个端口。

### 第三步：根据需要执行修复

#### 情况 A：端口显示 `0.0.0.0`（实例 A）

直接访问即可。在远程设备浏览器中打开：

```
http://<你的电脑Tailscale IP>:<端口>
```

#### 情况 B：端口显示 `127.0.0.1`（实例 B）

某些 ComfyUI 启动方式（如 Electron 桌面版）会强制绑定 `127.0.0.1`，需要借助 Windows 端口转发绕过这一限制。

**以管理员身份打开 PowerShell**，执行以下命令（将 `8000` 替换为你的实际端口）：

```powershell
# 1. 添加防火墙规则，放行端口入站
netsh advfirewall firewall add rule name="ComfyUI Remote (PORT)" dir=in action=allow protocol=tcp localport=8000

# 2. 添加端口转发：0.0.0.0:PORT → 127.0.0.1:PORT
netsh interface portproxy add v4tov4 listenaddress=0.0.0.0 listenport=8000 connectaddress=127.0.0.1 connectport=8000

# 3. 验证端口转发是否生效
netsh interface portproxy show all
```

执行后再次运行 `netstat -ano | findstr :8000`，应能看到两个 LISTENING 条目：

```
TCP    0.0.0.0:8000     0.0.0.0:0     LISTENING    4212    ← 端口转发
TCP    127.0.0.1:8000   0.0.0.0:0     LISTENING    4400    ← ComfyUI
```

> ⚠️ **注意**：`netsh interface portproxy` 创建的端口转发规则在**重启电脑后会失效**。每次重启后需要重新执行第 2 步。如需持久化方案，请参考[方案对比](#方案对比)中的反向代理选项。

### 第四步：验证远程访问

在远程设备浏览器中访问：

```
http://<你的电脑Tailscale IP>:8188   # 实例 A（原生支持）
http://<你的电脑Tailscale IP>:8000   # 实例 B（需端口转发）
```

将 IP 和端口替换为你自己的值。

---

## 方案对比

| 方案 | 难度 | 持久性 | 安全性 | 适用场景 |
|------|------|--------|--------|----------|
| **⭐ 端口转发 (portproxy)** | ⭐ 低 | 重启失效 | ✅✅ 高 | Electron 桌面版等无法修改启动参数的情况 |
| **修改启动参数 `--listen`** | ⭐ 低 | ✅ 永久 | ✅✅ 高 | 标准版 ComfyUI（手动启动、整合包等） |
| **Windows 防火墙规则** | ⭐ 低 | ✅ 永久 | — | 配合以上方案使用，放行端口入站 |
| **反向代理 (nginx/IIS)** | ⭐⭐⭐ 中 | ✅ 永久 | ✅✅✅ 更高 | 多实例、HTTPS、域名访问 |
| **frp/哪吒探针** | ⭐⭐⭐⭐ 高 | ✅ 永久 | ⚠️ 中 | 无 Tailscale 时的备选方案 |
| **Cloudflare Tunnel** | ⭐⭐ 中 | ✅ 永久 | ✅✅✅ 高 | 想直接用公网域名访问 |

### 推荐策略

1. **优先**：修改 ComfyUI 启动参数，添加 `--listen 0.0.0.0`（如果你能控制启动命令）
2. **次选**：`netsh interface portproxy` 端口转发（不改应用，每次重启需重新配置）
3. **增强**：配合 Nginx 反向代理，统一管理多个 ComfyUI 实例，并启用 HTTPS

---

## 项目结构

```
comfyui-remote-access/
├── README.md                     # 本文档
├── LICENSE                       # MIT 许可证
├── .gitignore                    # Git 忽略规则
├── docs/
│   ├── troubleshooting.md        # 详细排障指南
│   └── images/                   # 架构图/截图（可选）
├── scripts/
│   ├── setup.ps1                 # Windows 一键配置脚本（参考）
│   └── cleanup.ps1               # 清理端口转发和防火墙规则（参考）
└── utils/
    └── test_server.py            # Tailscale 连通性测试工具
```

---

## 排障指南

遇到问题？请查看 [docs/troubleshooting.md](docs/troubleshooting.md) 获取详细的诊断步骤。

**常见问题速查：**

| 问题 | 可能原因 | 快速解决 |
|------|---------|---------|
| 远程设备 ping 不通主机 | Tailscale 未正确连接 | `tailscale status` 检查状态 |
| 实例 A 可以但实例 B 不行 | 实例 B 绑定 `127.0.0.1` | 添加端口转发 |
| 所有端口都不行 | 防火墙拦截了端口 | 检查防火墙入站规则 |
| 之前可以，重启后不行 | 端口转发规则丢失 | 重新执行 `netsh interface portproxy add ...` |
| 可以打开但加载很慢 | Tailscale 走 DERP 中继 | `tailscale status` 检查是否直连 |

---

## 安全建议

1. **仅通过 Tailscale 访问**：不要在公网直接暴露 ComfyUI 端口。Tailscale 提供端到端加密和身份认证
2. **Tailscale ACL**：配置[访问控制规则](https://tailscale.com/kb/1018/acls)，限制哪些设备可以访问你的 ComfyUI 服务器
3. **ComfyUI 认证**：在 ComfyUI 前加一层 HTTP Basic Auth 或 OAuth（通过反向代理实现）
4. **HTTPS**：使用反向代理或 [Tailscale Serve](https://tailscale.com/kb/1242/serve) 启用 HTTPS 加密，保护传输内容
5. **及时更新**：保持 ComfyUI、Tailscale 和操作系统安全补丁的更新

---

## 相关链接

- [Tailscale 官方网站](https://tailscale.com)
- [ComfyUI GitHub](https://github.com/comfyanonymous/ComfyUI)
- [ComfyUI 官网](https://www.comfy.org/)
- [WireGuard 协议](https://www.wireguard.com/)
- [netsh interface portproxy 文档](https://learn.microsoft.com/en-us/windows-server/networking/technologies/netsh/netsh-interface-portproxy)

---

## License

MIT License — 自由使用、修改和分享。
