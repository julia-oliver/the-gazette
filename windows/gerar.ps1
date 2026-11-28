# ──────────────────────────────────────────────────────────────
#  The Gazette — gera a edição e publica no gist secreto
#  Rodado pela tarefa agendada "The Gazette" (todo dia às 5h e ao entrar no Windows).
#  Manual:  powershell -ExecutionPolicy Bypass -File windows\gerar.ps1 [-Forcar]
# ──────────────────────────────────────────────────────────────
param([switch]$Forcar)

$ErrorActionPreference = "Continue"
$Repo  = Split-Path -Parent $PSScriptRoot
$Dados = Join-Path $env:LOCALAPPDATA "TheGazette"
$Log   = Join-Path $Dados "gazette.log"
$Saida = Join-Path $Dados "out"
$Pub   = Join-Path $Dados "gist"
$Py    = Join-Path $Repo ".venv\Scripts\python.exe"
$Hoje  = Get-Date -Format "yyyy-MM-dd"

function Log([string]$m) {
    $linha = "{0:yyyy-MM-dd HH:mm:ss}  {1}" -f (Get-Date), $m
    Write-Host $linha
    Add-Content -Path $Log -Value $linha -Encoding UTF8
}

function Executar([string]$exe, [string[]]$argumentos, [string]$prefixo) {
    # roda um programa, manda a saída (inclusive stderr) para o log e devolve o código de saída
    & $exe @argumentos 2>&1 | ForEach-Object { Log ("$prefixo" + "$_") }
    return $LASTEXITCODE
}

New-Item -ItemType Directory -Force -Path $Dados | Out-Null
$cfgArq = Join-Path $Dados "config.json"
if (-not (Test-Path $cfgArq)) { Log "ERRO: rode windows\instalar.cmd primeiro."; exit 1 }
$Cfg = Get-Content $cfgArq -Raw -Encoding UTF8 | ConvertFrom-Json

# já publicou hoje?
$pubEdicao = Join-Path $Pub "edicao.txt"
if (-not $Forcar -and (Test-Path $pubEdicao) -and ((Get-Content $pubEdicao -Raw).Trim() -eq $Hoje)) {
    Log "Edição de $Hoje já publicada."
    exit 0
}

# espera a internet (o computador pode ter acabado de acordar)
$online = $false
for ($i = 0; $i -lt 20; $i++) {
    try {
        Invoke-WebRequest -Uri "https://substack.com" -Method Head -UseBasicParsing -TimeoutSec 10 | Out-Null
        $online = $true; break
    } catch {
        if ($_.Exception.Response) { $online = $true; break }   # respondeu, mesmo que com erro
        Start-Sleep -Seconds 15
    }
}
if (-not $online) { Log "ERRO: sem internet. Tento de novo na próxima execução."; exit 1 }

Log "Gerando a edição de $Hoje…"
Push-Location $Repo
$null = Executar "git" @("pull", "--ff-only", "-q") "git: "
$env:PYTHONUTF8 = "1"
$codigo = Executar $Py @("build.py", "--saida", $Saida) ""
Pop-Location
if ($codigo -ne 0) { Log "ERRO: a geração falhou (código $codigo)."; exit 1 }

# ── publicação no gist (um único commit, sem histórico, para não crescer) ──
if (-not (Test-Path (Join-Path $Pub ".git"))) {
    $codigo = Executar "git" @("clone", "-q", "https://gist.github.com/$($Cfg.gist_id).git", $Pub) "git: "
    if ($codigo -ne 0) { Log "ERRO: não consegui clonar o gist."; exit 1 }
}
Push-Location $Pub
$ramo = (git rev-parse --abbrev-ref HEAD).Trim()
git checkout -q --orphan publicacao 2>&1 | Out-Null
# a pasta passa a ter só os arquivos da edição; "git add -A" registra o resto como apagado
Get-ChildItem $Pub -Force | Where-Object { $_.Name -ne ".git" } | Remove-Item -Recurse -Force
foreach ($arq in @("latest.epub", "edicao.txt", "capa.png")) {
    Copy-Item (Join-Path $Saida $arq) -Destination $Pub -Force
}
git add -A 2>&1 | Out-Null
git -c user.name="The Gazette" -c user.email="gazette@localhost" commit -q -m "Edição $Hoje" 2>&1 | Out-Null
git branch -D $ramo 2>&1 | Out-Null
git branch -m $ramo 2>&1 | Out-Null
$codigo = Executar "git" @("push", "-q", "-f", "origin", $ramo) "git: "
Pop-Location
if ($codigo -ne 0) { Log "ERRO: não consegui publicar no gist."; exit 1 }

# limpa edições antigas geradas localmente
Get-ChildItem $Saida -Filter "jornal-*.epub" -ErrorAction SilentlyContinue |
    Where-Object { $_.LastWriteTime -lt (Get-Date).AddDays(-7) } | Remove-Item -Force

Log "Edição de $Hoje publicada."
exit 0
