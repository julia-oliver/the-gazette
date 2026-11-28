"""
The Gazette — instalação no Windows. Rode uma vez com instalar.cmd.

1. cria o ambiente Python (.venv) e instala as dependências
2. pede o link do gist secreto
3. gera e publica a primeira edição
4. cria a tarefa agendada "The Gazette" (5h todo dia e ao entrar no Windows)
5. prepara o plugin do Kindle já configurado
"""
from __future__ import annotations

import datetime as dt
import json
import os
import pathlib
import re
import shutil
import subprocess
import sys
import tempfile
from xml.sax.saxutils import escape

REPO = pathlib.Path(__file__).resolve().parent.parent
DADOS = pathlib.Path(os.environ.get("LOCALAPPDATA") or pathlib.Path.home()) / "TheGazette"
VENV = REPO / ".venv"
PY = VENV / "Scripts" / "python.exe"
PYW = VENV / "Scripts" / "pythonw.exe"


def passo(m: str) -> None:
    print(f"\n==> {m}", flush=True)


def falhar(m: str) -> None:
    print(f"\nERRO: {m}")
    input("Pressione Enter para sair...")
    sys.exit(1)


def rodar(cmd: list) -> int:
    return subprocess.call([str(c) for c in cmd])


def criar_tarefa() -> None:
    usuario = f"{os.environ.get('USERDOMAIN', '')}\\{os.environ.get('USERNAME', '')}".lstrip("\\")
    inicio = dt.date.today().isoformat() + "T05:00:00"
    xml = f"""<?xml version="1.0" encoding="UTF-16"?>
<Task version="1.2" xmlns="http://schemas.microsoft.com/windows/2004/02/mit/task">
  <RegistrationInfo>
    <Description>Gera e publica a edição diária do The Gazette</Description>
  </RegistrationInfo>
  <Triggers>
    <CalendarTrigger>
      <StartBoundary>{inicio}</StartBoundary>
      <Enabled>true</Enabled>
      <ScheduleByDay><DaysInterval>1</DaysInterval></ScheduleByDay>
    </CalendarTrigger>
    <LogonTrigger>
      <Enabled>true</Enabled>
      <UserId>{escape(usuario)}</UserId>
    </LogonTrigger>
  </Triggers>
  <Principals>
    <Principal id="Author">
      <UserId>{escape(usuario)}</UserId>
      <LogonType>InteractiveToken</LogonType>
      <RunLevel>LeastPrivilege</RunLevel>
    </Principal>
  </Principals>
  <Settings>
    <MultipleInstancesPolicy>IgnoreNew</MultipleInstancesPolicy>
    <DisallowStartIfOnBatteries>false</DisallowStartIfOnBatteries>
    <StopIfGoingOnBatteries>false</StopIfGoingOnBatteries>
    <StartWhenAvailable>true</StartWhenAvailable>
    <RunOnlyIfNetworkAvailable>false</RunOnlyIfNetworkAvailable>
    <WakeToRun>true</WakeToRun>
    <ExecutionTimeLimit>PT30M</ExecutionTimeLimit>
    <Enabled>true</Enabled>
  </Settings>
  <Actions Context="Author">
    <Exec>
      <Command>{escape(str(PYW))}</Command>
      <Arguments>{escape(f'"{REPO / "windows" / "gerar.py"}"')}</Arguments>
      <WorkingDirectory>{escape(str(REPO))}</WorkingDirectory>
    </Exec>
  </Actions>
</Task>
"""
    with tempfile.NamedTemporaryFile("w", suffix=".xml", delete=False, encoding="utf-16") as f:
        f.write(xml)
        caminho = f.name
    try:
        codigo = subprocess.call(["schtasks", "/Create", "/TN", "The Gazette", "/XML", caminho, "/F"])
    finally:
        os.unlink(caminho)
    if codigo != 0:
        falhar("não consegui criar a tarefa agendada.")


def main() -> None:
    print("The Gazette — instalação")
    if sys.version_info < (3, 10):
        falhar("é preciso Python 3.10 ou mais novo. Instale com:  winget install Python.Python.3.12")
    if not shutil.which("git"):
        falhar("Git não encontrado. Instale com:  winget install Git.Git  e rode de novo.")
    DADOS.mkdir(parents=True, exist_ok=True)

    passo("Instalando as dependências (pode levar alguns minutos)")
    if not PY.exists() and rodar([sys.executable, "-m", "venv", VENV]) != 0:
        falhar("não consegui criar o ambiente Python (.venv).")
    rodar([PY, "-m", "pip", "install", "-q", "--disable-pip-version-check", "--upgrade", "pip"])
    if rodar([PY, "-m", "pip", "install", "-q", "--disable-pip-version-check",
              "-r", REPO / "requirements.txt"]) != 0:
        falhar("falha ao instalar as dependências.")
    if rodar([PY, "-m", "playwright", "install", "chromium"]) != 0:
        falhar("falha ao instalar o navegador usado para desenhar a capa.")

    passo("Configurando o gist secreto")
    cfg_arq = DADOS / "config.json"
    cfg = json.loads(cfg_arq.read_text(encoding="utf-8")) if cfg_arq.exists() else {}
    if not cfg.get("gist_id"):
        print("  Cole o link do seu gist secreto (ex.: https://gist.github.com/julia-oliver/abc123...)")
        link = input("  Link do gist: ").strip()
        m = re.search(r"gist\.github\.com/([^/\s]+)/([0-9a-f]{20,})", link)
        if not m:
            falhar("link de gist não reconhecido.")
        cfg = {"usuario": m.group(1), "gist_id": m.group(2)}
        cfg_arq.write_text(json.dumps(cfg, indent=2), encoding="utf-8")
    url_base = f"https://gist.githubusercontent.com/{cfg['usuario']}/{cfg['gist_id']}/raw"
    print(f"  Endereço da edição: {url_base}")

    passo("Gerando e publicando a primeira edição")
    print("  Se o Git pedir login no GitHub, entre com a sua conta (só desta vez).")
    if rodar([PY, REPO / "windows" / "gerar.py", "--forcar", "--interativo"]) != 0:
        falhar(f"a primeira edição falhou. Veja o log em {DADOS / 'gazette.log'}")

    passo("Agendando a edição diária (5h, e ao entrar no Windows se a das 5h não rodou)")
    criar_tarefa()

    passo("Preparando o plugin do Kindle")
    destino = DADOS / "kindle" / "jornal.koplugin"
    if destino.exists():
        shutil.rmtree(destino)
    shutil.copytree(REPO / "kindle" / "koreader" / "plugins" / "jornal.koplugin", destino)
    lua = destino / "config.lua"
    texto = re.sub(r'url_base = "[^"]*"', f'url_base = "{url_base}"', lua.read_text(encoding="utf-8"))
    lua.write_text(texto, encoding="utf-8")  # sem BOM: o Lua não aceita

    print("\nPronto!")
    print("Copie a pasta que vai abrir agora (jornal.koplugin) para koreader\\plugins\\ no Kindle")
    print("e reinicie o KOReader.")
    print(f"Log das edições: {DADOS / 'gazette.log'}")
    if hasattr(os, "startfile"):
        os.startfile(destino.parent)
    input("\nPressione Enter para fechar...")


if __name__ == "__main__":
    main()
