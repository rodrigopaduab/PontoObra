"""Exportação da folha de ponto: PDF (para assinatura) e Excel (no formato da planilha antiga)."""
from __future__ import annotations

import datetime as dt
from collections import OrderedDict

from calc import fmt

MESES = ["Janeiro", "Fevereiro", "Março", "Abril", "Maio", "Junho", "Julho", "Agosto",
         "Setembro", "Outubro", "Novembro", "Dezembro"]
DIA_CURTO = ["Seg", "Ter", "Qua", "Qui", "Sex", "Sáb", "Dom"]
DIA_SEM = ["Seg", "Ter", "Qua", "Qui", "Sex", "Sáb", "Dom"]


def _cnpj(c: str) -> str:
    d = "".join(ch for ch in (c or "") if ch.isdigit())
    if len(d) == 14:
        return f"{d[:2]}.{d[2:5]}.{d[5:8]}/{d[8:12]}-{d[12:]}"
    return c or ""


def _cpf(c: str) -> str:
    d = "".join(ch for ch in (c or "") if ch.isdigit())
    if len(d) == 11:
        return f"{d[:3]}.{d[3:6]}.{d[6:9]}-{d[9:]}"
    return c or ""


def _dec(minutos: int, sinal=False) -> str:
    v = minutos / 60
    txt = f"{abs(v):.2f}".replace(".", ",")
    return ("-" if v < 0 else ("+" if sinal and v > 0 else "")) + txt


def _reais(v: float) -> str:
    return "R$ " + f"{v:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


def resumo_jornada(cfg: dict) -> str:
    """Ex.: 'Seg–Qui 07:00–12:00 / 13:00–17:00 · Sex 07:00–12:00 / 13:00–16:00'."""
    grupos = OrderedDict()
    for d in range(7):
        j = cfg["jornada"][str(d)]
        if not j["trabalha"]:
            continue
        chave = f"{j['entrada']}–{j['saida_almoco']} / {j['volta_almoco']}–{j['saida']}"
        grupos.setdefault(chave, []).append(d)
    partes = []
    for chave, dias in grupos.items():
        # agrupa dias consecutivos
        blocos, ini, ant = [], dias[0], dias[0]
        for d in dias[1:] + [None]:
            if d is not None and d == ant + 1:
                ant = d
                continue
            blocos.append(DIA_SEM[ini] if ini == ant else f"{DIA_SEM[ini]}–{DIA_SEM[ant]}")
            if d is not None:
                ini = ant = d
        partes.append(f"{', '.join(blocos)} {chave}")
    return "  ·  ".join(partes) or "sem jornada definida"


# ======================================================================
#  PDF
# ======================================================================
def _pdf_deps():
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.lib.units import mm
    from reportlab.pdfgen import canvas
    from reportlab.platypus import Table, TableStyle
    return colors, A4, landscape, mm, canvas, Table, TableStyle


class _Estilo:
    def __init__(self, escala=1.0):
        self.s = escala
        self.f = 7 * escala        # fonte da tabela
        self.lin = 4.05 * escala   # altura da linha (mm)


