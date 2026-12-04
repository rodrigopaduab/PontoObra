"""Gera o .zip de uma versão do PontoObra (o arquivo que vai anexado na Release do GitHub).

Uso:  python ferramentas/gerar_pacote.py      ->  PontoObra-vX.Y.Z.zip na pasta dist/
"""
import os
import re
import zipfile

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
INCLUIR = re.compile(r".*\.(py|bat|ico|txt)$")
FORA = {"ferramentas", "dist", ".venv", "_versao_anterior", "__pycache__", ".git"}


def versao():
    with open(os.path.join(RAIZ, "versao.py"), encoding="utf-8") as f:
        return re.search(r'VERSAO\s*=\s*"([^"]+)"', f.read()).group(1)


def main():
    v = versao()
    os.makedirs(os.path.join(RAIZ, "dist"), exist_ok=True)
    destino = os.path.join(RAIZ, "dist", f"PontoObra-v{v}.zip")
    with zipfile.ZipFile(destino, "w", zipfile.ZIP_DEFLATED) as z:
        for nome in sorted(os.listdir(RAIZ)):
            caminho = os.path.join(RAIZ, nome)
            if nome in FORA or nome.startswith(".") or os.path.isdir(caminho):
                continue
            if INCLUIR.match(nome) and nome != "ponto.db":
                z.write(caminho, f"PontoObra/{nome}")
    print(destino)


if __name__ == "__main__":
    main()
