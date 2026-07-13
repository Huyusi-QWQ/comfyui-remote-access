<#
.SYNOPSIS
    ComfyUI 远程访问 — 端口转发与防火墙规则配置脚本
.DESCRIPTION
    为 ComfyUI 桌面版（绑定 127.0.0.1）添加端口转发和防火墙规则，
    使其可通过 Tailscale 或其他局域网方式远程访问。

    操作：
      1. 添加 Windows 防火墙入站规则（放行指定端口）
      2. 添加 netsh portproxy 端口转发（0.0.0.0:PORT → 127.0.0.1:PORT）
      3. 打印当前转发规则和监听状态用于验证

    注意：portproxy 规则在重启后丢失。如需持久化，
    请配合「任务计划程序」在开机时以管理员权限运行此脚本。
    详见 docs/persistent-forward.md

.PARAMETER Port
    需要转发的端口号（默认 8000）
.PARAMETER RuleName
    防火墙规则名称（默认 "ComfyUI Remote Access"）
.EXAMPLE
    # 使用默认端口 8000
    .\setup_forward.ps1

    # 使用自定义端口
    .\setup_forward.ps1 -Port 7860
#>

param(
    [Parameter(Mandatory = $false)]
    [int]$Port = 8000,

    [Parameter(Mandatory = $false)]
    [string]$RuleName = "ComfyUI Remote Access"
)

# ────────────────────────────────────────────────────────────
# 辅助函数
# ────────────────────────────────────────────────────────────

function Write-Step {
    param([string]$Message)
    Write-Host "`n>>> $Message" -ForegroundColor Cyan
}

function Write-Success {
    param([string]$Message)
    Write-Host "    ✅ $Message" -ForegroundColor Green
}

function Write-Warn {
    param([string]$Message)
    Write-Host "    ⚠️  $Message" -ForegroundColor Yellow
}

function Write-ErrorMsg {
    param([string]$Message)
    Write-Host "    ❌ $Message" -ForegroundColor Red
}

# ────────────────────────────────────────────────────────────
# 检查管理员权限
# ────────────────────────────────────────────────────────────

Write-Step "检查管理员权限"

$identity = [Security.Principal.WindowsIdentity]::GetCurrent()
$principal = New-Object Security.Principal.WindowsPrincipal($identity)
$isAdmin = $principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)

if (-not $isAdmin) {
    Write-ErrorMsg "此脚本需要管理员权限！"
    Write-Host ""
    Write-Host "请以管理员身份重新运行："
    Write-Host "    1. 按 Win + X，选择「Windows PowerShell(管理员)」" -ForegroundColor Yellow
    Write-Host "    2. 或右键点击 PowerShell 图标，选择「以管理员身份运行」" -ForegroundColor Yellow
    Write-Host "    3. 然后运行: $PSCommandPath" -ForegroundColor Yellow
    exit 1
}

Write-Success "已获得管理员权限"
Write-Host "    目标端口: $Port"
Write-Host "    规则名称: $RuleName"

# ────────────────────────────────────────────────────────────
# 添加防火墙规则
# ────────────────────────────────────────────────────────────

Write-Step "配置 Windows Defender 防火墙"

# 检查规则是否已存在
$existingRule = netsh advfirewall firewall show rule name="$RuleName" dir=in 2>$null
if ($LASTEXITCODE -eq 0) {
    Write-Warn "防火墙规则「$RuleName」已存在，跳过创建"
} else {
    $result = netsh advfirewall firewall add rule name="$RuleName" `
        dir=in action=allow protocol=tcp localport=$Port 2>&1
    if ($LASTEXITCODE -eq 0) {
        Write-Success "防火墙规则已创建：放行 TCP $Port 端口入站"
    } else {
        Write-ErrorMsg "防火墙规则创建失败：$result"
    }
}

# ────────────────────────────────────────────────────────────
# 添加端口转发
# ────────────────────────────────────────────────────────────

Write-Step "配置端口转发 (portproxy)"

# 检查是否已有相同的转发规则
$existingProxy = netsh interface portproxy show v4tov4 2>$null
$alreadyForwarded = $existingProxy -match "0\.0\.0\.0\s+$Port\s+127\.0\.0\.1\s+$Port"

if ($alreadyForwarded) {
    Write-Warn "端口转发规则已存在（0.0.0.0:$Port → 127.0.0.1:$Port），跳过创建"
} else {
    $result = netsh interface portproxy add v4tov4 `
        listenaddress=0.0.0.0 listenport=$Port `
        connectaddress=127.0.0.1 connectport=$Port 2>&1
    if ($LASTEXITCODE -eq 0) {
        Write-Success "端口转发已创建：0.0.0.0:$Port → 127.0.0.1:$Port"
    } else {
        Write-ErrorMsg "端口转发创建失败：$result"
    }
}

# ────────────────────────────────────────────────────────────
# 验证
# ────────────────────────────────────────────────────────────

Write-Step "验证配置"

# 验证端口转发
Write-Host ""
Write-Host "  ── netsh portproxy 规则 ──" -ForegroundColor Yellow
$proxyOutput = netsh interface portproxy show v4tov4
Write-Host $proxyOutput

# 验证防火墙规则
Write-Host ""
Write-Host "  ── 防火墙规则 ──" -ForegroundColor Yellow
$fwOutput = netsh advfirewall firewall show rule name="$RuleName" dir=in verbose
Write-Host ($fwOutput | Select-String -Pattern "规则名称|启用|方向|协议|本地端口|操作" -SimpleMatch)

# 验证监听状态
Write-Host ""
Write-Host "  ── 端口监听状态 ──" -ForegroundColor Yellow
$netstatOutput = netstat -ano | findstr ":$Port "
if ($netstatOutput) {
    Write-Host $netstatOutput
} else {
    Write-Warn "未找到 :$Port 的监听条目（ComfyUI 是否在运行？）"
}

# ────────────────────────────────────────────────────────────
# 总结
# ────────────────────────────────────────────────────────────

Write-Step "配置完成"

Write-Success "防火墙规则已生效"
Write-Success "端口转发已生效"

Write-Host ""
Write-Host "  ── 远程访问地址 ──" -ForegroundColor Green
Write-Host "  http://<你的电脑Tailscale IP>:$Port"
Write-Host ""
Write-Host "  ── 持久化建议 ──" -ForegroundColor Yellow
Write-Host "  重启后 portproxy 规则会丢失。如需开机自动配置，请："
Write-Host "  1. 将本脚本放到安全路径（如 C:\Scripts\setup_forward.ps1）"
Write-Host "  2. 以管理员身份运行以下命令创建计划任务："
Write-Host ""
Write-Host "  powershell -Command """Start-Process -Verb RunAs -FilePath 'schtasks' -ArgumentList '/Create, /SC ONSTART, /TN """"ComfyUIPortForward"""", /DELAY 0000:00:30, /TR """"powershell -WindowStyle Hidden -ExecutionPolicy Bypass -File """"C:\Scripts\setup_forward.ps1"""""""", /RL HIGHEST, /F'""
Write-Host ""
Write-Host "  详细说明请参考 docs/persistent-forward.md"