def _bloco_funcionario(c, x, y_topo, largura, altura, f, dias, res, info, estilo, via=""):
    """Desenha a folha de um funcionário dentro do retângulo (x, y_topo, largura, altura) em pontos."""
    colors, A4, landscape, mm, canvas, Table, TableStyle = _pdf_deps()
    s = estilo.s
    cinza = colors.HexColor("#555555")
    laranja = colors.HexColor("#d9651c")

    # moldura
    c.setStrokeColor(colors.HexColor("#bbbbbb"))
    c.setLineWidth(0.6)
    c.roundRect(x, y_topo - altura, largura, altura, 4, stroke=1, fill=0)
    pad = 3.2 * mm * s
    xi, yi, li = x + pad, y_topo - pad, largura - 2 * pad

    # ---- cabeçalho ----
    c.setFillColor(laranja)
    c.setFont("Helvetica-Bold", 7.5 * s)
    c.drawString(xi, yi - 7 * s, f"ESPELHO DE PONTO  ·  {info['mes_nome'].upper()} / {info['ano']}")
    c.setFillColor(cinza)
    c.setFont("Helvetica", 6.5 * s)
    emp = info["empresa"] + (f"  ·  CNPJ {_cnpj(info['cnpj'])}" if info["cnpj"] else "")
    c.drawRightString(xi + li, yi - 7 * s, emp[:95])
    if via:
        c.setFont("Helvetica-Bold", 6.5 * s)
        larg_via = c.stringWidth(via, "Helvetica-Bold", 6.5 * s) + 8
        c.setFillColor(colors.HexColor("#2c3a4f"))
        c.roundRect(xi + li - larg_via, yi - 21 * s, larg_via, 9 * s, 2, stroke=0, fill=1)
        c.setFillColor(colors.white)
        c.drawCentredString(xi + li - larg_via / 2, yi - 18.5 * s, via)
    c.setFillColor(colors.black)
    c.setFont("Helvetica-Bold", 11 * s)
    c.drawString(xi, yi - 19 * s, f["nome"])
    c.setFont("Helvetica", 7 * s)
    linha2 = [f"CPF {_cpf(f['ident'])}"]
    if f.get("funcao"):
        linha2.append(f"Função: {f['funcao']}")
    if f.get("matricula"):
        linha2.append(f"Matrícula: {f['matricula']}")
    if f.get("admissao"):
        try:
            linha2.append("Admissão: " + dt.date.fromisoformat(f["admissao"]).strftime("%d/%m/%Y"))
        except ValueError:
            pass
    c.drawString(xi, yi - 28 * s, "   ·   ".join(linha2))
    c.setFillColor(cinza)
    c.setFont("Helvetica", 6.3 * s)
    c.drawString(xi, yi - 36 * s, "Jornada: " + resumo_jornada(f["cfg"]))
    c.setFillColor(colors.black)
    y = yi - 41 * s

    # ---- tabela dos dias ----
    cab = ["Dia", "Entrada", "Saída alm.", "Volta alm.", "Saída", "Trab.", "Extra", "Débito", "Situação"]
    linhas = [cab]
    estilos = [
        ("FONT", (0, 0), (-1, 0), "Helvetica-Bold", estilo.f),
        ("FONT", (0, 1), (-1, -1), "Helvetica", estilo.f),
        ("ALIGN", (0, 0), (-1, -1), "CENTER"),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#e9ecef")),
        ("GRID", (0, 0), (-1, -1), 0.3, colors.HexColor("#b8bec6")),
        ("TOPPADDING", (0, 0), (-1, -1), 0),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 0.6 * s),
        ("LEFTPADDING", (0, 0), (-1, -1), 1.5),
        ("RIGHTPADDING", (0, 0), (-1, -1), 1.5),
    ]
    teve_ajuste = False
    for i, d in enumerate(dias, start=1):
        quatro = list(d.pos)
        if d.editado:
            quatro = [q + "*" if q else q for q in quatro]
            teve_ajuste = True
        extra = fmt(d.extra50 + d.extra100)
        sit = d.situacao if d.situacao not in ("Normal",) else ""
        lim = 30 if s > 1.1 else 22
        if len(sit) > lim:
            sit = sit[:lim - 1] + "…"
        if d.obs_usuario and not sit:
            sit = "obs."
        linhas.append([f"{DIA_CURTO[d.data.weekday()]} {d.data:%d}", *quatro, fmt(d.trabalhado), extra,
                       fmt(d.debito), sit])
        fundo = None
        if d.falta:
            fundo = "#f8d7da"
        elif d.incompleto:
            fundo = "#fff3cd"
        elif d.abonado:
            fundo = "#d4edda"
        elif d.feriado:
            fundo = "#dbe8f8"
        elif d.data.weekday() >= 5:
            fundo = "#f1f3f5"
        if fundo:
            estilos.append(("BACKGROUND", (0, i), (-1, i), colors.HexColor(fundo)))
        if d.falta:
            estilos.append(("FONT", (8, i), (8, i), "Helvetica-Bold", estilo.f))
        if d.situacao in ("Antes da admissão", "Desligado"):
            estilos.append(("TEXTCOLOR", (0, i), (-1, i), colors.HexColor("#999999")))
    proporcoes = [0.10, 0.095, 0.105, 0.105, 0.095, 0.085, 0.085, 0.085, 0.245]
    larguras = [p * li for p in proporcoes]
    # altura da linha: ocupa o espaço disponível até as assinaturas (com limite)
    base = y_topo - altura + pad
    livre = (y - base) - (4 + 6 + 3 * 7 + 62) * s
    alt_linha = min(livre / (len(dias) + 1.15 + 2.3), estilo.lin * mm * 1.7)
    alt_linha = max(alt_linha, estilo.lin * mm * 0.85)
    t = Table(linhas, colWidths=larguras, rowHeights=[alt_linha * 1.15] + [alt_linha] * len(dias))
    t.setStyle(TableStyle(estilos))
    _, th = t.wrapOn(c, li, 0)
    t.drawOn(c, xi, y - th)
    y -= th + 4 * s

    # ---- totais ----
    tot_cab = ["Dias trab.", "Diárias", "Faltas", "Previsto", "Trabalhado", "Extra 50%", "Extra 100%", "Débito",
               "Saldo", "Saldo (h)"]
    tot = [str(res.dias_trabalhados), str(res.diarias), str(res.faltas), fmt(res.previsto) or "00:00",
           fmt(res.trabalhado) or "00:00", fmt(res.extra50) or "00:00", fmt(res.extra100) or "00:00",
           fmt(res.debito) or "00:00", fmt(res.saldo, True) or "00:00", _dec(res.saldo, True)]
    t2 = Table([tot_cab, tot], colWidths=[li / 10.0] * 10, rowHeights=[alt_linha * 1.05, alt_linha * 1.25])
    t2.setStyle(TableStyle([
        ("FONT", (0, 0), (-1, 0), "Helvetica", estilo.f * 0.92),
        ("FONT", (0, 1), (-1, 1), "Helvetica-Bold", estilo.f * 1.08),
        ("TEXTCOLOR", (0, 0), (-1, 0), cinza),
        ("ALIGN", (0, 0), (-1, -1), "CENTER"), ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("BOX", (0, 0), (-1, -1), 0.5, colors.HexColor("#b8bec6")),
        ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#fdf1e8")),
        ("TOPPADDING", (0, 0), (-1, -1), 0), ("BOTTOMPADDING", (0, 0), (-1, -1), 0.8 * s),
    ]))
    _, th2 = t2.wrapOn(c, li, 0)
    t2.drawOn(c, xi, y - th2)
    y -= th2 + 6 * s

    # ---- observações ----
    c.setFont("Helvetica", 5.9 * s)
    c.setFillColor(cinza)
    notas = []
    if teve_ajuste:
        notas.append("* marcação ajustada manualmente (o registro original do relógio fica preservado no sistema).")
    descons = [f"{d.data:%d/%m} {', '.join(d.desconsideradas)}" for d in dias if d.desconsideradas]
    if descons:
        notas.append("Batidas desconsideradas (fora das regras): " + "; ".join(descons))
    escritas = [f"{d.data:%d/%m}: {d.obs_usuario}" for d in dias if d.obs_usuario]
    if escritas:
        notas.append("Obs.: " + "; ".join(escritas))
    for n in notas[:3]:
        c.drawString(xi, y, n[:160 if s > 1.1 else 115])
        y -= 7 * s
    c.setFillColor(colors.black)

    # ---- assinaturas (presas ao rodapé do bloco) ----
    yb = y_topo - altura + pad
    c.setFont("Helvetica", 6.4 * s)
    c.drawString(xi, yb + 46 * s, "Declaro que as marcações acima conferem com os horários por mim trabalhados.")
    larg_ass = li * 0.42
    c.setLineWidth(0.5)
    c.line(xi, yb + 9 * s, xi + larg_ass, yb + 9 * s)
    c.line(xi + li - larg_ass, yb + 9 * s, xi + li, yb + 9 * s)
    c.setFont("Helvetica", 6.6 * s)
    c.drawCentredString(xi + larg_ass / 2, yb + 2.5 * s, f["nome"][:42])
    c.drawCentredString(xi + li - larg_ass / 2, yb + 2.5 * s, info["assinatura"][:42])
    c.drawCentredString(xi + li / 2, yb + 2.5 * s, "Data: ____/____/______")


