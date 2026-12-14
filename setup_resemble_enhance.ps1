# W-Cut — Optional Resemble Enhance Installer (Windows + NVIDIA CUDA GPU)
# ติดตั้ง Resemble Enhance (AI Denoiser + Neural Vocal Enhancer) บนเครื่อง
# เหมาะสำหรับเครื่องที่มีการ์ดจอ NVIDIA (เช่น RTX 4060 Ti 8GB)
# วิธีใช้: คลิกขวา > Run with PowerShell หรือรันใน PowerShell:
#   powershell -ExecutionPolicy Bypass -File .\setup_resemble_enhance.ps1

$ErrorActionPreference = "Stop"

Write-Host "=== W-Cut: Resemble Enhance Setup ===" -ForegroundColor Cyan

# 1. Check Python
python --version
if ($LASTEXITCODE -ne 0) {
    Write-Error "ไม่พบ Python กรุณาติดตั้ง Python 3.10 - 3.12 ก่อน"
    exit 1
}

# 2. Check NVIDIA GPU
Write-Host "`n[1/4] ตรวจสอบการ์ดจอ NVIDIA..." -ForegroundColor Yellow
nvidia-smi --query-gpu=name,memory.total --format=csv,noheader

# 3. Create isolated venv (.venv_resemble) so it never conflicts with other projects
$venvPath = Join-Path $PSScriptRoot ".venv_resemble"
if (-not (Test-Path $venvPath)) {
    Write-Host "`n[2/4] สร้าง virtual environment ที่ $venvPath ..." -ForegroundColor Yellow
    python -m venv $venvPath
}

$py = Join-Path $venvPath "Scripts\python.exe"
$pip = Join-Path $venvPath "Scripts\pip.exe"

Write-Host "`n[3/4] ติดตั้ง PyTorch (CUDA 12.4)..." -ForegroundColor Yellow
& $py -m pip install --upgrade pip
& $pip install torch torchaudio --index-url https://download.pytorch.org/whl/cu124

Write-Host "`n[4/4] ติดตั้ง Resemble Enhance (no-deepspeed mode สำหรับ Windows)..." -ForegroundColor Yellow
# On Windows, deepspeed wheel often fails to compile; install core deps + resemble-enhance without deepspeed
& $pip install gradio librosa numpy scipy soundfile tqdm rich omegaconf einops cell-geometries pandas tabulate matplotlib
& $pip install resemble-enhance --no-deps

Write-Host "`n=== ติดตั้งเสร็จเรียบร้อย! ===" -ForegroundColor Green
Write-Host "วิธีรันผ่านโฟลเดอร์ (CLI):" -ForegroundColor Cyan
Write-Host "  .\.venv_resemble\Scripts\resemble-enhance.exe .\in_audio .\out_audio --device cuda"
Write-Host ""
Write-Host "วิธีเปิดหน้าเว็บ Gradio (ลากวางไฟล์แล้วแต่งเสียง):" -ForegroundColor Cyan
Write-Host "  .\.venv_resemble\Scripts\python.exe -m resemble_enhance.app"
