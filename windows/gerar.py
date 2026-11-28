"""
The Gazette — gera a edição e publica no gist secreto.

Rodado pela tarefa agendada "The Gazette" (todo dia às 5h e ao entrar no Windows).
Manualmente:   .venv\\Scripts\\python windows\\gerar.py [--forcar] [--amostra]
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import pathlib
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.request

REPO = pathlib.Path(__file__).resolve().parent.parent
DADOS = pathlib.Path(os.environ.get("LOCALAPPDATA") or pathlib.Path.home()) / "TheGazette"
LOG = DADOS / "gazette.log"
SAIDA = DADOS / "out"
PUB = DADOS / "gist"
ARQUIVOS = ("latest.epub", "edicao.txt", "capa.png")
SEM_JANELA = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def log(msg: str) -> None:
    linha = f"{dt.datetime.now():%Y-%m-%d %H:%M:%S}  {msg}"
    if sys.stdout:  # pythonw não tem console
        try:
            print(linha, flush=True)
        except Exception:  # noqa: BLE001
            pass
    DADOS.mkdir(parents=True, exist_ok=True)
    with LOG.open("a", encoding="utf-8") as f:
        f.write(linha + "\n")


def rodar(cmd: list[str], cwd: pathlib.Path | None = None, prefixo: str = "",
          interativo: bool = False) -> int:
    """Roda um comando e manda a saída para o log. Devolve o código de saída."""
    env = dict(os.environ, PYTHONUTF8="1")
    if interativo:  # deixa o Git abrir a janela de login, se precisar
        return subprocess.call(cmd, cwd=cwd, env=env)
    p = subprocess.run(cmd, cwd=cwd, env=env, capture_output=True, text=True,
                       encoding="utf-8", errors="replace", creationflags=SEM_JANELA)
    for linha in (p.stdout + p.stderr).splitlines():
        if linha.strip():
            log(prefixo + linha)
    return p.returncode


def esperar_internet(tentativas: int = 20) -> bool:
    for _ in range(tentativas):
        try:
            urllib.request.urlopen(urllib.request.Request("https://substack.com", method="HEAD"), timeout=10)
            return True
        except urllib.error.HTTPError:
            return True  # respondeu, mesmo que com erro
        except Exception:  # noqa: BLE001
            time.sleep(15)
    return False


def publicar(cfg: dict, hoje: str, interativo: bool) -> bool:
    """Substitui o conteúdo do gist por esta edição (um único commit, sem histórico)."""
    if not (PUB / ".git").exists():
        if PUB.exists():
            shutil.rmtree(PUB)
        url = f"https://gist.github.com/{cfg['gist_id']}.git"
        if rodar(["git", "clone", "-q", url, str(PUB)], prefixo="git: ", interativo=interativo) != 0:
            log("ERRO: não consegui clonar o gist.")
            return False

    ramo = subprocess.run(["git", "rev-parse", "--abbrev-ref", "HEAD"], cwd=PUB, capture_output=True,
                          text=True, creationflags=SEM_JANELA).stdout.strip() or "main"
    rodar(["git", "checkout", "-q", "--orphan", "publicacao"], cwd=PUB, prefixo="git: ")
    # a pasta passa a ter só os arquivos da edição; "git add -A" registra o resto como apagado
    for item in PUB.iterdir():
        if item.name != ".git":
            shutil.rmtree(item) if item.is_dir() else item.unlink()
    for nome in ARQUIVOS:
        shutil.copy2(SAIDA / nome, PUB / nome)
    rodar(["git", "add", "-A"], cwd=PUB, prefixo="git: ")
    rodar(["git", "-c", "user.name=The Gazette", "-c", "user.email=gazette@localhost",
           "commit", "-q", "-m", f"Edição {hoje}"], cwd=PUB, prefixo="git: ")
    rodar(["git", "branch", "-D", ramo], cwd=PUB)
    rodar(["git", "branch", "-m", ramo], cwd=PUB)
    if rodar(["git", "push", "-q", "-f", "origin", ramo], cwd=PUB, prefixo="git: ",
             interativo=interativo) != 0:
        log("ERRO: não consegui publicar no gist.")
        return False
    return True


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--forcar", action="store_true", help="gera mesmo se a edição de hoje já saiu")
    ap.add_argument("--amostra", action="store_true", help="usa as newsletters de exemplo (teste)")
    ap.add_argument("--interativo", action="store_true", help=argparse.SUPPRESS)
    args = ap.parse_args()

    cfg_arq = DADOS / "config.json"
    if not cfg_arq.exists():
        log("ERRO: rode windows\\instalar.cmd primeiro.")
        return 1
    cfg = json.loads(cfg_arq.read_text(encoding="utf-8"))
    hoje = dt.date.today().isoformat()

    pub_edicao = PUB / "edicao.txt"
    if not args.forcar and pub_edicao.exists() and pub_edicao.read_text(encoding="utf-8").strip() == hoje:
        log(f"Edição de {hoje} já publicada.")
        return 0

    if not esperar_internet():
        log("ERRO: sem internet. Tento de novo na próxima execução.")
        return 1

    log(f"Gerando a edição de {hoje}…")
    rodar(["git", "pull", "--ff-only", "-q"], cwd=REPO, prefixo="git: ")
    cmd = [sys.executable, str(REPO / "build.py"), "--saida", str(SAIDA)]
    if args.amostra:
        cmd.append("--amostra")
    codigo = rodar(cmd, cwd=REPO)
    if codigo != 0:
        log(f"ERRO: a geração falhou (código {codigo}).")
        return 1

    if not publicar(cfg, hoje, args.interativo):
        return 1

    limite = time.time() - 7 * 86400
    for f in SAIDA.glob("jornal-*.epub"):
        if f.stat().st_mtime < limite:
            f.unlink()
    log(f"Edição de {hoje} publicada.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
