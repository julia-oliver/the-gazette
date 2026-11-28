# ──────────────────────────────────────────────────────────────
#  The Gazette — instalação no Windows (rode uma vez: instalar.cmd)
# ──────────────────────────────────────────────────────────────
$ErrorActionPreference = "Continue"
$Repo  = Split-Path -Parent $PSScriptRoot
$Dados = Join-Path $env:LOCALAPPDATA "TheGazette"
New-Item -ItemType Directory -Force -Path $Dados | Out-Null

function Passo([string]$m) { Write-Host ""; Write-Host "==> $m" -ForegroundColor Cyan }
function Falhar([string]$m) {
    Write-Host ""; Write-Host "ERRO: $m" -ForegroundColor Red
    Read-Host "Pressione Enter para sair" | Out-Null
    exit 1
}

Write-Host "The Gazette — instalação" -ForegroundColor Yellow

# 1. Python e Git
Passo "Procurando Python e Git"
$pyCmd = $null
foreach ($c in @(@("py", "-3"), @("python"))) {
    $exe = $c[0]; $extra = @($c | Select-Object -Skip 1)
    if (Get-Command $exe -ErrorAction SilentlyContinue) {
        $ver = & $exe @extra --version 2>&1
        if ($LASTEXITCODE -eq 0 -and "$ver" -match "Python 3\.(\d+)") {
            if ([int]$Matches[1] -ge 10) { $pyCmd = $c; Write-Host "  $ver"; break }
        }
    }
}
if (-not $pyCmd) { Falhar "Python 3.10+ não encontrado. Instale com:  winget install Python.Python.3.12  e rode de novo." }
if (-not (Get-Command git -ErrorAction SilentlyContinue)) { Falhar "Git não encontrado. Instale com:  winget install Git.Git  e rode de novo." }
Write-Host "  $(git --version)"

# 2. Ambiente Python
Passo "Instalando as dependências (pode levar alguns minutos)"
$venvPy = Join-Path $Repo ".venv\Scripts\python.exe"
if (-not (Test-Path $venvPy)) {
    $exe = $pyCmd[0]; $extra = @($pyCmd | Select-Object -Skip 1)
    & $exe @extra -m venv (Join-Path $Repo ".venv")
    if ($LASTEXITCODE -ne 0) { Falhar "não consegui criar o ambiente Python (.venv)." }
}
& $venvPy -m pip install -q --disable-pip-version-check --upgrade pip
& $venvPy -m pip install -q --disable-pip-version-check -r (Join-Path $Repo "requirements.txt")
if ($LASTEXITCODE -ne 0) { Falhar "falha ao instalar as dependências." }
& $venvPy -m playwright install chromium
if ($LASTEXITCODE -ne 0) { Falhar "falha ao instalar o navegador usado para desenhar a capa." }

# 3. Gist secreto
Passo "Configurando o gist secreto"
$cfgArq = Join-Path $Dados "config.json"
$cfg = $null
if (Test-Path $cfgArq) { $cfg = Get-Content $cfgArq -Raw -Encoding UTF8 | ConvertFrom-Json }
if (-not $cfg -or -not $cfg.gist_id) {
    Write-Host "  Crie um gist SECRETO em https://gist.github.com (qualquer arquivo, ex.: edicao.txt)"
    Write-Host "  e cole aqui o link dele (ex.: https://gist.github.com/julia-oliver/abc123...)."
    $link = Read-Host "  Link do gist"
    if ($link -notmatch "gist\.github\.com/([^/\s]+)/([0-9a-f]{20,})") { Falhar "link de gist não reconhecido." }
    $cfg = [pscustomobject]@{ usuario = $Matches[1]; gist_id = $Matches[2] }
    $cfg | ConvertTo-Json | Set-Content -Path $cfgArq -Encoding UTF8
}
$urlBase = "https://gist.githubusercontent.com/$($cfg.usuario)/$($cfg.gist_id)/raw"
Write-Host "  Endereço da edição: $urlBase"

# 4. Primeira edição
Passo "Gerando e publicando a primeira edição"
Write-Host "  Se o Git pedir login no GitHub, entre com a sua conta (só desta vez)."
& powershell.exe -NoProfile -ExecutionPolicy Bypass -File (Join-Path $PSScriptRoot "gerar.ps1") -Forcar
if ($LASTEXITCODE -ne 0) { Falhar "a primeira edição falhou. Veja o log em $Dados\gazette.log" }

# 5. Tarefa agendada
Passo "Agendando a edição diária (5h, e ao entrar no Windows se a das 5h não rodou)"
$gerar = Join-Path $PSScriptRoot "gerar.ps1"
$acao = New-ScheduledTaskAction -Execute "powershell.exe" `
    -Argument "-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File `"$gerar`""
$gatilhos = @(
    (New-ScheduledTaskTrigger -Daily -At "05:00"),
    (New-ScheduledTaskTrigger -AtLogOn -User "$env:USERDOMAIN\$env:USERNAME")
)
$ajustes = New-ScheduledTaskSettingsSet -StartWhenAvailable -WakeToRun -AllowStartIfOnBatteries `
    -DontStopIfGoingOnBatteries -ExecutionTimeLimit (New-TimeSpan -Minutes 30) -MultipleInstances IgnoreNew
Register-ScheduledTask -TaskName "The Gazette" -Action $acao -Trigger $gatilhos -Settings $ajustes `
    -Description "Gera e publica a edição diária do The Gazette" -Force | Out-Null
if (-not (Get-ScheduledTask -TaskName "The Gazette" -ErrorAction SilentlyContinue)) { Falhar "não consegui criar a tarefa agendada." }
Write-Host "  Tarefa 'The Gazette' criada."

# 6. Plugin do Kindle já configurado
Passo "Preparando o plugin do Kindle"
$origem  = Join-Path $Repo "kindle\koreader\plugins\jornal.koplugin"
$destino = Join-Path $Dados "kindle\jornal.koplugin"
if (Test-Path $destino) { Remove-Item $destino -Recurse -Force }
New-Item -ItemType Directory -Force -Path (Split-Path $destino) | Out-Null
Copy-Item $origem -Destination $destino -Recurse
$luaArq = Join-Path $destino "config.lua"
$lua = [IO.File]::ReadAllText($luaArq) -replace 'url_base = "[^"]*"', "url_base = `"$urlBase`""
[IO.File]::WriteAllText($luaArq, $lua, (New-Object Text.UTF8Encoding $false))   # sem BOM (o Lua não aceita)

Write-Host ""
Write-Host "Pronto!" -ForegroundColor Green
Write-Host "Copie a pasta que vai abrir agora (jornal.koplugin) para koreader\plugins\ no Kindle"
Write-Host "e reinicie o KOReader."
Write-Host "Log das edições: $Dados\gazette.log"
Start-Process explorer.exe (Split-Path $destino)
Read-Host "Pressione Enter para fechar" | Out-Null