def _rodape(c, largura_pag, info, pagina):
    colors, *_ = _pdf_deps()
    c.setFont("Helvetica", 6)
    c.setFillColor(colors.HexColor("#888888"))
    c.drawString(20, 10, f"PontoObra  ·  gerado em {dt.datetime.now():%d/%m/%Y %H:%M}")
    c.drawRightString(largura_pag - 20, 10, f"Página {pagina}")
    c.setFillColor(colors.black)


def _pagina_resumo(c, W, H, info, dados, pagina):
    colors, A4, landscape, mm, canvas, Table, TableStyle = _pdf_deps()
    m = 12 * mm
    c.setFillColor(colors.HexColor("#d9651c"))
    c.setFont("Helvetica-Bold", 16)
    c.drawString(m, H - m - 10, f"Resumo do mês  ·  {info['mes_nome']} de {info['ano']}")
    c.setFillColor(colors.HexColor("#444444"))
    c.setFont("Helvetica", 9)
    emp = info["empresa"] + (f"   ·   CNPJ {_cnpj(info['cnpj'])}" if info["cnpj"] else "")
    c.drawString(m, H - m - 24, emp)
    c.setFillColor(colors.black)

    cab = ["#", "Funcionário", "Função", "Dias trab.", "Faltas", "Incompl.", "Abon.", "Extra 50%",
           "Extra 100%", "Dom./Fer.", "Diárias", "Débito", "Saldo", "Saldo (h)"]
    linhas = [cab]
    tot = dict(dias=0, faltas=0, inc=0, ab=0, e50=0, e100=0, df=0, di=0, deb=0, saldo=0)
    for n, (f, _, r) in enumerate(dados, start=1):
        linhas.append([str(n), f["nome"], f.get("funcao") or "", str(r.dias_trabalhados), str(r.faltas),
                       str(r.incompletos), str(r.abonados), fmt(r.extra50), fmt(r.extra100),
                       str(r.domingos_feriados), str(r.diarias), fmt(r.debito), fmt(r.saldo, True),
                       _dec(r.saldo, True)])
        tot["dias"] += r.dias_trabalhados; tot["faltas"] += r.faltas; tot["inc"] += r.incompletos
        tot["ab"] += r.abonados; tot["e50"] += r.extra50; tot["e100"] += r.extra100
        tot["df"] += r.domingos_feriados; tot["di"] += r.diarias
        tot["deb"] += r.debito; tot["saldo"] += r.saldo
    linhas.append(["", "TOTAL", "", str(tot["dias"]), str(tot["faltas"]), str(tot["inc"]), str(tot["ab"]),
                   fmt(tot["e50"]), fmt(tot["e100"]), str(tot["df"]), str(tot["di"]),
                   fmt(tot["deb"]), fmt(tot["saldo"], True), _dec(tot["saldo"], True)])
    largura = W - 2 * m
    prop = [0.03, 0.20, 0.11, 0.06, 0.05, 0.06, 0.05, 0.07, 0.07, 0.06, 0.05, 0.08, 0.06, 0.06]
    resumos = [r for _, _, r in dados]
    corpo = list(zip(linhas[1:-1], resumos))
    por_pagina = 26
    paginas = [corpo[i:i + por_pagina] for i in range(0, len(corpo), por_pagina)] or [[]]
    for k, pedaco in enumerate(paginas):
        if k:
            _rodape(c, W, info, pagina)
            c.showPage()
            pagina += 1
        ultima = k == len(paginas) - 1
        tab = [cab] + [lin for lin, _ in pedaco] + ([linhas[-1]] if ultima else [])
        est = [
            ("FONT", (0, 0), (-1, 0), "Helvetica-Bold", 8),
            ("FONT", (0, 1), (-1, -1), "Helvetica", 8),
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#2c3a4f")),
            ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
            ("ALIGN", (0, 0), (-1, -1), "CENTER"), ("ALIGN", (1, 1), (2, -1), "LEFT"),
            ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
            ("LINEBELOW", (0, 0), (-1, -1), 0.25, colors.HexColor("#d0d4da")),
            ("BOX", (0, 0), (-1, -1), 0.5, colors.HexColor("#9aa3ae")),
        ]
        for i, (_, r) in enumerate(pedaco, start=1):
            if i % 2 == 0:
                est.append(("BACKGROUND", (0, i), (-1, i), colors.HexColor("#f5f6f8")))
            if r.faltas:
                est.append(("TEXTCOLOR", (4, i), (4, i), colors.HexColor("#c01818")))
            if r.saldo < 0:
                est.append(("TEXTCOLOR", (12, i), (13, i), colors.HexColor("#c01818")))
        if ultima:
            est += [("FONT", (0, -1), (-1, -1), "Helvetica-Bold", 8),
                    ("BACKGROUND", (0, -1), (-1, -1), colors.HexColor("#fdf1e8"))]
        t = Table(tab, colWidths=[p * largura for p in prop], rowHeights=16)
        t.setStyle(TableStyle(est))
        _, th = t.wrapOn(c, largura, 0)
        t.drawOn(c, m, H - m - 36 - th)
    c.setFont("Helvetica", 7)
    c.setFillColor(colors.HexColor("#666666"))
    regras = ("Regras: tolerância de marcação conforme o cadastro (padrão CLT art. 58 §1º: 5 min por marcação, 10 min "
              "no dia); domingo/feriado trabalhado = hora extra a 100%; diárias = dias trabalhados de segunda a sexta, "
              "mais o sábado quando faz parte da jornada. Folhas individuais nas próximas páginas.")
    c.drawString(m, m + 4, regras[:210])
    c.setFillColor(colors.black)
    return pagina


