# 持久化端口转发方案

> 让 ComfyUI 端口转发规则在每次开机后自动生效，无需手动操作。

---

## 问题

`netsh interface portproxy` 创建的端口转发规则存储在**内存**中，**重启电脑后自动丢失**。每次开机都需要重新执行：

```powershell
netsh interface portproxy add v4tov4 listenaddress=0.0.0.0 listenport=8000 connectaddress=127.0.0.1 connectport=8000
```

## 解决方案

使用 **Windows 任务计划程序（Task Scheduler）**，在系统启动后自动运行配置脚本。

---

## 方案一：PowerShell 脚本（推荐）

### 1. 部署脚本

将 [`scripts/setup_forward.ps1`](../scripts/setup_forward.ps1) 复制到一个安全的、不会误删的位置，例如：

```
C:\Scripts\ComfyUI\setup_forward.ps1
```

脚本内容概述：

| 步骤 | 操作 | 说明 |
|------|------|------|
| 1 | 检查管理员权限 | 非管理员直接退出并提示 |
| 2 | 添加防火墙规则 | `netsh advfirewall firewall add rule ...`（幂等，已存在则跳过） |
| 3 | 添加端口转发 | `netsh interface portproxy add v4tov4 ...`（幂等） |
| 4 | 打印验证信息 | 显示当前转发规则、防火墙规则、端口监听状态 |

### 2. 创建计划任务

在**管理员 PowerShell** 中执行以下命令：

```powershell
# 注册开机自启任务
schtasks /Create `
    /SC ONSTART `
    /TN "ComfyUIPortForward" `
    /TR "powershell -WindowStyle Hidden -ExecutionPolicy Bypass -File ""C:\Scripts\ComfyUI\setup_forward.ps1""" `
    /RL HIGHEST `
    /DELAY 0000:00:30 `
    /F
```

**参数说明：**

| 参数 | 含义 |
|------|------|
| `/SC ONSTART` | 系统启动时触发 |
| `/TN "ComfyUIPortForward"` | 任务名称（可自定义） |
| `/TR "..."` | 要运行的命令 |
| `/RL HIGHEST` | 以最高权限运行（即管理员） |
| `/DELAY 0000:00:30` | 延迟 30 秒执行，等待网络和服务就绪 |
| `/F` | 强制覆盖已存在的同名任务 |

### 3. 手动测试

```powershell
# 立即运行一次（不需重启）
schtasks /Run /TN "ComfyUIPortForward"

# 查看运行历史
schtasks /Query /TN "ComfyUIPortForward" /V
```

### 4. 验证结果

启动后等待 30 秒以上，检查：

```powershell
# 查看端口转发规则
netsh interface portproxy show all

# 预期输出：
# 侦听 ipv4:                 连接到 ipv4:
# 地址            端口        地址            端口
# --------------- ----------  --------------- ----------
# 0.0.0.0         8000        127.0.0.1       8000
```

```powershell
# 查看端口监听
netstat -ano | findstr :8000 | findstr LISTEN

# 预期输出（应有两行）：
# TCP    0.0.0.0:8000     0.0.0.0:0     LISTENING    <PID>     ← 端口转发
# TCP    127.0.0.1:8000   0.0.0.0:0     LISTENING    <PID>     ← ComfyUI
```

---

## 方案二：单行命令任务（轻量）

如果不想部署脚本文件，可以直接将 portproxy 命令本身设为计划任务：

```powershell
schtasks /Create `
    /SC ONSTART `
    /TN "ComfyUIPortProxy" `
    /TR "powershell -WindowStyle Hidden -Command ""netsh interface portproxy add v4tov4 listenaddress=0.0.0.0 listenport=8000 connectaddress=127.0.0.1 connectport=8000""" `
    /RL HIGHEST `
    /DELAY 0000:00:30 `
    /F
```

> ⚠️ 此方案仅添加端口转发，**不包含防火墙规则**。如果防火墙规则也丢失了（如重装系统或用安全软件清理过），需要手动添加：
> ```powershell
> netsh advfirewall firewall add rule name="ComfyUI Remote Access" dir=in action=allow protocol=tcp localport=8000
> ```

---

## 管理任务

```powershell
# 查看任务状态
schtasks /Query /TN "ComfyUIPortForward" /V

# 手动运行
schtasks /Run /TN "ComfyUIPortForward"

# 停止运行中的任务
schtasks /End /TN "ComfyUIPortForward"

# 删除任务
schtasks /Delete /TN "ComfyUIPortForward" /F

# 禁用（不删除）
schtasks /Change /TN "ComfyUIPortForward" /DISABLE

# 启用
schtasks /Change /TN "ComfyUIPortForward" /ENABLE
```

---

## 排障

### 重启后仍不生效

| 可能原因 | 解决方法 |
|---------|---------|
| 任务未正确运行 | `schtasks /Query /TN "ComfyUIPortForward" /V` 查看"上次运行时间"和"运行结果" |
| 脚本路径不对 | 检查 `/TR` 中的路径是否存在，**不要使用带空格的路径** |
| 权限不足 | 确认任务设置了 `/RL HIGHEST` |
| 执行策略限制 | 脚本开头已加 `-ExecutionPolicy Bypass`，确认命令中包含此参数 |
| 端口被占用 | `netstat -ano | findstr :8000` 查看是哪个进程占用了端口 |

### 查看任务历史日志

```powershell
# 在事件查看器中查看
# Windows 日志 → Microsoft → Windows → TaskScheduler → Operational
```

或直接在 PowerShell 中查询：

```powershell
Get-WinEvent -LogName "Microsoft-Windows-TaskScheduler/Operational" |
    Where-Object { $_.ProviderId -eq "{MSFT_TaskScheduler}" } |
    Select-Object TimeCreated, LevelDisplayName, Message -First 20
```

---

## 一键配置（全自动）

以下命令将**一次性完成**脚本部署 + 计划任务注册（在管理员 PowerShell 中运行，将端口号替换为你的实际端口）：

```powershell
# 参数
$Port = 8000
$TaskName = "ComfyUIPortForward"
$ScriptDir = "C:\Scripts\ComfyUI"

# 创建目录
New-Item -ItemType Directory -Path $ScriptDir -Force | Out-Null

# 复制脚本（从当前目录或 GitHub 仓库）
Copy-Item ".\scripts\setup_forward.ps1" "$ScriptDir\setup_forward.ps1" -Force

# 注册计划任务
schtasks /Create /SC ONSTART /TN $TaskName `
    /TR "powershell -WindowStyle Hidden -ExecutionPolicy Bypass -File ""$ScriptDir\setup_forward.ps1""" `
    /RL HIGHEST /DELAY 0000:00:30 /F

Write-Host "✅ 配置完成！重启后 30 秒自动生效。" -ForegroundColor Green
```

---

## 相关资源

- [`scripts/setup_forward.ps1`](../scripts/setup_forward.ps1) — 自动配置脚本
- [`docs/troubleshooting.md`](troubleshooting.md) — 详细排障指南
- [Microsoft Docs: schtasks](https://learn.microsoft.com/en-us/windows-server/administration/windows-commands/schtasks)
- [Microsoft Docs: netsh interface portproxy](https://learn.microsoft.com/en-us/windows-server/networking/technologies/netsh/netsh-interface-portproxy)
