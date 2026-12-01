<#
  Onyx one-command installer for Windows 10/11.

  In PowerShell, from the Onyx folder:
      powershell -ExecutionPolicy Bypass -File setup.ps1

  Options:
      -Autostart     start Onyx when you sign in to Windows
      -Vision        also download the screen-reading model (about 3 GB)
      -Model NAME    a different brain model (default qwen2.5:3b; qwen2.5:7b is smarter)
      -NoOllama -NoModels -NoVoices -NoShortcuts   skip those steps
  Safe to run again: finished steps are skipped.
#>
param(
    [switch]$Autostart, [switch]$Vision, [string]$Model = "qwen2.5:3b",
    [switch]$NoOllama, [switch]$NoModels, [switch]$NoVoices, [switch]$NoShortcuts
)
$ErrorActionPreference = "Stop"
Set-Location -LiteralPath $PSScriptRoot
function Step($m) { Write-Host "`n== $m" -ForegroundColor Cyan }
function Ok($m)   { Write-Host "   ok  $m" -ForegroundColor Green }
function Warn($m) { Write-Host "   !   $m" -ForegroundColor Yellow }

Step "1/7 Python 3.10 or newer"
$py = $null
foreach ($cand in @("py -3.12", "py -3.11", "py -3.10", "python")) {
    $out = cmd /c "$cand --version 2>&1"
    if ($LASTEXITCODE -eq 0 -and $out -match "Python 3\.(\d+)" -and [int]$Matches[1] -ge 10) { $py = $cand; break }
}
if (-not $py) {
    Warn "Python not found: installing Python 3.12 with winget"
    winget install -e --id Python.Python.3.12 --scope user --accept-package-agreements --accept-source-agreements
    $py = "py -3.12"
}
Ok "using $py"

Step "2/7 Onyx's own Python environment (.venv) and packages"
if (-not (Test-Path ".venv\Scripts\python.exe")) {
    cmd /c "$py -m venv .venv"
    if ($LASTEXITCODE -ne 0) { throw "Could not create .venv" }
}
$vpy = Join-Path $PSScriptRoot ".venv\Scripts\python.exe"
& $vpy -m pip install --upgrade pip --quiet
& $vpy -m pip install -r requirements.txt
if ($LASTEXITCODE -ne 0) { throw "Installing packages failed (see the error above; check your internet)" }
Ok "packages installed"
# NVIDIA GPU: the CUDA libraries Whisper needs (cuBLAS 12, cuDNN 9). Without them speech runs on the CPU.
if (Get-Command nvidia-smi -ErrorAction SilentlyContinue) {
    & $vpy -m pip install "nvidia-cublas-cu12" "nvidia-cudnn-cu12==9.*"
    if ($LASTEXITCODE -ne 0) { Warn "couldn't install the CUDA libraries; speech will use the CPU" } else { Ok "CUDA libraries for the GPU" }
}

Step "3/7 Ollama (runs the AI models on your PC)"
if ($NoOllama) { Warn "skipped" } else {
    if (-not (Get-Command ollama -ErrorAction SilentlyContinue)) {
        winget install -e --id Ollama.Ollama --accept-package-agreements --accept-source-agreements
        $env:Path += ";$env:LOCALAPPDATA\Programs\Ollama"
    }
    if (Get-Command ollama -ErrorAction SilentlyContinue) { Ok "Ollama installed" } else { Warn "Ollama not found: install it from ollama.com" }
    # A laptop GPU with 4-6 GB: let the brain use less GPU memory so it stays entirely on the GPU.
    $vram = 0
    if (Get-Command nvidia-smi -ErrorAction SilentlyContinue) {
        $mem = (nvidia-smi --query-gpu=memory.total --format=csv,noheader,nounits 2>$null | Select-Object -First 1)
        if ($mem) { $vram = [int]$mem / 1024 }
    }
    if ($vram -gt 0 -and $vram -lt 8) {
        foreach ($kv in @(@("OLLAMA_FLASH_ATTENTION", "1"), @("OLLAMA_KV_CACHE_TYPE", "q8_0"))) {
            if (-not [Environment]::GetEnvironmentVariable($kv[0], "User")) {
                [Environment]::SetEnvironmentVariable($kv[0], $kv[1], "User")
            }
        }
        Ok ("{0:N0} GB GPU: Ollama set to use less GPU memory (restart Ollama from the tray once)" -f $vram)
    }
}

Step "4/7 AI models"
if ($NoOllama -or $NoModels) { Warn "skipped" } else {
    $models = @($Model, "paraphrase-multilingual")
    if ($Vision) { $models += "qwen2.5vl:3b" }
    foreach ($m in $models) {
        ollama pull $m
        if ($LASTEXITCODE -ne 0) { Warn "couldn't download $m (is Ollama running?)" } else { Ok $m }
    }
}

Step "5/7 Offline voices (used when there's no internet)"
if ($NoVoices) { Warn "skipped" } else {
    & $vpy -m piper.download_voices --download-dir models\piper en_US-lessac-medium hi_IN-rohan-medium
    if ($LASTEXITCODE -ne 0) { Warn "couldn't download the offline voices; Windows' own voices will be used" } else { Ok "voices in models\piper" }
}

Step "6/7 Settings file and shortcuts"
if (-not (Test-Path ".env")) { Copy-Item ".env.example" ".env"; Ok "created .env (add API keys there for Claude/ChatGPT/Gemini)" } else { Ok ".env already exists" }
if ($NoShortcuts) { Warn "shortcuts skipped" } else {
    $pyw = Join-Path $PSScriptRoot ".venv\Scripts\pythonw.exe"
    $shell = New-Object -ComObject WScript.Shell
    foreach ($dir in @([Environment]::GetFolderPath("Programs"), [Environment]::GetFolderPath("Desktop"))) {
        $lnk = $shell.CreateShortcut((Join-Path $dir "Onyx.lnk"))
        $lnk.TargetPath = $pyw
        $lnk.Arguments = "`"$(Join-Path $PSScriptRoot 'main.py')`""
        $lnk.WorkingDirectory = $PSScriptRoot
        $lnk.Description = "Onyx voice assistant"
        $lnk.Save()
        $fix = $shell.CreateShortcut((Join-Path $dir "Fix Onyx.lnk"))
        $fix.TargetPath = $vpy
        $fix.Arguments = "`"$(Join-Path $PSScriptRoot 'main.py')`" --doctor"
        $fix.WorkingDirectory = $PSScriptRoot
        $fix.Description = "Find and fix Onyx problems"
        $fix.Save()
    }
    $desk = [Environment]::GetFolderPath("Desktop")
    Set-Content -Path (Join-Path $desk "Onyx Dashboard.url") -Value "[InternetShortcut]`r`nURL=http://127.0.0.1:8765/" -Encoding ASCII
    Ok "Onyx, Fix Onyx and Onyx Dashboard shortcuts on the Desktop and in the Start Menu"
}
if ($Autostart) { & $vpy -c "from desktop import autostart; autostart.enable()"; Ok "Onyx will start with Windows" }

Step "7/7 Check"
& $vpy main.py --check
if ($LASTEXITCODE -ne 0) { Warn "some checks failed: see above and the Troubleshooting section in README.md" }

Write-Host "`nDone. Start Onyx from the Desktop shortcut, or run Onyx.cmd to see its console." -ForegroundColor Green
Write-Host "If it doesn't respond, double-click 'Fix Onyx' on the Desktop." -ForegroundColor Green
Write-Host "Say: 'Onyx, open Notepad'" -ForegroundColor Green