def _pagina_duas_vias(c, W, H, f, dias, res, info):
    """Mesma folha duas vezes (empresa | funcionário) com linha de destaque no meio."""
    colors, A4, landscape, mm, canvas, Table, TableStyle = _pdf_deps()
    m = 7 * mm
    gap = 10 * mm
    larg = (W - 2 * m - gap) / 2
    alt = H - 2 * m - 6
    est = _Estilo(1.0)
    _bloco_funcionario(c, m, H - m, larg, alt, f, dias, res, info, est, via="VIA DA EMPRESA")
    _bloco_funcionario(c, W - m - larg, H - m, larg, alt, f, dias, res, info, est, via="VIA DO FUNCIONÁRIO")
    # linha de destaque
    meio = W / 2
    c.saveState()
    c.setStrokeColor(colors.HexColor("#888888"))
    c.setLineWidth(0.6)
    c.setDash(4, 3)
    c.line(meio, 14, meio, H - 6)
    c.restoreState()


def pdf_mes(caminho, info, dados):
    """Primeira página com o resumo; depois uma folha por funcionário, em duas vias."""
    colors, A4, landscape, mm, canvas, Table, TableStyle = _pdf_deps()
    W, H = landscape(A4)
    c = canvas.Canvas(caminho, pagesize=(W, H))
    c.setTitle(f"Folha de ponto - {info['mes_nome']} {info['ano']}")
    c.setAuthor("PontoObra")
    pagina = _pagina_resumo(c, W, H, info, dados, 1)
    for f, dias, res in dados:
        _rodape(c, W, info, pagina)
        c.showPage()
        pagina += 1
        _pagina_duas_vias(c, W, H, f, dias, res, info)
    _rodape(c, W, info, pagina)
    c.showPage()
    c.save()


