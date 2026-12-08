# ============================================================
#  把手势关键点识别 Demo 发布到自己的 GitHub 仓库（一次性脚本）
#
#  用法（在仓库根目录执行，或直接写全路径）：
#    powershell -ExecutionPolicy Bypass -File tools\publish.ps1 -RepoUrl https://github.com/你的用户名/hand-keypoint-demo.git
#
#  做的事：把远端 origin 指向你新建的空仓库，然后把 main 推上去。
#  第一次推送时 Git 凭据管理器会弹浏览器让你登录 GitHub，登录后自动记住。
#  如果仓库里已经有 origin，会先移除再重新加。
# ============================================================
param(
    [Parameter(Mandatory = $true)]
    [string]$RepoUrl,
    [string]$Branch = "main"
)

$ErrorActionPreference = "Stop"
$here = Split-Path -Parent $PSScriptRoot
Push-Location $here
try {
    if (-not (Test-Path ".git")) { throw "当前目录不是 git 仓库：$here" }

    if ($RepoUrl -notmatch '^https://github\.com/.+\.git$' -and $RepoUrl -notmatch '^git@github\.com:.+\.git$') {
        Write-Warning "URL 看起来不像 GitHub 仓库地址，确认一下：$RepoUrl"
    }

    $existing = git remote get-url origin 2>$null
    if ($LASTEXITCODE -eq 0 -and $existing) {
        Write-Host "已有 origin: $existing，先移除" -ForegroundColor DarkYellow
        git remote remove origin
    }
    git remote add origin $RepoUrl
    Write-Host "origin -> $RepoUrl" -ForegroundColor Green

    Write-Host "开始推送 $Branch ..." -ForegroundColor Cyan
    git push -u origin $Branch
    if ($LASTEXITCODE -ne 0) {
        Write-Host ""
        Write-Warning "推送失败。常见原因："
        Write-Host "  1) 仓库名或用户名写错，或者 GitHub 上还没建这个空仓库；"
        Write-Host "  2) 网络问题（可先试 ping github.com，或换手机热点）；"
        Write-Host "  3) 凭据失效：控制面板 → 凭据管理器 → Windows 凭据 → 删掉 git:https://github.com 后重试；"
        Write-Host "  4) 企业网络拦截：可改用 SSH（需先生成密钥并把公钥加到 GitHub）。"
        exit 1
    }

    Write-Host ""
    Write-Host "推送成功。" -ForegroundColor Green
    Write-Host "接下来开在线演示（约 1 分钟生效）："
    Write-Host "  GitHub 仓库页 → Settings → Pages → Source 选 Deploy from a branch → Branch 选 $Branch、目录 / (root) → Save"
    Write-Host "  地址形如：https://<你的用户名>.github.io/<仓库名>/"
}
finally {
    Pop-Location
}
