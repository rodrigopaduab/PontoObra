"""Procura e instala atualizações do PontoObra.

As versões ficam publicadas como Release no repositório público de instaladores
(REPO_RELEASES), que não tem código-fonte nem dados. Por ser público, não precisa
de token. Cada Release traz o instalador PontoObra-Setup-X.Y.Z.exe.

A atualização baixa o instalador e o executa em modo silencioso; ele fecha o
programa, troca os arquivos e abre a versão nova. Os dados ficam em outra pasta
(%LOCALAPPDATA%\\PontoObra) e não são tocados.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import urllib.error
import urllib.request

from versao import REPO_RELEASES, VERSAO

API = "https://api.github.com"


class ErroAtualizacao(Exception):
    pass


def _versao_tupla(v: str):
    v = (v or "").strip().lstrip("vV")
    partes = []
    for p in v.split("."):
        num = "".join(ch for ch in p if ch.isdigit())
        partes.append(int(num) if num else 0)
    return tuple((partes + [0, 0, 0])[:3])


def mais_nova(remota: str, local: str = VERSAO) -> bool:
    return _versao_tupla(remota) > _versao_tupla(local)


def _abrir(url, aceitar="application/vnd.github+json", timeout=20):
    req = urllib.request.Request(url, headers={"Accept": aceitar, "User-Agent": f"PontoObra/{VERSAO}"})
    try:
        return urllib.request.urlopen(req, timeout=timeout)
    except urllib.error.HTTPError as e:
        if e.code == 404:
            raise ErroAtualizacao("Nenhuma versão publicada ainda.") from e
        if e.code == 403:
            raise ErroAtualizacao("O GitHub limitou as consultas por agora. Tente de novo mais tarde.") from e
        raise ErroAtualizacao(f"O GitHub respondeu com erro {e.code}.") from e
    except urllib.error.URLError as e:
        raise ErroAtualizacao("Sem conexão com a internet (ou o GitHub não respondeu).") from e


def ultima_versao() -> dict:
    """{'versao', 'notas', 'url', 'arquivo', 'tamanho'} da última versão publicada."""
    with _abrir(f"{API}/repos/{REPO_RELEASES}/releases/latest") as r:
        dados = json.loads(r.read().decode("utf-8"))
    setups = [a for a in dados.get("assets", []) if a.get("name", "").lower().endswith(".exe")]
    if not setups:
        raise ErroAtualizacao(f"A versão {dados.get('tag_name')} ainda não tem o instalador anexado.")
    a = setups[0]
    return {"versao": dados.get("tag_name", "").lstrip("vV"), "notas": dados.get("body") or "",
            "url": a["browser_download_url"], "arquivo": a["name"], "tamanho": a.get("size", 0)}


def baixar(url: str, destino: str, progresso=None):
    with _abrir(url, aceitar="application/octet-stream", timeout=60) as resp:
        total = int(resp.headers.get("Content-Length") or 0)
        feito = 0
        with open(destino + ".parcial", "wb") as f:
            while True:
                bloco = resp.read(64 * 1024)
                if not bloco:
                    break
                f.write(bloco)
                feito += len(bloco)
                if progresso:
                    progresso(feito, total)
    if os.path.exists(destino):
        os.remove(destino)
    os.replace(destino + ".parcial", destino)
    return destino


def pasta_temporaria():
    p = os.path.join(tempfile.gettempdir(), "PontoObra_atualizacao")
    os.makedirs(p, exist_ok=True)
    return p


def executar_instalador(caminho: str):
    """Roda o instalador em modo silencioso. Ele espera o programa fechar, instala e
    abre a versão nova sozinho."""
    if sys.platform != "win32":
        raise ErroAtualizacao("A instalação automática só funciona no Windows.")
    subprocess.Popen([caminho, "/SILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/CLOSEAPPLICATIONS",
                      "/NOCANCEL"], close_fds=True, creationflags=0x00000008)  # DETACHED_PROCESS
