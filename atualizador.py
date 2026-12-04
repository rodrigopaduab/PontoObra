"""Procura e instala atualizações publicadas como Release no GitHub.

O repositório é privado, então cada computador precisa de um token do GitHub
(somente leitura, só deste repositório). O token fica salvo no ponto.db local.

Cada versão é uma Release com tag "vX.Y.Z" e um arquivo .zip anexado contendo a
pasta do programa. A instalação troca os arquivos do programa e mantém o
ponto.db (dados) e a pasta .venv (ambiente do Python).
"""
from __future__ import annotations

import json
import os
import shutil
import tempfile
import urllib.error
import urllib.request
import zipfile

from versao import REPO, VERSAO

API = "https://api.github.com"
NAO_TOCAR = {"ponto.db", ".venv", "_versao_anterior", "__pycache__"}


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


def _cabecalhos(token: str, aceitar="application/vnd.github+json"):
    return {"Authorization": f"Bearer {token.strip()}", "Accept": aceitar,
            "X-GitHub-Api-Version": "2022-11-28", "User-Agent": f"PontoObra/{VERSAO}"}


def _abrir(url, cabecalhos, timeout=20):
    req = urllib.request.Request(url, headers=cabecalhos)
    try:
        return urllib.request.urlopen(req, timeout=timeout)
    except urllib.error.HTTPError as e:
        if e.code in (401, 403):
            raise ErroAtualizacao("O token do GitHub foi recusado (inválido, vencido ou sem acesso ao "
                                  "repositório). Gere um novo em Configurações → Atualizações.") from e
        if e.code == 404:
            raise ErroAtualizacao("Nenhuma versão publicada encontrada (ou o token não enxerga o "
                                  "repositório).") from e
        raise ErroAtualizacao(f"O GitHub respondeu com erro {e.code}.") from e
    except urllib.error.URLError as e:
        raise ErroAtualizacao("Sem conexão com o GitHub. Verifique a internet.") from e


def ultima_versao(token: str) -> dict:
    """{'versao': '1.2.0', 'notas': '...', 'asset_id': 123, 'arquivo': 'PontoObra-v1.2.0.zip', 'tamanho': n}"""
    if not token or not token.strip():
        raise ErroAtualizacao("Informe o token do GitHub em Configurações → Atualizações.")
    with _abrir(f"{API}/repos/{REPO}/releases/latest", _cabecalhos(token)) as r:
        dados = json.loads(r.read().decode("utf-8"))
    zips = [a for a in dados.get("assets", []) if a.get("name", "").lower().endswith(".zip")]
    if not zips:
        raise ErroAtualizacao(f"A versão {dados.get('tag_name')} não tem o arquivo .zip anexado.")
    a = zips[0]
    return {"versao": dados.get("tag_name", "").lstrip("vV"), "notas": dados.get("body") or "",
            "asset_id": a["id"], "arquivo": a["name"], "tamanho": a.get("size", 0)}


class _SemRedirecionar(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):
        return None


def baixar(token: str, asset_id: int, destino: str, progresso=None):
    """Baixa o .zip da versão. O GitHub redireciona para um link temporário, que é
    baixado sem o token (mandar o token para lá faz o download falhar)."""
    url = f"{API}/repos/{REPO}/releases/assets/{asset_id}"
    abridor = urllib.request.build_opener(_SemRedirecionar)
    req = urllib.request.Request(url, headers=_cabecalhos(token, "application/octet-stream"))
    try:
        resp = abridor.open(req, timeout=30)
        link = None
    except urllib.error.HTTPError as e:
        if e.code in (301, 302, 303, 307, 308):
            link = e.headers.get("Location")
            resp = None
        elif e.code in (401, 403, 404):
            raise ErroAtualizacao("Não foi possível baixar: o token não tem acesso ao arquivo.") from e
        else:
            raise ErroAtualizacao(f"O GitHub respondeu com erro {e.code} no download.") from e
    except urllib.error.URLError as e:
        raise ErroAtualizacao("Sem conexão com o GitHub. Verifique a internet.") from e
    if link:
        resp = _abrir(link, {"User-Agent": f"PontoObra/{VERSAO}"}, timeout=60)
    total = int(resp.headers.get("Content-Length") or 0)
    feito = 0
    with resp, open(destino, "wb") as f:
        while True:
            bloco = resp.read(64 * 1024)
            if not bloco:
                break
            f.write(bloco)
            feito += len(bloco)
            if progresso:
                progresso(feito, total)
    return destino


def instalar(arquivo_zip: str, pasta_programa: str) -> str:
    """Troca os arquivos do programa pelos da versão nova. Guarda os antigos em
    _versao_anterior (para voltar, se precisar). Não mexe no ponto.db nem na .venv."""
    tmp = tempfile.mkdtemp(prefix="pontoobra_")
    try:
        with zipfile.ZipFile(arquivo_zip) as z:
            for nome in z.namelist():   # proteção contra caminhos fora da pasta
                alvo = os.path.realpath(os.path.join(tmp, nome))
                if not alvo.startswith(os.path.realpath(tmp)):
                    raise ErroAtualizacao("Arquivo de atualização inválido.")
            z.extractall(tmp)
        raiz = None
        for base, _dirs, arqs in os.walk(tmp):
            if "app.py" in arqs and "versao.py" in arqs:
                raiz = base
                break
        if not raiz:
            raise ErroAtualizacao("O arquivo baixado não parece ser uma versão do PontoObra.")
        backup = os.path.join(pasta_programa, "_versao_anterior")
        shutil.rmtree(backup, ignore_errors=True)
        os.makedirs(backup, exist_ok=True)
        for nome in os.listdir(raiz):
            if nome in NAO_TOCAR:
                continue
            origem = os.path.join(raiz, nome)
            destino = os.path.join(pasta_programa, nome)
            if os.path.exists(destino):
                b = os.path.join(backup, nome)
                if os.path.isdir(destino):
                    shutil.copytree(destino, b, dirs_exist_ok=True)
                else:
                    shutil.copy2(destino, b)
            if os.path.isdir(origem):
                shutil.copytree(origem, destino, dirs_exist_ok=True)
            else:
                shutil.copy2(origem, destino)
        with open(os.path.join(raiz, "versao.py"), encoding="utf-8") as f:
            for linha in f:
                if linha.startswith("VERSAO"):
                    return linha.split("=", 1)[1].strip().strip('"\'')
        return "?"
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
