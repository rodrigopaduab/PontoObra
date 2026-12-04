"""Leitura do AFD (Arquivo Fonte de Dados) do relógio de ponto.

Aceita os dois leiautes usados no Brasil:
- Portaria MTP 671/2021 (atual): data/hora ISO com fuso, trabalhador identificado por CPF;
- Portaria 1510/2009 (antigo): data ddmmaaaa + hhmm, trabalhador identificado por PIS.
"""
from __future__ import annotations

import datetime as dt
import re
from dataclasses import dataclass, field


@dataclass
class Batida:
    nsr: int
    ident: str            # CPF (671) ou PIS (1510), só dígitos, sem zeros à esquerda extras
    momento: dt.datetime  # horário local, sem fuso


@dataclass
class FuncionarioAFD:
    ident: str
    nome: str


@dataclass
class ResultadoAFD:
    empresa: str = ""
    cnpj: str = ""
    funcionarios: dict[str, FuncionarioAFD] = field(default_factory=dict)
    batidas: list[Batida] = field(default_factory=list)
    linhas_ignoradas: int = 0


def _ident(txt: str) -> str:
    d = re.sub(r"\D", "", txt)
    # CPF tem 11 dígitos; PIS também. O AFD guarda com 12 (zero à esquerda).
    return d[-11:] if len(d) >= 11 else d


def _dt_671(txt: str) -> dt.datetime:
    # 2025-10-04T16:19:00-0300 -> hora local registrada no relógio
    return dt.datetime.strptime(txt[:19], "%Y-%m-%dT%H:%M:%S")


def _dt_1510(data: str, hora: str) -> dt.datetime:
    return dt.datetime.strptime(data + hora, "%d%m%Y%H%M")


def ler_afd(caminho: str) -> ResultadoAFD:
    with open(caminho, "rb") as f:
        bruto = f.read()
    try:
        texto = bruto.decode("utf-8")
    except UnicodeDecodeError:
        texto = bruto.decode("latin-1")

    res = ResultadoAFD()
    for linha in texto.splitlines():
        if len(linha) < 10 or not linha[:9].isdigit():
            res.linhas_ignoradas += 1
            continue
        nsr = int(linha[:9])
        tipo = linha[9]
        iso = len(linha) > 20 and linha[14] == "-" and linha[20] == "T"
        try:
            if tipo == "1" and nsr == 0:
                res.cnpj = linha[11:25]
                res.empresa = linha[39:189].strip()
            elif tipo == "3":
                if iso:
                    res.batidas.append(Batida(nsr, _ident(linha[34:46]), _dt_671(linha[10:34])))
                else:
                    res.batidas.append(Batida(nsr, _ident(linha[22:34]), _dt_1510(linha[10:18], linha[18:22])))
            elif tipo == "5":
                if iso:
                    op, ident, nome = linha[34], linha[35:47], linha[47:99]
                else:
                    op, ident, nome = linha[22], linha[23:35], linha[35:87]
                ident = _ident(ident)
                nome = " ".join(nome.split())
                if op in "IA" and nome:
                    res.funcionarios[ident] = FuncionarioAFD(ident, nome)
            # tipos 2 (empresa), 4 (ajuste de relógio), 6, 7 e trailer não interessam ao cálculo
        except (ValueError, IndexError):
            res.linhas_ignoradas += 1

    for b in res.batidas:
        res.funcionarios.setdefault(b.ident, FuncionarioAFD(b.ident, f"CPF {b.ident}"))
    return res
