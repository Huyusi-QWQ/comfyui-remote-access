# ComfyUI Remote Access

> 通过 [Tailscale](https://tailscale.com) 安全地远程访问 ComfyUI —— 零配置组网，端到端加密，无需公网 IP。

[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)
[![Tailscale](https://img.shields.io/badge/Tailscale-1.x-blue)](https://tailscale.com)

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

**Tailscale** 基于 WireGuard 协议，能轻松组建虚拟局域网（Mesh VPN），实现安全的内网穿透。本项目记录了基于 Tailscale 远程访问 ComfyUI 的完整方案与踩坑记录。

### 适用场景

| 场景 | 说明 |
|------|------|
| 🏠 居家 | 手机/平板访问主力机 ComfyUI |
| 🚄 外出 | 笔记本电脑远程连回家里电脑推理 |
| 🏢 办公 | 公司电脑访问家中 GPU 工作站 |
| 👥 协作 | 团队成员共享同一台 ComfyUI 服务器 |

---

## 架构概览

```
┌──────────────────────────────────────────────────┐
│                   Tailscale Mesh                 │
│  ┌─────────────┐         ┌──────────────────┐   │
│  │   手机/平板   │◄───────►│   Windows 电脑   │   │
│  │ 100.100.x.x  │  TLS   │ 100.106.211.116  │   │
│  └─────────────┘  1.1.1  │                  │   │
│                           │  ┌────────────┐  │   │
│                           │  │ 秋叶整合版   │  │   │
│                           │  │ :8188       │  │   │
│                           │  │ 0.0.0.0:8188│  │   │
│                           │  └────────────┘  │   │
│                           │  ┌────────────┐  │   │
│                           │  │ 桌面版      │  │   │
│                           │  │ :8000       │  │   │
│                           │  │ 127.0.0.1   │◄──┤   │
│                           │  │ (portproxy) │  │   │
│                           │  └────────────┘  │   │
│                           └──────────────────┘   │
└──────────────────────────────────────────────────┘
```

### 组件说明

| 组件 | 端口 | 监听地址 | 能否远程 | 说明 |
|------|------|---------|---------|------|
| 秋叶整合版 | `:8188` | `0.0.0.0` | ✅ 原生支持 | 启动参数包含 `--listen 0.0.0.0` |
| 官方桌面版 | `:8000` | `127.0.0.1` | ⚠️ 需转发 | Electron 硬编码 `--listen 127.0.0.1` |

---

## 快速开始

### 前置条件

- [Tailscale](https://tailscale.com/download) 已安装并登录（电脑 + 手机）
- ComfyUI 已在电脑上正常运行
- 确认电脑的 Tailscale IP（`tailscale status` 或系统托盘中查看）

### 第一步：验证基础连通性

```bash
# 在电脑上 ping 自己的 Tailscale 地址
ping 100.x.x.x

# 查看 Tailscale 网络状态
tailscale status
```

确保手机和电脑在同一个 Tailscale 网络中。

### 第二步：检查 ComfyUI 端口监听状态

```powershell
# PowerShell（电脑上运行）
netstat -ano | findstr :8188
netstat -ano | findstr :8000
```

**关键看监听地址：**
- `0.0.0.0:PORT` ✅ — 外部可访问
- `127.0.0.1:PORT` ❌ — 仅本机可访问

### 第三步：根据需要执行修复

#### 情况 A：端口显示 `0.0.0.0`（秋叶版通常如此）

直接手机访问 `http://<电脑TailscaleIP>:<端口>` 即可。

#### 情况 B：端口显示 `127.0.0.1`（官方桌面版常见）

桌面版 Electron 启动时硬编码了 `--listen 127.0.0.1`，需要用端口转发解决。

**以管理员身份打开 PowerShell**，执行：

```powershell
# 1. 添加防火墙规则
netsh advfirewall firewall add rule name="ComfyUI Desktop 8000" dir=in action=allow protocol=tcp localport=8000

# 2. 添加端口转发：0.0.0.0:8000 → 127.0.0.1:8000
netsh interface portproxy add v4tov4 listenaddress=0.0.0.0 listenport=8000 connectaddress=127.0.0.1 connectport=8000

# 3. 验证
netsh interface portproxy show all
```

> ⚠️ **注意**：端口转发规则在**重启后失效**，重启电脑后需重新执行第 2 步。

### 第四步：验证远程访问

在手机浏览器中访问：

```
http://<电脑TailscaleIP>:8188   # 秋叶整合版
http://<电脑TailscaleIP>:8000   # 官方桌面版（需要端口转发）
```

---

## 方案对比

| 方案 | 难度 | 持久性 | 安全性 | 适用场景 |
|------|------|--------|--------|----------|
| **⭐ 端口转发 (portproxy)** | ⭐ 低 | 重启失效 | ✅✅ 高 | 桌面版 Electron（无法改启动参数） |
| **修改启动参数 `--listen`** | ⭐ 低 | ✅ 永久 | ✅✅ 高 | 标准版 ComfyUI（秋叶/手动安装） |
| **Windows 防火墙规则** | ⭐ 低 | ✅ 永久 | — | 配合以上方案使用，放行端口 |
| **反向代理 (nginx/IIS)** | ⭐⭐⭐ 中 | ✅ 永久 | ✅✅✅ 更高 | 多实例、HTTPS、域名访问 |
| **frp/哪吒探针** | ⭐⭐⭐⭐ 高 | ✅ 永久 | ⚠️ 中 | 无 Tailscale 时的备选方案 |
| **Cloudflare Tunnel** | ⭐⭐ 中 | ✅ 永久 | ✅✅✅ 高 | 想直接用公网域名访问 |

### 推荐策略

1. **优先**：修改 ComfyUI 启动参数，添加 `--listen 0.0.0.0`
2. **次选**：`netsh interface portproxy` 端口转发（不改应用）
3. **增强**：配合 Nginx 反向代理，统一管理多个 ComfyUI 实例

---

## 项目结构

```
comfyui-remote-access/
├── README.md                     # 本文档
├── LICENSE                       # MIT 许可证
├── .gitignore                    # Git 忽略规则
├── docs/
│   ├── troubleshooting.md        # 详细排障指南
│   └── images/                   # 架构图/截图
├── scripts/
│   ├── setup.ps1                 # Windows 一键配置脚本
│   └── cleanup.ps1               # 清理端口转发和防火墙规则
└── utils/
    └── test_server.py            # Tailscale 连通性测试工具
```

---

## 排障指南

遇到问题？请查看 [docs/troubleshooting.md](docs/troubleshooting.md) 获取详细的诊断步骤。

**常见问题速查：**

| 问题 | 可能原因 | 快速解决 |
|------|---------|---------|
| 手机 ping 不通电脑 | Tailscale 未正确连接 | `tailscale status` 检查状态 |
| 8188 可以但 8000 不行 | 桌面版绑定 `127.0.0.1` | 添加端口转发 |
| 两个端口都不行 | 防火墙拦截 | 检查防火墙规则 |
| 之前可以，重启后不行 | 端口转发规则丢失 | 重新添加 portproxy |
| 可以打开但加载慢 | Tailscale DERP 中继 | 检查是否直连 |

---

## 安全建议

1. **仅使用 Tailscale 访问**：不在公网直接暴露 ComfyUI 端口
2. **Tailscale ACL**：配置访问控制规则，限制哪些设备可以访问 GPU 服务器
3. **ComfyUI 认证**：在 ComfyUI 前加一层 HTTP Basic Auth 或 OAuth（通过反向代理）
4. **HTTPS**：使用反向代理或 Tailscale Serve 启用 HTTPS 加密
5. **及时更新**：保持 ComfyUI、Tailscale 和系统补丁更新

---

## 相关链接

- [Tailscale 官方网站](https://tailscale.com)
- [ComfyUI GitHub](https://github.com/comfyanonymous/ComfyUI)
- [ComfyUI 官方桌面版](https://www.comfy.org/)
- [WireGuard 协议](https://www.wireguard.com/)
- [netsh interface portproxy 文档](https://learn.microsoft.com/en-us/windows-server/networking/technologies/netsh/netsh-interface-portproxy)

---

## License

MIT License — 自由使用、修改和分享。
