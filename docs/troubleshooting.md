# 排障指南：ComfyUI 远程访问失败

> 本文档基于真实排障经历编写，记录了完整的诊断思路和修复过程。

---

## 目录

- [症状描述](#症状描述)
- [诊断流程](#诊断流程)
- [根因分析](#根因分析)
- [修复方案](#修复方案)
- [验证方法](#验证方法)
- [常见场景](#常见场景)

---

## 症状描述

### 环境

- **操作系统**：Windows 11 x64
- **组网工具**：Tailscale（电脑 IP: `100.106.211.116`，手机 IP: `100.100.77.93`）
- **ComfyUI 秋叶整合版**：端口 `8188`
- **ComfyUI 官方桌面版（Electron）**：端口 `8000`

### 具体症状

| 测试项 | 结果 |
|--------|------|
| 电脑本机访问 `http://127.0.0.1:8000` | ✅ 成功 |
| 电脑本机访问 `http://127.0.0.1:8188` | ✅ 成功 |
| 手机访问 `http://100.106.211.116:8188` | ✅ 成功 |
| 手机访问 `http://100.106.211.116:8000` | ❌ 连接失败 |
| 电脑 ping 手机 Tailscale IP | ✅ 通 |
| 手机 ping 电脑 Tailscale IP | ✅ 通 |

**结论**：Tailscale 网络本身正常，问题限定在**桌面版 ComfyUI 的 8000 端口**。

---

## 诊断流程

### 步骤 1：查看端口监听状态

```powershell
# 查看 8000 端口（桌面版）
netstat -ano | findstr :8000

# 查看 8188 端口（秋叶版，用于对比）
netstat -ano | findstr :8188
```

**输出示例：**

```
# 8188 端口 ✅
TCP    0.0.0.0:8188     0.0.0.0:0     LISTENING    8208

# 8000 端口 ❌
TCP    127.0.0.1:8000   0.0.0.0:0     LISTENING    13304
```

#### 解读

| 监听地址 | 含义 |
|---------|------|
| `0.0.0.0:PORT` | 绑定所有网络接口，**外部可以访问** ✅ |
| `127.0.0.1:PORT` | 仅绑定本机回环地址，**外部无法访问** ❌ |

### 步骤 2：确认进程身份

```powershell
# 找到 PID 对应的程序
tasklist | findstr <PID>
```

```powershell
# 查看完整命令行参数
wmic process where "processid=<PID>" get commandline
```

**关键发现**：桌面版 Electron 启动命令行中包含 `--listen 127.0.0.1 --port 8000`。

### 步骤 3：检查防火墙规则

```powershell
# 搜索与 8000 和 8188 相关的防火墙规则
netsh advfirewall firewall show rule name=all dir=in | findstr /i "8000 8188 comfy"
```

```powershell
# 导出全部入站规则进行详细对比
netsh advfirewall firewall show rule name=all dir=in verbose | Out-File desktop\firewall_rules.txt
```

### 步骤 4：查看启动日志

ComfyUI 的日志文件位于：

```
%USERPROFILE%\Documents\ComfyUI\user\comfyui_<端口>.log
```

搜索日志中的关键行：

```
To see the GUI go to: http://127.0.0.1:8000
```

这会确认实际绑定的地址。

---

## 根因分析

### 直接原因

桌面版 ComfyUI（Electron）在启动后端 Python 进程时，**硬编码了 `--listen 127.0.0.1`**：

```bash
python.exe main.py ^
  --user-directory C:\Users\...\ComfyUI\user ^
  --listen 127.0.0.1   # ← 这里强制绑定了本机地址
  --port 8000
  --enable-manager
  ...
```

### 根本原因分析

1. **Electron 桌面版的行为**：官方桌面版为安全考虑，默认只监听 `127.0.0.1`，防止被局域网其他设备直接访问。
2. **秋叶整合版的行为**：启动脚本中加入了 `--listen 0.0.0.0`，所以开箱即支持外部访问。
3. **设计意图**：桌面版面向单机用户，监听 `127.0.0.1` 减少攻击面；服务器版才监听 `0.0.0.0`。
4. **Tailscale 的工作原理**：Tailscale 创建的是虚拟网络接口，但应用绑定 `127.0.0.1` 时，操作系统**不会**将外部（包括虚拟网卡）来的流量路由到 `127.0.0.1`。

### 为什么防火墙不够

即使添加了防火墙规则允许 8000 端口，但如果应用绑定了 `127.0.0.1`，外部流量**根本到不了应用**——问题在网络协议栈的更底层，防火墙拦不到这一步。

---

## 修复方案

由于 Electron 桌面版的启动参数在打包后不易修改，最安全的方案是使用 **Windows 端口转发（portproxy）**。

### 方案一：端口转发（推荐）

```powershell
# 以管理员身份运行 PowerShell

# Step 1: 添加防火墙规则（放行 8000 端口入站）
netsh advfirewall firewall add rule name="ComfyUI Desktop 8000" dir=in action=allow protocol=tcp localport=8000

# Step 2: 添加端口转发（0.0.0.0:8000 → 127.0.0.1:8000）
netsh interface portproxy add v4tov4 listenaddress=0.0.0.0 listenport=8000 connectaddress=127.0.0.1 connectport=8000

# Step 3: 验证
netsh interface portproxy show all
```

**验证输出：**

```
侦听 ipv4:                 连接到 ipv4:
地址            端口        地址            端口
--------------- ----------  --------------- ----------
0.0.0.0         8000        127.0.0.1       8000
```

此时再用 `netstat` 确认：

```powershell
netstat -ano | findstr :8000 | findstr LISTEN
```

```
TCP    0.0.0.0:8000     0.0.0.0:0     LISTENING    4212    ← 端口转发监听
TCP    127.0.0.1:8000   0.0.0.0:0     LISTENING    4400    ← 原 ComfyUI 进程
```

### 方案二：修改启动参数（适用于非 Electron 版本）

对于标准版 ComfyUI（秋叶整合版、手动安装版），直接在启动脚本中添加：

```bash
python main.py --listen 0.0.0.0 --port 8188
```

### 方案三：反向代理（适用于多实例管理）

使用 Nginx 反向代理统一管理多个 ComfyUI 实例：

```nginx
server {
    listen 8888;
    
    location /comfyui-8188/ {
        proxy_pass http://127.0.0.1:8188/;
        proxy_http_version 1.1;
        proxy_set_header Upgrade $http_upgrade;
        proxy_set_header Connection "upgrade";
    }
    
    location /comfyui-8000/ {
        proxy_pass http://127.0.0.1:8000/;
        proxy_http_version 1.1;
        proxy_set_header Upgrade $http_upgrade;
        proxy_set_header Connection "upgrade";
    }
}
```

---

## 验证方法

### 本机验证

```powershell
# 确认有两个监听
netstat -ano | findstr :8000 | findstr LISTEN

# 查看端口转发规则
netsh interface portproxy show all

# 测试 HTTP 响应
curl http://127.0.0.1:8000
```

### 远程验证

在手机或另一台电脑上：

```
# 通过 Tailscale IP 访问
http://<电脑TailscaleIP>:8000
```

或者用 Python 脚本验证（参见 `utils/test_server.py`）：

```bash
python utils/test_server.py --target 100.106.211.116 --ports 8188 8000
```

---

## 常见场景

### 场景 1：重启电脑后失效

portproxy 规则是**内存中的配置**，重启后丢失。需要重新执行：

```powershell
netsh interface portproxy add v4tov4 listenaddress=0.0.0.0 listenport=8000 connectaddress=127.0.0.1 connectport=8000
```

> 🔧 **自动化建议**：创建一个自启动脚本，或使用 Windows 任务计划程序在开机时自动执行。

### 场景 2：防火墙规则也丢失了

防火墙规则通常持久保存，但如果使用第三方安全软件清理过，也需要重新添加：

```powershell
netsh advfirewall firewall add rule name="ComfyUI Desktop 8000" dir=in action=allow protocol=tcp localport=8000
```

### 场景 3：端口被占用

```powershell
# 查找占用端口的进程
netstat -ano | findstr :8000

# 强制结束进程（替换 PID）
taskkill /F /PID <PID>
```

### 场景 4：Tailscale 连接问题

```powershell
# 检查 Tailscale 状态
tailscale status

# 检查是否直连（而非通过 DERP 中继）
tailscale status --peers

# 重启 Tailscale
tailscale down
tailscale up
```

---

## 清理方法

如果不再需要端口转发和防火墙规则：

```powershell
# 删除端口转发
netsh interface portproxy delete v4tov4 listenaddress=0.0.0.0 listenport=8000

# 删除防火墙规则
netsh advfirewall firewall delete rule name="ComfyUI Desktop 8000"

# 验证清理
netsh interface portproxy show all
```

---

## 参考

- [netsh interface portproxy 文档](https://learn.microsoft.com/en-us/windows-server/networking/technologies/netsh/netsh-interface-portproxy)
- [ComfyUI CLI Arguments](https://github.com/comfyanonymous/ComfyUI)
- [Tailscale Security Documentation](https://tailscale.com/security)
