"""Autoteste do programa compilado: PontoObra.exe --autoteste

Cria um AFD fictício (3 funcionários, 1 mês), importa num banco temporário, calcula e
exporta PDF e Excel. Sai com código 0 se tudo funcionou. Usado pelo GitHub Actions antes
de gerar o instalador, para não publicar versão quebrada. Não usa dados reais.
"""
import datetime as dt
import os
import random
import sys
import tempfile
import traceback


def _afd_ficticio(caminho):
    linhas = ["0000000001" + "1" + "12345678000199" + "0" * 14 + "OBRA TESTE".ljust(150)]
    nsr = 2
    pessoas = [("01234567890", "FUNCIONARIO TESTE UM"), ("09876543210", "FUNCIONARIO TESTE DOIS"),
               ("11122233344", "FUNCIONARIO TESTE TRES")]
    for cpf, nome in pessoas:
        linhas.append(f"{nsr:09d}5" + "2025-01-02T08:00:00-0300" + "I" + cpf.zfill(12) + nome.ljust(52))
        nsr += 1
    rnd = random.Random(7)
    d = dt.date(2025, 1, 1)
    while d.month == 1:
        if d.weekday() < 6:
            for cpf, _ in pessoas:
                for h, m in ((7, rnd.randint(0, 9)), (12, rnd.randint(0, 5)), (13, rnd.randint(0, 5)),
                             (17, rnd.randint(0, 20))):
                    if rnd.random() < 0.05:
                        continue
                    linhas.append(f"{nsr:09d}3" + f"{d.isoformat()}T{h:02d}:{m:02d}:00-0300" + cpf.zfill(12) + "ABCD")
                    nsr += 1
        d += dt.timedelta(days=1)
    with open(caminho, "w", encoding="utf-8") as f:
        f.write("\n".join(linhas))


def rodar() -> int:
    pasta = tempfile.mkdtemp(prefix="pontoobra_autoteste_")
    log = os.path.join(pasta, "resultado.txt")
    try:
        import afd
        import calc
        import exportar
        from db import Banco
        _afd_ficticio(os.path.join(pasta, "afd.txt"))
        res = afd.ler_afd(os.path.join(pasta, "afd.txt"))
        assert len(res.funcionarios) == 3 and len(res.batidas) > 100, "leitura do AFD"
        b = Banco(os.path.join(pasta, "ponto.db"))
        b.importar(res)
        dados = []
        for f in b.funcionarios():
            ini, fim = dt.date(2025, 1, 1), dt.date(2025, 1, 31)
            dias, r = calc.calcular_mes(f, 2025, 1, b.batidas_periodo(f["ident"], ini, fim),
                                        b.ajustes(f["ident"], ini, fim), b.feriados(2025))
            assert r.dias_trabalhados > 15, "cálculo"
            dados.append((f, dias, r))
        info = dict(empresa="OBRA TESTE", cnpj="12345678000199", ano=2025, mes=1, mes_nome="Janeiro",
                    assinatura="Engenheiro(a) / Empresa")
        exportar.pdf_mes(os.path.join(pasta, "mes.pdf"), info, dados)
        exportar.pdf_funcionario(os.path.join(pasta, "func.pdf"), info, *dados[0])
        exportar.xlsx_mes(os.path.join(pasta, "mes.xlsx"), info, dados)
        for n in ("mes.pdf", "func.pdf", "mes.xlsx"):
            assert os.path.getsize(os.path.join(pasta, n)) > 2000, f"arquivo {n}"
        from PySide6.QtWidgets import QApplication  # noqa: F401  (Qt carrega)
        with open(log, "w", encoding="utf-8") as f:
            f.write("OK\n")
        print("AUTOTESTE OK", pasta)
        return 0
    except Exception:
        with open(log, "w", encoding="utf-8") as f:
            f.write(traceback.format_exc())
        print(traceback.format_exc(), file=sys.stderr)
        return 1