def pdf_funcionario(caminho, info, f, dias, res):
    """Folha de um funcionário, em duas vias."""
    colors, A4, landscape, mm, canvas, Table, TableStyle = _pdf_deps()
    W, H = landscape(A4)
    c = canvas.Canvas(caminho, pagesize=(W, H))
    c.setTitle(f"Folha de ponto - {f['nome']} - {info['mes_nome']} {info['ano']}")
    c.setAuthor("PontoObra")
    _pagina_duas_vias(c, W, H, f, dias, res, info)
    _rodape(c, W, info, 1)
    c.showPage()
    c.save()


# ======================================================================
#  Excel (mesma organização da planilha antiga)
# ======================================================================
def xlsx_mes(caminho, info, dados):
    """Planilha no formato da antiga: MENU + abas por inicial, dois funcionários lado a lado.

    As horas são fórmulas do Excel (dá para clicar e ver a conta). Dias especiais (falta, abono,
    batida faltando, diária) vêm como texto ou valor, igual ao que o programa decidiu.
    """
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    from openpyxl.utils import get_column_letter
    from openpyxl.worksheet.hyperlink import Hyperlink

    wb = Workbook()
    menu = wb.active
    menu.title = "MENU"
    fino = Side(style="thin", color="A6A6A6")
    grosso = Side(style="medium", color="404040")
    borda = Border(left=fino, right=fino, top=fino, bottom=fino)
    negrito = Font(bold=True)
    cinza = PatternFill("solid", fgColor="D9D9D9")
    escuro = PatternFill("solid", fgColor="2C3A4F")
    laranja = PatternFill("solid", fgColor="FCE4D6")
    p_falta = PatternFill("solid", fgColor="F8D7DA")
    p_inc = PatternFill("solid", fgColor="FFF3CD")
    p_abono = PatternFill("solid", fgColor="D4EDDA")
    p_fer = PatternFill("solid", fgColor="DDE8F5")
    p_fds = PatternFill("solid", fgColor="F2F2F2")
    centro = Alignment(horizontal="center", vertical="center")
    esquerda = Alignment(horizontal="left", vertical="center")
    HORA = "[h]:mm"

    def hora(minutos):
        return minutos / 1440 if minutos else 0

    def hora_txt(txt):
        if not txt:
            return None
        h, m_ = txt.split(":")
        return dt.time(int(h), int(m_))

    def T(txt):
        """'07:30' -> TIME(7,30,0) para usar dentro da fórmula."""
        h, m_ = txt.split(":")
        return f"TIME({int(h)},{int(m_)},0)"

    grupos = OrderedDict()
    for f, dias, res in sorted(dados, key=lambda x: x[0]["nome"]):
        letra = (f["nome"].strip()[:1] or "#").upper()
        grupos.setdefault(letra, []).append((f, dias, res))

    cab_bloco = ["Data", "Entrada", "Saída alm.", "Volta alm.", "Saída", "H-Trab.", "H-Dia", "H-Débito",
                 "Extra 50%", "Extra 100%", "Situação"]
    NCOL = len(cab_bloco)       # 11 colunas por funcionário
    ESP = 2                     # colunas de margem entre os dois funcionários
    ALTURA = 44                 # linhas por bloco (inclui a margem de baixo)
    refs = {}

    for letra, lista in grupos.items():
        ws = wb.create_sheet(letra)
        ws.sheet_view.showGridLines = False
        for idx, (f, dias, res) in enumerate(lista):
            cfg = f["cfg"]
            lado = idx % 2
            col0 = 2 + lado * (NCOL + ESP)          # começa na coluna B (A é margem)
            lin0 = 2 + (idx // 2) * ALTURA          # linha 1 é margem
            L = lambda k: get_column_letter(col0 + k)  # noqa: E731
            cA, cB, cC, cD, cE, cF, cG, cH, cI, cJ, cK = (L(k) for k in range(NCOL))
            rt = lin0 + 35             # linha dos valores totais
            r_par = lin0 + 38          # parâmetros (tolerâncias, diária)
            TM = f"${cK}${r_par}"      # tolerância por marcação (min)
            TD = f"${cK}${r_par + 1}"  # tolerância no dia (min)
            SB = f"${cK}${r_par + 2}"  # sábado conta nas diárias? (Sim/Não)

            # ---- cabeçalho ----
            ws.cell(lin0, col0, "Funcionário:").font = negrito
            ws.cell(lin0, col0 + 1, f["nome"]).font = Font(bold=True, size=12)
            ws.merge_cells(f"{cB}{lin0}:{cF}{lin0}")
            ws.cell(lin0, col0 + 7, "Matrícula:").font = negrito
            ws.cell(lin0, col0 + 8, f.get("matricula") or "")
            ws.cell(lin0 + 1, col0, "Função:").font = negrito
            ws.cell(lin0 + 1, col0 + 1, f.get("funcao") or "")
            ws.merge_cells(f"{cB}{lin0 + 1}:{cF}{lin0 + 1}")
            ws.cell(lin0 + 1, col0 + 7, "CPF:").font = negrito
            ws.cell(lin0 + 1, col0 + 8, _cpf(f["ident"]))
            for k, t in enumerate(cab_bloco):
                cel = ws.cell(lin0 + 2, col0 + k, t)
                cel.font = Font(bold=True, color="FFFFFF"); cel.fill = escuro; cel.border = borda
                cel.alignment = centro

            # ---- dias ----
            pri = lin0 + 3
            for i, d in enumerate(dias):
                r = pri + i
                m = d.marcacoes
                quatro = list(d.pos)
                ws.cell(r, col0, dt.datetime.combine(d.data, dt.time())).number_format = 'ddd, dd/mm'
                for k, q in enumerate(quatro):
                    ws.cell(r, col0 + 1 + k, hora_txt(q)).number_format = "hh:mm"
                j = d.jornada or {"trabalha": False}
                prev_formula = None
                if d.previsto and j.get("trabalha"):
                    prev_formula = (f"=({T(j['saida_almoco'])}-{T(j['entrada'])})"
                                    f"+({T(j['saida'])}-{T(j['volta_almoco'])})")
                tem = [bool(q) for q in quatro]
                n = 4 if all(tem) else (2 if tem[0] and tem[3] and not tem[1] and not tem[2] else 0)
                if n == 4:
                    trab_formula = f"=({cC}{r}-{cB}{r})+({cE}{r}-{cD}{r})"
                elif n == 2:
                    iv = None
                    if cfg.get("pre_assinalado", True) and j.get("trabalha") is not None and j.get("saida_almoco"):
                        if hm_(j["volta_almoco"]) > hm_(j["saida_almoco"]):
                            iv = f"({T(j['volta_almoco'])}-{T(j['saida_almoco'])})"
                    if iv:
                        trab_formula = f"=IF({cE}{r}-{cB}{r}>TIME(6,0,0),{cE}{r}-{cB}{r}-{iv},{cE}{r}-{cB}{r})"
                    else:
                        trab_formula = f"={cE}{r}-{cB}{r}"
                else:
                    trab_formula = None

                cF_, cG_, cH_, cI_, cJ_ = (ws.cell(r, col0 + k) for k in (5, 6, 7, 8, 9))
                especial = d.situacao in ("Antes da admissão", "Desligado")
                if especial or (not m and not d.falta):
                    pass                                   # nada a calcular
                elif d.falta:
                    cG_.value = prev_formula or hora(d.previsto)
                    cH_.value = "FALTA"
                elif d.abonado or d.incompleto or trab_formula is None:
                    # o programa decidiu o dia (abono, batida faltando ou mais de 4 batidas)
                    cF_.value = hora(d.trabalhado) if d.trabalhado else None
                    cG_.value = hora(d.previsto) if d.previsto else None
                    if d.extra50:
                        cI_.value = hora(d.extra50)
                    if d.extra100:
                        cJ_.value = hora(d.extra100)
                    if d.debito:
                        cH_.value = hora(d.debito)
                elif d.domingo_feriado_trab:
                    cF_.value = trab_formula
                    cJ_.value = f"={cF}{r}"            # domingo/feriado: tudo a 100%
                elif not d.previsto:
                    cF_.value = trab_formula               # trabalhou em dia de folga: tudo é extra
                    cI_.value = f"={cF}{r}"
                else:
                    cF_.value = trab_formula
                    cG_.value = prev_formula
                    # tolerância (CLT art. 58 §1º e Súmula 366 TST): cada marcação até TM minutos
                    # e a soma das variações até TD minutos -> o dia fica sem extra e sem débito
                    pares = [(cB, j["entrada"]), (cE, j["saida"])]
                    if n == 4:
                        pares = [(cB, j["entrada"]), (cC, j["saida_almoco"]), (cD, j["volta_almoco"]),
                                 (cE, j["saida"])]
                    desv = [f"ROUND(ABS({col}{r}-{T(h)})*1440,0)" for col, h in pares]
                    ok = f"AND(MAX({','.join(desv)})<={TM},{'+'.join(desv)}<={TD})"
                    dif = f"ROUND(({cF}{r}-{cG}{r})*1440,0)"
                    cI_.value = f"=IF({ok},0,MAX({dif},0)/1440)"
                    cH_.value = f"=IF({ok},0,MAX(-{dif},0)/1440)"
                for cel in (cF_, cG_, cH_, cI_, cJ_):
                    cel.number_format = '[h]:mm;-[h]:mm;""'   # zero fica em branco
                sit_txt = d.situacao
                if d.desconsideradas:
                    ws.cell(r, col0 + 10).comment = None
                ws.cell(r, col0 + 10, sit_txt)
                if d.desconsideradas:
                    from openpyxl.comments import Comment
                    ws.cell(r, col0 + 10).comment = Comment(
                        "Desconsideradas: " + ", ".join(d.desconsideradas), "PontoObra")
                fundo = None
                if d.falta:
                    fundo = p_falta
                elif d.incompleto:
                    fundo = p_inc
                elif d.abonado:
                    fundo = p_abono
                elif d.feriado:
                    fundo = p_fer
                elif d.data.weekday() >= 5:
                    fundo = p_fds
                for k in range(NCOL):
                    cel = ws.cell(r, col0 + k)
                    cel.border = borda
                    cel.alignment = Alignment(horizontal="center", vertical="center", shrink_to_fit=True) \
                        if k == NCOL - 1 else centro
                    if fundo:
                        cel.fill = fundo
                    if especial:
                        cel.font = Font(color="999999")
            ult = pri + len(dias) - 1
            faixa = lambda c_: f"{c_}{pri}:{c_}{ult}"  # noqa: E731

            # ---- totais (fórmulas) ----
            tot_cab = ["Mês", "H-Extras", "H-Extra 100%", "H-Débito", "H-Receb.", "Saldo (h)", "D-Dom.", "Faltas",
                       "Dias trab.", "Diárias", "Incompletos"]
            tot_val = [
                info["mes_nome"].upper(),
                f"=SUM({faixa(cI)})",
                f"=SUM({faixa(cJ)})",
                f"=SUM({faixa(cH)})",
                f"=IF({cB}{rt}-{cD}{rt}>=0,{cB}{rt}-{cD}{rt},\"DÉBITO\")",
                f"=ROUND(({cB}{rt}-{cD}{rt})*24,2)",
                f"=COUNTIF({faixa(cK)},\"*(dom.)\")+COUNTIF({faixa(cK)},\"*(fer.)\")",
                f"=COUNTIF({faixa(cH)},\"FALTA\")",
                f"=SUMPRODUCT(--((ISNUMBER({faixa(cB)})+ISNUMBER({faixa(cE)}))>0))",
                f"=SUMPRODUCT(--((ISNUMBER({faixa(cB)})+ISNUMBER({faixa(cE)}))>0),--(WEEKDAY({faixa(cA)},2)<=IF({SB}=\"Sim\",6,5)),"
                f"--(RIGHT({faixa(cK)},6)<>\"(fer.)\"),--ISNA(MATCH({faixa(cK)},{{\"Atestado\",\"Falta justificada\",\"Férias\",\"Folga/Compensação\"}},0)))",
                f"=COUNTIF({faixa(cK)},\"Incompleto*\")",
            ]
            for k, (t, v) in enumerate(zip(tot_cab, tot_val)):
                a = ws.cell(rt - 1, col0 + k, t)
                a.font = negrito; a.fill = cinza; a.border = borda; a.alignment = centro
                b = ws.cell(rt, col0 + k, v)
                b.border = borda; b.alignment = centro; b.fill = laranja; b.font = negrito
                if k in (1, 2, 3, 4):
                    b.number_format = HORA
                if k == 5:
                    b.number_format = '+0.00;-0.00;0.00'

            # ---- assinatura e parâmetros ----
            ws.cell(r_par, col0, "Assinatura:").font = negrito
            ws.cell(r_par + 1, col0, info["assinatura"] + ":").font = negrito
            ws.cell(r_par + 2, col0, "Data:").font = negrito
            ws.cell(r_par + 2, col0 + 1, "          /          /")
            for k_, (rot, val) in enumerate([("Tolerância por marcação (min):", int(cfg.get("tol_marcacao", 5))),
                                             ("Tolerância no dia (min):", int(cfg.get("tol_diaria", 10))),
                                             ("Sábado conta nas diárias:", "Sim" if (cfg.get("sabado_diaria") or cfg["jornada"]["5"].get("trabalha")) else "Não")]):
                lb = ws.cell(r_par + k_, col0 + 7, rot)
                lb.font = Font(italic=True, color="666666", size=9)
                lb.alignment = Alignment(horizontal="right")
                v = ws.cell(r_par + k_, col0 + 10, val)
                v.alignment = centro; v.border = borda; v.font = Font(color="666666", size=9)

            # ---- moldura em volta do espelho ----
            topo, base = lin0, r_par + 2
            for rr in range(topo, base + 1):
                for kk in range(NCOL):
                    cel = ws.cell(rr, col0 + kk)
                    b0 = cel.border
                    cel.border = Border(
                        left=grosso if kk == 0 else b0.left,
                        right=grosso if kk == NCOL - 1 else b0.right,
                        top=grosso if rr == topo else b0.top,
                        bottom=grosso if rr == base else b0.bottom)
            refs[f["ident"]] = (letra, rt, col0, lin0)

        larguras = [12, 8.5, 9.5, 9.5, 8.5, 8.5, 8, 9, 10, 11, 17]
        ws.column_dimensions["A"].width = 2
        for lado in range(2):
            for k, w in enumerate(larguras):
                ws.column_dimensions[get_column_letter(2 + lado * (NCOL + ESP) + k)].width = w
            if lado == 0:
                for e in range(ESP):
                    ws.column_dimensions[get_column_letter(2 + NCOL + e)].width = 3
        ws.sheet_view.zoomScale = 90
        ws.page_setup.orientation = "landscape"
        ws.page_setup.paperSize = ws.PAPERSIZE_A4
        ws.sheet_properties.pageSetUpPr.fitToPage = True
        ws.page_setup.fitToWidth = 1
        ws.page_setup.fitToHeight = 0

    # ---- MENU ----
    menu.sheet_view.showGridLines = False
    menu["B1"] = f"{info['empresa']}  —  {info['mes_nome']} de {info['ano']}"
    menu["B1"].font = Font(bold=True, size=13)
    cab = ["#", "FUNCIONÁRIOS", "FUNÇÃO", "BUSCAR", "HORA EXTRA", "HORA EXTRA 100%", "DIAS TRAB.",
           "DIÁRIAS", "DOM./FER.", "FALTAS", "DÉBITO", "SALDO", "SALDO (h)", "SOMA H"]
    for k, t in enumerate(cab, start=1):
        c = menu.cell(3, k, t)
        c.font = Font(bold=True, color="FFFFFF"); c.fill = escuro; c.border = borda; c.alignment = centro
    linha = 4
    for n, (f, dias, res) in enumerate(sorted(dados, key=lambda x: x[0]["nome"]), start=1):
        aba, rt, col0, lin0 = refs[f["ident"]]
        L = lambda k: get_column_letter(col0 + k)  # noqa: E731
        ref = lambda k: f"='{aba}'!{L(k)}{rt}"  # noqa: E731
        menu.cell(linha, 1, n)
        menu.cell(linha, 2, f["nome"])
        menu.cell(linha, 3, f.get("funcao") or "")
        ir = menu.cell(linha, 4, "IR")
        ir.hyperlink = Hyperlink(ref=ir.coordinate, location=f"'{aba}'!{L(0)}{lin0}")
        ir.font = Font(color="0563C1", underline="single")
        menu.cell(linha, 5, ref(1)).number_format = HORA
        menu.cell(linha, 6, ref(2)).number_format = HORA
        menu.cell(linha, 7, ref(8))
        menu.cell(linha, 8, ref(9))
        menu.cell(linha, 9, ref(6))
        menu.cell(linha, 10, ref(7))
        menu.cell(linha, 11, ref(3)).number_format = HORA
        menu.cell(linha, 12, ref(4)).number_format = HORA
        menu.cell(linha, 13, ref(5)).number_format = '+0.00;-0.00;0.00'
        menu.cell(linha, 14, f"=E{linha}+F{linha}").number_format = HORA
        for k in range(1, len(cab) + 1):
            menu.cell(linha, k).border = borda
            menu.cell(linha, k).alignment = esquerda if k in (2, 3) else centro
            if n % 2 == 0:
                menu.cell(linha, k).fill = PatternFill("solid", fgColor="F5F6F8")
        linha += 1
    for k, w in enumerate([6, 34, 22, 10, 14, 19, 13, 11, 12, 10, 12, 12, 12, 12], start=1):
        menu.column_dimensions[get_column_letter(k)].width = w
    menu.freeze_panes = "A4"
    menu.page_setup.orientation = "landscape"
    menu.page_setup.paperSize = menu.PAPERSIZE_A4
    menu.sheet_properties.pageSetUpPr.fitToPage = True
    menu.page_setup.fitToWidth = 1
    menu.page_setup.fitToHeight = 0
    wb.save(caminho)


def hm_(txt):
    h, m = txt.split(":")
    return int(h) * 60 + int(m)
