"""Controle de Ponto — lê o AFD do relógio, calcula as horas e organiza por funcionário."""
from __future__ import annotations

import copy
import datetime as dt
import os
import re
import sys

from PySide6.QtCore import Qt, QTime, QDate, Signal, QLocale, QThread
from PySide6.QtGui import QAction, QColor, QFont, QBrush
from PySide6.QtWidgets import (
    QApplication, QMainWindow, QWidget, QVBoxLayout, QHBoxLayout, QGridLayout, QFormLayout,
    QLabel, QLineEdit, QListWidget, QListWidgetItem, QTabWidget, QTableWidget, QTableWidgetItem,
    QComboBox, QPushButton, QCheckBox, QTimeEdit, QSpinBox, QDateEdit, QDialog, QDialogButtonBox,
    QFileDialog, QMessageBox, QHeaderView, QGroupBox, QPlainTextEdit, QSplitter, QToolBar,
    QAbstractItemView, QFrame, QCalendarWidget, QDoubleSpinBox, QScrollArea, QSizePolicy,
)
from PySide6.QtGui import QPainter, QPen

import afd
import atualizador
import calc
import exportar
import tema
from versao import VERSAO
from calc import fmt, hm
from db import Banco, DIAS_SEMANA, SITUACOES, CFG_PADRAO

MESES = ["Janeiro", "Fevereiro", "Março", "Abril", "Maio", "Junho", "Julho", "Agosto",
         "Setembro", "Outubro", "Novembro", "Dezembro"]
DIA_CURTO = ["Seg", "Ter", "Qua", "Qui", "Sex", "Sáb", "Dom"]

# cores vêm do tema atual (tema.C)
C = tema.cor
RE_HORA = re.compile(r"^([01]?\d|2[0-3]):?([0-5]\d)$")


def pasta_programa():
    if getattr(sys, "frozen", False):
        return os.path.dirname(sys.executable)
    return os.path.dirname(os.path.abspath(__file__))


def pasta_dados():
    """Onde fica o ponto.db. No programa instalado: %LOCALAPPDATA%\\PontoObra
    (a pasta do programa é trocada a cada atualização). Rodando pelo código: a própria pasta."""
    if getattr(sys, "frozen", False):
        base = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
        p = os.path.join(base, "PontoObra")
        os.makedirs(p, exist_ok=True)
        return p
    return pasta_programa()


def caminho_db():
    return os.path.join(pasta_dados(), "ponto.db")


def dec(minutos: int, sinal=False) -> str:
    """Horas em número decimal: 50:30 -> 50,50."""
    v = minutos / 60
    txt = f"{abs(v):.2f}".replace(".", ",")
    if v < 0:
        return "-" + txt
    return ("+" if sinal and v > 0 else "") + txt


def norm_hora(txt: str) -> str | None:
    m = RE_HORA.match(txt.strip())
    if not m:
        return None
    return f"{int(m.group(1)):02d}:{m.group(2)}"


def item(txt="", editavel=False, alinhar=Qt.AlignCenter):
    it = QTableWidgetItem(txt)
    it.setTextAlignment(alinhar | Qt.AlignVCenter)
    if not editavel:
        it.setFlags(it.flags() & ~Qt.ItemIsEditable)
    return it


def botoes_pt(bb: QDialogButtonBox):
    nomes = {QDialogButtonBox.Save: "Salvar", QDialogButtonBox.Cancel: "Cancelar", QDialogButtonBox.Ok: "OK"}
    for k, v in nomes.items():
        b = bb.button(k)
        if b:
            b.setText(v)
    return bb


def cartao() -> QFrame:
    f = QFrame()
    f.setObjectName("cartao")
    return f


def time_edit(txt="07:00"):
    w = QTimeEdit(QTime.fromString(txt, "HH:mm"))
    w.setDisplayFormat("HH:mm")
    w.setMinimumWidth(92)
    w.setMaximumWidth(110)
    return w


# ======================================================================
#  Jornada semanal (usada no cadastro do funcionário e no padrão da empresa)
# ======================================================================
class JornadaWidget(QWidget):
    mudou = Signal()

    def __init__(self):
        super().__init__()
        g = QGridLayout(self)
        g.setContentsMargins(0, 0, 0, 0)
        g.setHorizontalSpacing(14)
        g.setVerticalSpacing(8)
        for c, t in enumerate(["Dia", "Trabalha", "Entrada", "Saída almoço", "Volta almoço", "Saída", "Horas"]):
            lb = QLabel(t)
            lb.setObjectName("textoFraco")
            lb.setStyleSheet("font-weight:700; font-size:9pt")
            g.addWidget(lb, 0, c, alignment=Qt.AlignCenter if c == 1 else Qt.AlignLeft)
        self.linhas = []
        for d in range(7):
            chk = QCheckBox()
            campos = [time_edit() for _ in range(4)]
            total = QLabel()
            g.addWidget(QLabel(DIAS_SEMANA[d]), d + 1, 0)
            g.addWidget(chk, d + 1, 1, alignment=Qt.AlignCenter)
            for i, c in enumerate(campos):
                g.addWidget(c, d + 1, 2 + i)
                c.timeChanged.connect(self._atualizar)
            g.addWidget(total, d + 1, 6)
            chk.toggled.connect(self._atualizar)
            self.linhas.append((chk, campos, total))
        self.lb_semana = QLabel()
        g.addWidget(self.lb_semana, 8, 0, 1, 7)
        g.setColumnStretch(7, 1)
        g.setRowMinimumHeight(8, 34)

    def set(self, jornada: dict):
        for d, (chk, campos, _) in enumerate(self.linhas):
            j = jornada[str(d)]
            chk.setChecked(bool(j["trabalha"]))
            for c, k in zip(campos, ["entrada", "saida_almoco", "volta_almoco", "saida"]):
                c.setTime(QTime.fromString(j[k], "HH:mm"))
        self._atualizar()

    def get(self) -> dict:
        out = {}
        for d, (chk, campos, _) in enumerate(self.linhas):
            vals = [c.time().toString("HH:mm") for c in campos]
            out[str(d)] = {"trabalha": chk.isChecked(), "entrada": vals[0], "saida_almoco": vals[1],
                           "volta_almoco": vals[2], "saida": vals[3]}
        return out

    def _atualizar(self):
        semana = 0
        for chk, campos, total in self.linhas:
            for c in campos:
                c.setEnabled(chk.isChecked())
            if chk.isChecked():
                e, sa, va, s = (hm(c.time().toString("HH:mm")) for c in campos)
                m = max(sa - e, 0) + max(s - va, 0)
                semana += m
                total.setText(fmt(m) or "00:00")
            else:
                total.setText("folga")
        aviso = "" if semana <= 44 * 60 else "  <span style='color:#b00'>— acima de 44h semanais (CF art. 7º XIII)</span>"
        self.lb_semana.setText(f"Total semanal: <b>{fmt(semana) or '00:00'}</b>{aviso}")
        self.mudou.emit()


class RegrasWidget(QWidget):
    def __init__(self):
        super().__init__()
        f = QFormLayout(self)
        f.setContentsMargins(0, 0, 0, 0)
        f.setVerticalSpacing(10)
        f.setHorizontalSpacing(14)
        self.tol_m = QSpinBox(); self.tol_m.setRange(0, 60); self.tol_m.setSuffix(" min")
        self.tol_d = QSpinBox(); self.tol_d.setRange(0, 120); self.tol_d.setSuffix(" min")
        self.janela = QSpinBox(); self.janela.setRange(0, 60); self.janela.setSuffix(" min")
        self.pre = QCheckBox("Quando houver só 2 batidas, descontar o almoço previsto (intervalo pré-assinalado)")
        self.sabado = QCheckBox("Contar sábados trabalhados nas diárias mesmo quando o sábado não faz parte da jornada")
        for w_ in (self.tol_m, self.tol_d, self.janela):
            w_.setMinimumWidth(100); w_.setMaximumWidth(120)
        f.addRow("Tolerância por marcação:", self.tol_m)
        f.addRow("Tolerância máxima no dia:", self.tol_d)
        f.addRow("Batida repetida se dentro de:", self.janela)
        f.addRow("", self.pre)
        f.addRow("Diárias:", self.sabado)
        lin_alm = QHBoxLayout()
        self.alm_ini = time_edit("11:00"); self.alm_fim = time_edit("13:00")
        self.alm_tol = QSpinBox(); self.alm_tol.setRange(0, 120); self.alm_tol.setSuffix(" min")
        self.alm_tol.setMinimumWidth(100); self.alm_tol.setMaximumWidth(120)
        lin_alm.addWidget(QLabel("de")); lin_alm.addWidget(self.alm_ini); lin_alm.addWidget(QLabel("até"))
        lin_alm.addWidget(self.alm_fim); lin_alm.addWidget(QLabel("  tolerância")); lin_alm.addWidget(self.alm_tol)
        lin_alm.addStretch()
        f.addRow("Horário do almoço:", lin_alm)
        nota_alm = QLabel("A primeira batida do dia é a entrada e a última é a saída (com uma batida só: antes do "
                          "meio-dia é entrada, depois é saída). As do meio só valem como almoço dentro desse horário; "
                          "fora dele são desconsideradas e vão para as Observações.")
        nota_alm.setWordWrap(True); nota_alm.setObjectName("textoFraco")
        f.addRow("", nota_alm)
        nota = QLabel("Diárias: dias trabalhados de segunda a sexta, mais o sábado quando ele faz parte da jornada; "
                      "domingos e feriados trabalhados ficam em “Dom./feriados”. "
                      "CLT art. 58 §1º: até 5 min por marcação e 10 min no dia não contam como extra "
                      "nem como desconto. Passando disso, conta o tempo todo (Súmula 366 do TST). "
                      "Convenção coletiva pode prever outra tolerância.")
        nota.setWordWrap(True)
        nota.setObjectName("textoFraco")
        f.addRow("", nota)

    def set(self, cfg):
        self.tol_m.setValue(int(cfg["tol_marcacao"]))
        self.tol_d.setValue(int(cfg["tol_diaria"]))
        self.janela.setValue(int(cfg["janela_duplicada"]))
        self.pre.setChecked(bool(cfg["pre_assinalado"]))
        self.sabado.setChecked(bool(cfg.get("sabado_diaria", False)))
        self.alm_ini.setTime(QTime.fromString(cfg.get("almoco_ini", "11:00"), "HH:mm"))
        self.alm_fim.setTime(QTime.fromString(cfg.get("almoco_fim", "13:00"), "HH:mm"))
        self.alm_tol.setValue(int(cfg.get("almoco_tol", 30)))

    def get(self):
        return {"tol_marcacao": self.tol_m.value(), "tol_diaria": self.tol_d.value(),
                "janela_duplicada": self.janela.value(), "pre_assinalado": self.pre.isChecked(),
                "sabado_diaria": self.sabado.isChecked(),
                "almoco_ini": self.alm_ini.time().toString("HH:mm"),
                "almoco_fim": self.alm_fim.time().toString("HH:mm"), "almoco_tol": self.alm_tol.value()}


# ======================================================================
#  Edição de um dia
# ======================================================================
class DiaDialog(QDialog):
    def __init__(self, parent, func, dia: calc.Dia, originais: list[str], ajuste: dict):
        super().__init__(parent)
        self.setWindowTitle(f"{func['nome']} — {dia.data:%d/%m/%Y} ({DIAS_SEMANA[dia.data.weekday()]})")
        self.resultado = None
        lay = QVBoxLayout(self)

        orig = ", ".join(h for h in originais if h) if any(originais) else "nenhuma"
        lay.addWidget(QLabel(f"Batidas do relógio (já organizadas): <b>{orig}</b>"))
        extras = dia.descartadas + dia.desconsideradas
        if extras:
            lb = QLabel("Desconsideradas: " + ", ".join(extras) + " — veja o motivo nas observações do dia.")
            lb.setWordWrap(True)
            lay.addWidget(lb)

        gb = QGroupBox("Marcações usadas no cálculo")
        gl = QHBoxLayout(gb)
        self.campos = []
        for i, rot in enumerate(["Entrada", "Saída almoço", "Volta almoço", "Saída"]):
            v = QVBoxLayout()
            v.addWidget(QLabel(rot))
            le = QLineEdit(dia.pos[i])
            le.setPlaceholderText("--:--")
            le.setMaximumWidth(80)
            v.addWidget(le)
            gl.addLayout(v)
            self.campos.append(le)

        def restaurar():
            for i, c in enumerate(self.campos):
                c.setText(originais[i] if i < len(originais) else "")
        bt_rest = QPushButton("Voltar às do relógio")
        bt_rest.clicked.connect(restaurar)
        gl.addWidget(bt_rest, alignment=Qt.AlignBottom)
        lay.addWidget(gb)
        self.originais = list(originais) if originais else ["", "", "", ""]

        if dia.pendencias or dia.conferido:
            pend = "<br>".join("• " + p for p in dia.pendencias) or "Nenhuma pendência em aberto."
            lb_p = QLabel(f"<b>Pendências:</b><br>{pend}"); lb_p.setWordWrap(True)
            lay.addWidget(lb_p)
            self.chk_conf = QCheckBox("Pendências deste dia resolvidas (não precisam de correção)")
            self.chk_conf.setChecked(bool(ajuste.get("conferido")))
            lay.addWidget(self.chk_conf)
        else:
            self.chk_conf = None
        if dia.obs:
            lb_o = QLabel("Avisos: " + "; ".join(dia.obs)); lb_o.setWordWrap(True); lb_o.setObjectName("textoFraco")
            lay.addWidget(lb_o)
        f = QFormLayout()
        self.sit = QComboBox()
        self.sit.addItems([s or "(automático)" for s in SITUACOES])
        self.sit.setCurrentIndex(SITUACOES.index(ajuste.get("situacao", "")) if ajuste.get("situacao", "") in SITUACOES else 0)
        f.addRow("Situação do dia:", self.sit)
        self.obs = QPlainTextEdit(ajuste.get("obs", ""))
        self.obs.setMaximumHeight(60)
        f.addRow("Observação:", self.obs)

        lay.addLayout(f)

        jgb = QGroupBox("Horário diferente só neste dia")
        jgb.setCheckable(True)
        jdia = ajuste.get("jornada") or func["cfg"]["jornada"][str(dia.data.weekday())]
        jgb.setChecked(bool(ajuste.get("jornada")))
        jl = QHBoxLayout(jgb)
        self.j_trab = QCheckBox("Trabalha")
        self.j_trab.setChecked(bool(jdia["trabalha"]))
        jl.addWidget(self.j_trab)
        self.j_campos = []
        for k, r in zip(["entrada", "saida_almoco", "volta_almoco", "saida"],
                        ["Entrada", "Saída alm.", "Volta alm.", "Saída"]):
            jl.addWidget(QLabel(r))
            te = time_edit(jdia[k])
            jl.addWidget(te)
            self.j_campos.append(te)
        self.jgb = jgb
        lay.addWidget(jgb)

        bb = botoes_pt(QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel))
        bb.accepted.connect(self._ok)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)

    def _ok(self):
        pos = []
        for c in self.campos:
            t = c.text().strip()
            if not t:
                pos.append("")
                continue
            h = norm_hora(t)
            if not h:
                QMessageBox.warning(self, "Horário inválido", f"“{t}” não é um horário válido (use HH:MM).")
                return
            pos.append(h)
        batidas = None if pos == self.originais else {"pos": pos}
        jornada = None
        if self.jgb.isChecked():
            v = [c.time().toString("HH:mm") for c in self.j_campos]
            jornada = {"trabalha": self.j_trab.isChecked(), "entrada": v[0], "saida_almoco": v[1],
                       "volta_almoco": v[2], "saida": v[3]}
        self.resultado = {"batidas": batidas, "situacao": SITUACOES[self.sit.currentIndex()],
                          "obs": self.obs.toPlainText().strip(), "jornada": jornada,
                          "conferido": self.chk_conf.isChecked() if self.chk_conf else None}
        self.accept()


# ======================================================================
#  Página do funcionário
# ======================================================================
COLS = ["Data", "Dia", "Entrada", "S. alm.", "V. alm.", "Saída", "Desc.", "Previsto",
        "Trab.", "50%", "100%", "Débito", "Situação", "Obs."]
LARG = [80, 0, 56, 62, 62, 56, 0, 58, 54, 54, 54, 56, 90]


class TabelaAjustavel(QTableWidget):
    """Tabela que ajusta a altura das linhas para caber o mês inteiro sem rolar."""

    def __init__(self, *a, minimo=18, maximo=32):
        super().__init__(*a)
        self.minimo, self.maximo = minimo, maximo
        self.verticalHeader().setSectionResizeMode(QHeaderView.Fixed)
        self.verticalHeader().setMinimumSectionSize(12)

    def ajustar(self):
        n = max(self.rowCount(), 1)
        disp = self.viewport().height()
        h = max(self.minimo, min(self.maximo, disp // n))
        self.verticalHeader().setDefaultSectionSize(h)

    def resizeEvent(self, ev):
        super().resizeEvent(ev)
        self.ajustar()

    def showEvent(self, ev):
        super().showEvent(ev)
        from PySide6.QtCore import QTimer
        QTimer.singleShot(0, self.ajustar)


class EspelhoPage(QWidget):
    """Folha de ponto do funcionário no mês: tabela com o mês inteiro + resumo ao lado."""
    alterado = Signal()
    editar_cadastro = Signal(str)

    def __init__(self, app_win):
        super().__init__()
        self.win = app_win
        self.func = None
        self.dias = []
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(10)

        self.tabela = TabelaAjustavel(0, len(COLS), minimo=16)
        self.tabela.setObjectName("espelho")
        self.tabela.setShowGrid(True)
        self.tabela.setHorizontalHeaderLabels(COLS)
        self.tabela.verticalHeader().setVisible(False)
        self.tabela.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.tabela.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self.tabela.setEditTriggers(QAbstractItemView.DoubleClicked | QAbstractItemView.EditKeyPressed
                                    | QAbstractItemView.AnyKeyPressed)
        hh = self.tabela.horizontalHeader()
        hh.setFixedHeight(26)
        for c, w_ in enumerate(LARG):
            hh.setSectionResizeMode(c, QHeaderView.Interactive)
            if w_:
                hh.resizeSection(c, w_)
        hh.setSectionResizeMode(len(COLS) - 1, QHeaderView.Stretch)
        hh.setMinimumSectionSize(30)
        self.tabela.setColumnHidden(1, True)   # o dia da semana já aparece junto da data
        self.tabela.setWordWrap(False)
        self.tabela.itemChanged.connect(self._celula_editada)
        self.tabela.cellDoubleClicked.connect(self._duplo_clique)
        lay.addWidget(self.tabela, 1)

        # ---- painel lateral com o resumo ----
        painel = QFrame(); painel.setObjectName("painelResumo"); painel.setFixedWidth(214)
        pl = QVBoxLayout(painel); pl.setContentsMargins(16, 14, 16, 12); pl.setSpacing(3)
        self.titulo = QLabel(); self.titulo.setObjectName("nomeFunc"); self.titulo.setWordWrap(True)
        self.sub = QLabel(); self.sub.setObjectName("textoFraco"); self.sub.setWordWrap(True)
        pl.addWidget(self.titulo); pl.addWidget(self.sub)
        b_cad = QPushButton("Editar cadastro e jornada →"); b_cad.setObjectName("link")
        b_cad.setCursor(Qt.PointingHandCursor)
        b_cad.clicked.connect(lambda: self.func and self.editar_cadastro.emit(self.func["ident"]))
        pl.addWidget(b_cad, alignment=Qt.AlignLeft)
        b_pdf = QPushButton("Exportar PDF"); b_pdf.setObjectName("primario")
        b_pdf.setCursor(Qt.PointingHandCursor)
        b_pdf.clicked.connect(lambda: self.func and self.win.exportar_pdf_funcionario(self.func, self.dias, self.resumo))
        pl.addSpacing(4)
        pl.addWidget(b_pdf)
        pl.addSpacing(6)
        self.valores = {}
        grade = QGridLayout(); grade.setVerticalSpacing(5); grade.setHorizontalSpacing(8)
        itens = [("dias", "Dias trab."), ("faltas", "Faltas"), ("incompletos", "Incompletos"),
                 ("abonados", "Abonados"), None, ("previsto", "Previsto"), ("trabalhado", "Trabalhado"),
                 ("extra50", "Extra 50%"), ("extra100", "Extra 100%"), ("domfer", "Dom./feriados"),
                 ("diarias", "Diárias"), ("debito", "Débito"), ("pend", "Pendências"), None,
                 ("saldo", "Saldo do mês"), ("saldo_dec", "Saldo em horas")]
        r = 0
        for it_ in itens:
            if it_ is None:
                ln = QFrame(); ln.setObjectName("linhaResumo")
                grade.addWidget(ln, r, 0, 1, 2)
            else:
                k, rot = it_
                lb = QLabel(rot); lb.setObjectName("rotuloResumo")
                v = QLabel("—"); v.setObjectName("valorResumo"); v.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
                grade.addWidget(lb, r, 0); grade.addWidget(v, r, 1)
                self.valores[k] = v
                self.valores["_rot_" + k] = lb
            r += 1
        pl.addLayout(grade)
        pl.addStretch()
        leg = QLabel()
        leg.setObjectName("textoFraco"); leg.setWordWrap(True)
        self.legenda = leg
        pl.addWidget(leg)
        lay.addWidget(painel)

    def _legenda(self):
        def q(c):
            return f"<span style='background:{tema.C[c]}'>&nbsp;&nbsp;&nbsp;&nbsp;</span>"
        self.legenda.setText(
            f"<div style='font-size:8.5pt; line-height:150%'>{q('falta')} falta &nbsp; {q('incompleto')} incompleto<br>"
            f"{q('abonado')} abonado &nbsp; {q('feriado')} feriado<br>"
            f"<span style='color:{tema.C['editado']}'><i>azul</i></span> = ajustado à mão<br><br>"
            "Dois cliques num horário corrigem direto; nas outras colunas abrem o dia.</div>")

    def carregar(self, ident):
        self.func = self.win.banco.funcionario(ident)
        f = self.func
        self.titulo.setText(f["nome"])
        partes = [f"CPF {f['ident']}"]
        if f["funcao"]:
            partes.append(f["funcao"])
        if f["matricula"]:
            partes.append(f"Matrícula {f['matricula']}")
        self.sub.setText("\n".join(partes))
        self.recalcular()

    def limpar(self):
        self.func = None
        self.dias = []
        self.tabela.setRowCount(0)
        self.titulo.setText("Nenhum funcionário")
        self.sub.setText("Ninguém bateu ponto neste mês.")
        for k, v in self.valores.items():
            if not k.startswith("_rot_"):
                v.setText("—")

    def recalcular(self):
        if not self.func or not self.win.mes_atual:
            return
        ano, mes = self.win.mes_atual
        self.dias, self.resumo, self.originais = self.win.calcular(self.func, ano, mes)
        self._preencher()

    def _preencher(self):
        self._legenda()
        t = self.tabela
        t.blockSignals(True)
        t.setRowCount(len(self.dias))
        for r, d in enumerate(self.dias):
            wd = d.data.weekday()
            vals = [f"{DIA_CURTO[wd]}  {d.data:%d/%m}", DIA_CURTO[wd]]
            vals += list(d.pos)
            vals.append(", ".join(d.desconsideradas))
            vals += [fmt(d.previsto), fmt(d.trabalhado), fmt(d.extra50),
                     fmt(d.extra100), fmt(d.debito),
                     d.situacao, "; ".join(d.pendencias + ([d.obs_usuario] if d.obs_usuario else []))]
            fundo = None
            if d.falta:
                fundo = C("falta")
            elif d.incompleto:
                fundo = C("incompleto")
            elif d.abonado:
                fundo = C("abonado")
            elif d.feriado:
                fundo = C("feriado")
            elif wd >= 5:
                fundo = C("fim_semana")
            apagado = d.situacao in ("Antes da admissão", "Desligado", "")
            for c, v in enumerate(vals):
                editavel = 2 <= c <= 5 and d.situacao not in ("Antes da admissão", "Desligado")
                it = item(v, editavel, Qt.AlignLeft if c == len(COLS) - 1 else Qt.AlignCenter)
                if fundo:
                    it.setBackground(fundo)
                if editavel and d.editado:
                    it.setForeground(QBrush(C("editado")))
                    fnt = it.font(); fnt.setItalic(True); it.setFont(fnt)
                if c == 12 and d.falta:
                    fnt = it.font(); fnt.setBold(True); it.setFont(fnt)
                if apagado and c in (0, 12):
                    it.setForeground(QBrush(C("fraco")))
                if c == 13:
                    dica = d.pendencias + ([d.obs_usuario] if d.obs_usuario else [])
                    if d.obs:
                        dica += ["", "Avisos:"] + d.obs
                    it.setToolTip("\n".join(dica))
                    if d.pendencias:
                        it.setForeground(QBrush(C("acento")))
                t.setItem(r, c, it)
        t.setColumnHidden(6, True)   # desconsideradas aparecem na coluna Obs.
        t.blockSignals(False)
        t.ajustar()
        from PySide6.QtCore import QTimer
        QTimer.singleShot(0, t.ajustar)
        s = self.resumo
        z = lambda m: fmt(m) or "00:00"  # noqa: E731
        v = self.valores
        v["dias"].setText(str(s.dias_trabalhados))
        v["faltas"].setText(str(s.faltas))
        v["incompletos"].setText(str(s.incompletos))
        v["abonados"].setText(str(s.abonados))
        v["previsto"].setText(z(s.previsto))
        v["trabalhado"].setText(z(s.trabalhado))
        v["extra50"].setText(z(s.extra50))
        v["extra100"].setText(z(s.extra100))
        v["domfer"].setText(str(s.domingos_feriados))
        v["diarias"].setText(str(s.diarias))
        cfg_ = self.func["cfg"]
        sab = cfg_.get("sabado_diaria") or cfg_["jornada"]["5"].get("trabalha")
        v["diarias"].setToolTip("Dias trabalhados de segunda a " + ("sábado" if sab else "sexta")
                                + ", sem contar domingos e feriados")
        v["saldo_dec"].setText(dec(s.saldo, True) + " h")
        npend = sum(len(d.pendencias) for d in self.dias)
        v["pend"].setText(str(npend))
        v["pend"].setStyleSheet(f"color:{tema.C['acento']}" if npend else "")
        v["debito"].setText(z(s.debito))
        v["saldo"].setText(fmt(s.saldo, True) or "00:00")
        v["saldo"].setStyleSheet(f"color:{tema.C['positivo' if s.saldo >= 0 else 'negativo']}; font-size:14pt")
        v["faltas"].setStyleSheet(f"color:{tema.C['negativo']}" if s.faltas else "")
        v["incompletos"].setStyleSheet("color:#e0b43a" if s.incompletos else "")

    # ---------------- edição ----------------
    def _celula_editada(self, it: QTableWidgetItem):
        r = it.row()
        d = self.dias[r]
        pos = []
        for col in range(2, 6):
            x = self.tabela.item(r, col).text().strip()
            if not x:
                pos.append("")
                continue
            h = norm_hora(x)
            if not h:
                QMessageBox.warning(self, "Horário inválido", f"“{x}” não é um horário válido (use HH:MM).")
                self._preencher()
                return
            pos.append(h)
        aj = self.win.banco.ajustes(self.func["ident"], d.data, d.data).get(d.data, {})
        orig = self.originais.get(d.data, ["", "", "", ""])
        batidas = None if pos == list(orig) else {"pos": pos}
        self.win.banco.salvar_ajuste(self.func["ident"], d.data, batidas, aj.get("situacao", ""),
                                     aj.get("obs", ""), aj.get("jornada"))
        self.recalcular()
        self.alterado.emit()

    def _duplo_clique(self, r, c):
        if 2 <= c <= 5:
            return  # edição direta na célula
        d = self.dias[r]
        if d.situacao in ("Antes da admissão", "Desligado"):
            return
        aj = self.win.banco.ajustes(self.func["ident"], d.data, d.data).get(d.data, {})
        dlg = DiaDialog(self, self.func, d, self.originais.get(d.data, ["", "", "", ""]), aj)
        if dlg.exec() and dlg.resultado is not None:
            res = dlg.resultado
            self.win.banco.salvar_ajuste(self.func["ident"], d.data, res["batidas"], res["situacao"],
                                         res["obs"], res["jornada"], conferido=res["conferido"])
            self.recalcular()
            self.alterado.emit()

    def ir_para_dia(self, data: dt.date):
        for r, d in enumerate(self.dias):
            if d.data == data:
                self.tabela.selectRow(r)
                self.tabela.scrollToItem(self.tabela.item(r, 0))


class CadastroPage(QWidget):
    """Cadastro do funcionário: dados, jornada individual e regras."""
    alterado = Signal()

    def __init__(self, app_win):
        super().__init__()
        self.win = app_win
        self.func = None
        lay = QVBoxLayout(self)
        lay.setContentsMargins(18, 14, 18, 14)
        lay.setSpacing(4)
        self.titulo = QLabel(); self.titulo.setObjectName("nomeFunc")
        self.sub = QLabel(); self.sub.setObjectName("textoFraco")
        lay.addWidget(self.titulo); lay.addWidget(self.sub)
        lay.addSpacing(4)

        cad = QWidget()
        cl = QVBoxLayout(cad)
        cl.setContentsMargins(0, 0, 8, 0)
        cl.setSpacing(4)
        gb = QGroupBox("Dados do funcionário")
        f = QFormLayout(gb)
        f.setVerticalSpacing(10)
        f.setHorizontalSpacing(14)
        self.e_nome = QLineEdit()
        self.e_cpf = QLineEdit(); self.e_cpf.setReadOnly(True)
        self.e_mat = QLineEdit()
        self.e_funcao = QComboBox(); self.e_funcao.setEditable(True)
        self.e_funcao.lineEdit().setPlaceholderText("Escolha ou digite a função")
        self.e_funcao.currentTextChanged.connect(self._atualizar_origem)
        self.e_adm = QDateEdit(); self.e_adm.setCalendarPopup(True); self.e_adm.setDisplayFormat("dd/MM/yyyy")
        self.e_ativo = QCheckBox("Ativo")
        self.e_dem_chk = QCheckBox("Desligado em:")
        self.e_dem = QDateEdit(); self.e_dem.setCalendarPopup(True); self.e_dem.setDisplayFormat("dd/MM/yyyy")
        self.e_dem.setMaximumWidth(220)
        self.e_dem_chk.toggled.connect(self.e_dem.setEnabled)
        dem_l = QHBoxLayout(); dem_l.addWidget(self.e_dem_chk); dem_l.addWidget(self.e_dem); dem_l.addStretch()
        for w_ in (self.e_cpf, self.e_mat, self.e_adm):
            w_.setMaximumWidth(220)
        self.e_nome.setMaximumWidth(460); self.e_funcao.setMaximumWidth(460)
        f.addRow("Nome:", self.e_nome)
        f.addRow("CPF:", self.e_cpf)
        f.addRow("Matrícula:", self.e_mat)
        f.addRow("Função:", self.e_funcao)
        f.addRow("Admissão:", self.e_adm)
        f.addRow("", self.e_ativo)
        f.addRow("", dem_l)
        cl.addWidget(gb)
        go = QGroupBox("Jornada e regras")
        gol = QVBoxLayout(go)
        self.chk_funcao = QCheckBox("Usar a jornada e as regras da função")
        self.chk_funcao.toggled.connect(self._atualizar_origem)
        self.lb_origem = QLabel(); self.lb_origem.setObjectName("textoFraco"); self.lb_origem.setWordWrap(True)
        gol.addWidget(self.chk_funcao); gol.addWidget(self.lb_origem)
        cl.addWidget(go)
        self.gj = QGroupBox("Jornada")
        gjl = QVBoxLayout(self.gj)
        self.jornada = JornadaWidget()
        gjl.addWidget(self.jornada)
        cl.addWidget(self.gj)
        self.gr = QGroupBox("Regras")
        grl = QVBoxLayout(self.gr)
        self.regras = RegrasWidget()
        grl.addWidget(self.regras)
        cl.addWidget(self.gr)
        cl.addStretch()
        rolagem = QScrollArea(); rolagem.setWidgetResizable(True); rolagem.setWidget(cad)
        lay.addWidget(rolagem, 1)
        bl = QHBoxLayout()
        b_pad = QPushButton("Usar o padrão da empresa")
        b_pad.clicked.connect(self._usar_padrao)
        b_cop = QPushButton("Copiar esta jornada para outros…")
        b_cop.clicked.connect(self._copiar_para)
        b_salvar = QPushButton("Salvar")
        b_salvar.setDefault(True)
        b_salvar.clicked.connect(self._salvar)
        b_salvar.setObjectName("primario")
        b_salvar.setMinimumWidth(120)
        bl.addWidget(b_pad); bl.addWidget(b_cop); bl.addStretch(); bl.addWidget(b_salvar)
        lay.addSpacing(6)
        lay.addLayout(bl)

    def carregar(self, ident):
        self.func = self.win.banco.funcionario(ident)
        f = self.func
        self.titulo.setText(f["nome"])
        self.sub.setText(f"CPF {f['ident']}   ·   Matrícula: {f['matricula'] or '—'}   ·   Função: {f['funcao'] or '—'}")
        self.e_nome.setText(f["nome"])
        self.e_cpf.setText(f["ident"])
        self.e_mat.setText(f["matricula"])
        self.e_funcao.blockSignals(True)
        self.e_funcao.clear()
        self.e_funcao.addItems([""] + list(self.win.banco.funcoes().keys()))
        self.e_funcao.setCurrentText(f["funcao"] or "")
        self.e_funcao.blockSignals(False)
        self.chk_funcao.blockSignals(True)
        self.chk_funcao.setChecked(f["usar_funcao"])
        self.chk_funcao.blockSignals(False)
        self.e_adm.setDate(QDate.fromString(f["admissao"], "yyyy-MM-dd") if f["admissao"] else QDate.currentDate())
        self.e_ativo.setChecked(bool(f["ativo"]))
        dem = f.get("demissao") or ""
        self.e_dem_chk.setChecked(bool(dem))
        self.e_dem.setEnabled(bool(dem))
        self.e_dem.setDate(QDate.fromString(dem, "yyyy-MM-dd") if dem else QDate.currentDate())
        self._atualizar_origem()

    def _atualizar_origem(self, *_):
        """Mostra as regras da função (travadas) ou as próprias do funcionário (editáveis)."""
        if not self.func:
            return
        funcoes = self.win.banco.funcoes()
        fn = self.e_funcao.currentText().strip()
        usa = self.chk_funcao.isChecked() and fn in funcoes
        cfg = funcoes[fn] if usa else self.func["cfg_proprio"]
        self.jornada.set(cfg["jornada"])
        self.regras.set(cfg)
        self.gj.setEnabled(not usa)
        self.gr.setEnabled(not usa)
        if usa:
            self.lb_origem.setText(f"Seguindo a função “{fn}”. Para mudar a jornada de todos dessa função, "
                                   "vá em Cadastros → Funções. Desmarque acima para dar regras só a este funcionário.")
        elif self.chk_funcao.isChecked() and fn:
            self.lb_origem.setText(f"A função “{fn}” ainda não tem regras cadastradas, então valem as regras "
                                   "deste funcionário. Cadastre-a em Cadastros → Funções.")
        elif self.chk_funcao.isChecked():
            self.lb_origem.setText("Sem função definida: valem as regras deste funcionário.")
        else:
            self.lb_origem.setText("Regras próprias deste funcionário.")

    def _coletar(self):
        f = copy.deepcopy(self.func)
        f["nome"] = self.e_nome.text().strip() or f["nome"]
        f["matricula"] = self.e_mat.text().strip()
        f["funcao"] = self.e_funcao.currentText().strip()
        f["admissao"] = self.e_adm.date().toString("yyyy-MM-dd")
        f["ativo"] = self.e_ativo.isChecked()
        f["demissao"] = self.e_dem.date().toString("yyyy-MM-dd") if self.e_dem_chk.isChecked() else ""
        proprio = copy.deepcopy(f["cfg_proprio"])
        if self.gj.isEnabled():   # só grava a jornada da tela quando ela é do próprio funcionário
            proprio["jornada"] = self.jornada.get()
            proprio.update(self.regras.get())
        proprio["usar_funcao"] = self.chk_funcao.isChecked()
        f["cfg_proprio"] = proprio
        return f

    def _salvar(self):
        if not self.func:
            return
        f = self._coletar()
        self.win.banco.salvar_funcionario(f)
        self.carregar(f["ident"])
        self.alterado.emit()
        self.win.statusBar().showMessage("Cadastro salvo.", 3000)

    def _usar_padrao(self):
        self.chk_funcao.setChecked(False)
        p = self.win.banco.cfg_padrao()
        self.jornada.set(p["jornada"])
        self.regras.set(p)

    def _copiar_para(self):
        if not self.func:
            return
        dlg = QDialog(self)
        dlg.setWindowTitle("Copiar jornada e regras")
        l = QVBoxLayout(dlg)
        l.addWidget(QLabel(f"Copiar a jornada e as regras de <b>{self.func['nome']}</b> para:"))
        lst = QListWidget()
        for f in self.win.banco.funcionarios():
            if f["ident"] == self.func["ident"]:
                continue
            it = QListWidgetItem(f"{f['nome']}  ({f['funcao'] or 'sem função'})")
            it.setData(Qt.UserRole, f["ident"])
            it.setFlags(it.flags() | Qt.ItemIsUserCheckable)
            it.setCheckState(Qt.Unchecked)
            lst.addItem(it)
        l.addWidget(lst)
        bb = botoes_pt(QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel))
        bb.accepted.connect(dlg.accept); bb.rejected.connect(dlg.reject)
        l.addWidget(bb)
        dlg.resize(420, 500)
        if not dlg.exec():
            return
        origem = {"jornada": self.jornada.get(), **self.regras.get(), "usar_funcao": False}
        n = 0
        for i in range(lst.count()):
            it = lst.item(i)
            if it.checkState() == Qt.Checked:
                f = self.win.banco.funcionario(it.data(Qt.UserRole))
                f["cfg_proprio"] = copy.deepcopy(origem)
                self.win.banco.salvar_funcionario(f)
                n += 1
        self.alterado.emit()
        self.win.statusBar().showMessage(f"Jornada copiada para {n} funcionário(s).", 4000)


class FuncoesPage(QWidget):
    """Cadastro de funções (Servente, Pedreiro...): cada uma com jornada e regras que os
    funcionários daquela função seguem."""
    alterado = Signal()

    def __init__(self, win):
        super().__init__()
        self.win = win
        self.atual = None
        lay = QHBoxLayout(self); lay.setContentsMargins(14, 12, 14, 14); lay.setSpacing(12)

        card_l = cartao(); card_l.setFixedWidth(260)
        ll = QVBoxLayout(card_l); ll.setContentsMargins(12, 14, 12, 12); ll.setSpacing(8)
        tl = QLabel("Funções"); tl.setObjectName("tituloCartao")
        ll.addWidget(tl)
        self.lista = QListWidget(); self.lista.setStyleSheet("QListWidget { border: none; background: transparent; }")
        self.lista.currentItemChanged.connect(self._selecionar)
        ll.addWidget(self.lista, 1)
        b_nova = QPushButton("+  Nova função"); b_nova.setObjectName("primario"); b_nova.clicked.connect(self._nova)
        b_exc = QPushButton("Excluir função"); b_exc.clicked.connect(self._excluir)
        ll.addWidget(b_nova); ll.addWidget(b_exc)
        lay.addWidget(card_l)

        card_r = cartao()
        rl = QVBoxLayout(card_r); rl.setContentsMargins(18, 14, 18, 14); rl.setSpacing(6)
        self.vazio = QLabel("Cadastre uma função (ex.: Servente, Pedreiro, Encarregado) para dar a mesma jornada "
                            "e as mesmas regras a todos que têm essa função.")
        self.vazio.setObjectName("textoFraco"); self.vazio.setWordWrap(True)
        rl.addWidget(self.vazio)
        self.corpo = QWidget()
        cl = QVBoxLayout(self.corpo); cl.setContentsMargins(0, 0, 0, 0); cl.setSpacing(6)
        topo = QHBoxLayout()
        self.e_nome = QLineEdit(); self.e_nome.setObjectName("nomeFunc"); self.e_nome.setMaximumWidth(380)
        self.e_nome.setStyleSheet("font-size:14pt; font-weight:700")
        topo.addWidget(self.e_nome); topo.addStretch()
        cl.addLayout(topo)
        linha = QHBoxLayout()
        self.lb_qtd = QLabel(); self.lb_qtd.setObjectName("textoFraco")
        b_atr = QPushButton("Escolher funcionários desta função…"); b_atr.setObjectName("link")
        b_atr.setCursor(Qt.PointingHandCursor); b_atr.clicked.connect(self._atribuir)
        linha.addWidget(self.lb_qtd); linha.addWidget(b_atr); linha.addStretch()
        cl.addLayout(linha)
        conteudo = QWidget()
        col = QVBoxLayout(conteudo); col.setContentsMargins(0, 0, 8, 0); col.setSpacing(4)
        gj = QGroupBox("Jornada da função")
        gjl = QVBoxLayout(gj); self.jornada = JornadaWidget(); gjl.addWidget(self.jornada)
        col.addWidget(gj)
        gr = QGroupBox("Regras da função")
        grl = QVBoxLayout(gr); self.regras = RegrasWidget(); grl.addWidget(self.regras)
        col.addWidget(gr)
        col.addStretch()
        rolagem = QScrollArea(); rolagem.setWidgetResizable(True); rolagem.setWidget(conteudo)
        cl.addWidget(rolagem, 1)
        bl = QHBoxLayout(); bl.addStretch()
        b_salvar = QPushButton("Salvar"); b_salvar.setObjectName("primario"); b_salvar.setMinimumWidth(120)
        b_salvar.clicked.connect(self._salvar)
        bl.addWidget(b_salvar)
        cl.addLayout(bl)
        rl.addWidget(self.corpo, 1)
        lay.addWidget(card_r, 1)
        self.carregar()

    def carregar(self, selecionar=None):
        atual = selecionar or (self.lista.currentItem().text() if self.lista.currentItem() else None)
        self.lista.blockSignals(True)
        self.lista.clear()
        for nome in self.win.banco.funcoes():
            self.lista.addItem(nome)
        self.lista.blockSignals(False)
        itens = self.lista.findItems(atual, Qt.MatchExactly) if atual else []
        if itens:
            self.lista.setCurrentItem(itens[0])
        elif self.lista.count():
            self.lista.setCurrentRow(0)
        else:
            self.atual = None
        self._mostrar()

    def _mostrar(self):
        tem = self.atual is not None
        self.corpo.setVisible(tem)
        self.vazio.setVisible(not tem)

    def _selecionar(self, it, _prev=None):
        if not it:
            self.atual = None
            self._mostrar()
            return
        self.atual = it.text()
        cfg = self.win.banco.funcoes()[self.atual]
        self.e_nome.setText(self.atual)
        self.jornada.set(cfg["jornada"])
        self.regras.set(cfg)
        n = self.win.banco.qtd_na_funcao(self.atual)
        self.lb_qtd.setText(f"{n} funcionário(s) com esta função.")
        self._mostrar()

    def _nova(self):
        from PySide6.QtWidgets import QInputDialog
        nome, ok = QInputDialog.getText(self, "Nova função", "Nome da função (ex.: Servente):")
        nome = (nome or "").strip()
        if not ok or not nome:
            return
        if nome in self.win.banco.funcoes():
            QMessageBox.information(self, "Função", "Já existe uma função com esse nome.")
            return
        cfg = copy.deepcopy(self.win.banco.cfg_padrao())
        cfg.pop("usar_funcao", None)
        self.win.banco.salvar_funcao(nome, cfg)
        self.carregar(nome)
        self.alterado.emit()

    def _salvar(self):
        if not self.atual:
            return
        novo = self.e_nome.text().strip() or self.atual
        if novo != self.atual and novo in self.win.banco.funcoes():
            QMessageBox.information(self, "Função", "Já existe uma função com esse nome.")
            return
        cfg = {"jornada": self.jornada.get(), **self.regras.get()}
        self.win.banco.salvar_funcao(novo, cfg, nome_antigo=self.atual)
        self.carregar(novo)
        self.alterado.emit()
        self.win.statusBar().showMessage(f"Função “{novo}” salva. Os funcionários dela já seguem as regras novas.", 4000)

    def _excluir(self):
        if not self.atual:
            return
        n = self.win.banco.qtd_na_funcao(self.atual)
        msg = f"Excluir a função “{self.atual}”?"
        if n:
            msg += (f"\n\n{n} funcionário(s) continuam com esse nome de função, mas passam a seguir as "
                    "próprias regras do cadastro deles.")
        if QMessageBox.question(self, "Excluir função", msg) != QMessageBox.Yes:
            return
        self.win.banco.remover_funcao(self.atual)
        self.atual = None
        self.carregar()
        self.alterado.emit()

    def _atribuir(self):
        if not self.atual:
            return
        dlg = QDialog(self)
        dlg.setWindowTitle(f"Funcionários da função {self.atual}")
        l = QVBoxLayout(dlg)
        l.addWidget(QLabel(f"Marque quem tem a função <b>{self.atual}</b>:"))
        busca = QLineEdit(); busca.setObjectName("busca"); busca.setPlaceholderText("🔍  Buscar…")
        l.addWidget(busca)
        lst = QListWidget()
        for f in self.win.banco.funcionarios(so_ativos=True):
            it = QListWidgetItem(f["nome"] + (f"   ({f['funcao']})" if f["funcao"] and f["funcao"] != self.atual else ""))
            it.setData(Qt.UserRole, f["ident"])
            it.setFlags(it.flags() | Qt.ItemIsUserCheckable)
            it.setCheckState(Qt.Checked if f["funcao"] == self.atual else Qt.Unchecked)
            lst.addItem(it)
        busca.textChanged.connect(lambda t: [lst.item(i).setHidden(t.lower() not in lst.item(i).text().lower())
                                             for i in range(lst.count())])
        l.addWidget(lst)
        bb = botoes_pt(QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel))
        bb.accepted.connect(dlg.accept); bb.rejected.connect(dlg.reject)
        l.addWidget(bb)
        dlg.resize(440, 560)
        if not dlg.exec():
            return
        b = self.win.banco
        for i in range(lst.count()):
            it = lst.item(i)
            f = b.funcionario(it.data(Qt.UserRole))
            marcado = it.checkState() == Qt.Checked
            if marcado and f["funcao"] != self.atual:
                f["funcao"] = self.atual
                f["cfg_proprio"]["usar_funcao"] = True
                b.salvar_funcionario(f)
            elif not marcado and f["funcao"] == self.atual:
                f["funcao"] = ""
                b.salvar_funcionario(f)
        self._selecionar(self.lista.currentItem())
        self.alterado.emit()


# ======================================================================
#  Configurações gerais
# ======================================================================
class FeriadosWidget(QWidget):
    """Cadastro geral de feriados (vale para todos os funcionários)."""
    alterado = Signal()

    def __init__(self, win, data_inicial: dt.date | None = None):
        super().__init__()
        self.win = win
        fl = QVBoxLayout(self)
        fl.setSpacing(10)
        hl = QHBoxLayout()
        self.ano = QSpinBox(); self.ano.setRange(2000, 2100); self.ano.setMinimumWidth(90)
        ano = (data_inicial.year if data_inicial else
               (win.mes_atual[0] if win.mes_atual else dt.date.today().year))
        self.ano.setValue(ano)
        self.ano.valueChanged.connect(self._carregar)
        hl.addWidget(QLabel("Ano:")); hl.addWidget(self.ano); hl.addStretch()
        fl.addLayout(hl)
        self.t_fer = QTableWidget(0, 3)
        self.t_fer.setHorizontalHeaderLabels(["Data", "Dia", "Feriado"])
        self.t_fer.verticalHeader().setVisible(False)
        self.t_fer.verticalHeader().setDefaultSectionSize(32)
        self.t_fer.setAlternatingRowColors(True)
        self.t_fer.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.t_fer.itemChanged.connect(self._renomear)
        fl.addWidget(self.t_fer)
        gb = QGroupBox("Novo feriado")
        al = QHBoxLayout(gb)
        self.n_data = QDateEdit(QDate(data_inicial) if data_inicial else QDate.currentDate())
        self.n_data.setCalendarPopup(True)
        self.n_data.setDisplayFormat("dd/MM/yyyy")
        self.n_data.setMinimumWidth(130)
        self.n_nome = QLineEdit(); self.n_nome.setPlaceholderText("Nome (ex.: Aniversário da cidade)")
        self.n_rep = QCheckBox("Repetir todo ano")
        b_add = QPushButton("Adicionar"); b_add.setObjectName("primario"); b_add.clicked.connect(self._add)
        al.addWidget(self.n_data); al.addWidget(self.n_nome, 1); al.addWidget(self.n_rep); al.addWidget(b_add)
        fl.addWidget(gb)
        bl = QHBoxLayout()
        b_rem = QPushButton("Remover selecionado"); b_rem.clicked.connect(self._rem)
        bl.addWidget(b_rem); bl.addStretch()
        fl.addLayout(bl)
        nota = QLabel("Já vêm os feriados nacionais e a Sexta-feira da Paixão. Clique duas vezes no nome "
                      "para renomear. Os feriados marcados para repetir entram sozinhos nos anos seguintes.")
        nota.setWordWrap(True); nota.setObjectName("textoFraco")
        fl.addWidget(nota)
        self.alterou = False
        self._carregar()

    def _carregar(self):
        fs = self.win.banco.feriados(self.ano.value())
        t = self.t_fer
        t.blockSignals(True)
        t.setRowCount(len(fs))
        for r, (d, n) in enumerate(fs.items()):
            it = item(d.strftime("%d/%m/%Y")); it.setData(Qt.UserRole, d.isoformat())
            t.setItem(r, 0, it)
            t.setItem(r, 1, item(DIA_CURTO[d.weekday()]))
            t.setItem(r, 2, item(n, editavel=True, alinhar=Qt.AlignLeft))
        t.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeToContents)
        t.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeToContents)
        t.horizontalHeader().setSectionResizeMode(2, QHeaderView.Stretch)
        t.blockSignals(False)

    def _marcar(self):
        self.alterou = True
        self.alterado.emit()

    def _renomear(self, it):
        if it.column() != 2 or not it.text().strip():
            return
        d = dt.date.fromisoformat(self.t_fer.item(it.row(), 0).data(Qt.UserRole))
        self.win.banco.salvar_feriado(d, it.text().strip())
        self._marcar()

    def _add(self):
        nome = self.n_nome.text().strip()
        if not nome:
            QMessageBox.information(self, "Feriado", "Digite o nome do feriado.")
            return
        d = self.n_data.date().toPython()
        b = self.win.banco
        b.garantir_feriados(d.year)
        b.salvar_feriado(d, nome)
        if self.n_rep.isChecked():
            rep = b.get_config("feriados_repetir", [])
            rep = [x for x in rep if x[0] != d.strftime("%m-%d")] + [[d.strftime("%m-%d"), nome]]
            b.set_config("feriados_repetir", rep)
        self.n_nome.clear()
        self._marcar()
        if self.ano.value() != d.year:
            self.ano.setValue(d.year)
        else:
            self._carregar()

    def _rem(self):
        r = self.t_fer.currentRow()
        if r < 0:
            return
        d = dt.date.fromisoformat(self.t_fer.item(r, 0).data(Qt.UserRole))
        b = self.win.banco
        b.remover_feriado(d)
        rep = b.get_config("feriados_repetir", [])
        if any(x[0] == d.strftime("%m-%d") for x in rep):
            if QMessageBox.question(self, "Feriado", "Este feriado se repete todo ano. Parar de repetir "
                                    "nos próximos anos também?") == QMessageBox.Yes:
                b.set_config("feriados_repetir", [x for x in rep if x[0] != d.strftime("%m-%d")])
        self._marcar()
        self._carregar()


class FeriadosDialog(QDialog):
    """Usado pelo botão "Marcar como feriado" do calendário."""

    def __init__(self, win, data_inicial: dt.date | None = None):
        super().__init__(win)
        self.setWindowTitle("Feriados")
        lay = QVBoxLayout(self)
        self.w = FeriadosWidget(win, data_inicial)
        lay.addWidget(self.w)
        b = QPushButton("Fechar"); b.clicked.connect(self.accept)
        h = QHBoxLayout(); h.addStretch(); h.addWidget(b)
        lay.addLayout(h)
        self.n_nome = self.w.n_nome
        self.resize(620, 600)

    @property
    def alterou(self):
        return self.w.alterou


class ConfigPage(QWidget):
    """Configurações: padrão da empresa, feriados e aparência."""
    salvo = Signal()

    def __init__(self, win):
        super().__init__()
        self.win = win
        b = win.banco
        lay = QVBoxLayout(self)
        lay.setContentsMargins(18, 12, 18, 14)
        self.abas = QTabWidget()
        lay.addWidget(self.abas)

        geral = QWidget()
        gl = QVBoxLayout(geral)
        gl.setSpacing(10)
        gb0 = QGroupBox("Empresa")
        f = QFormLayout(gb0)
        f.setVerticalSpacing(10)
        self.e_emp = QLineEdit()
        self.e_emp.setMaximumWidth(520)
        self.e_cnpj = QLineEdit()
        self.e_cnpj.setMaximumWidth(240)
        self.e_ass = QLineEdit(); self.e_ass.setMaximumWidth(320)
        self.e_ass.setPlaceholderText("Engenheiro(a) / Empresa")
        f.addRow("Empresa / obra:", self.e_emp)
        f.addRow("CNPJ:", self.e_cnpj)
        f.addRow("Assinatura da empresa:", self.e_ass)
        gl.addWidget(gb0)
        gj = QGroupBox("Jornada padrão para funcionários novos")
        gjl = QVBoxLayout(gj)
        self.jornada = JornadaWidget()
        gjl.addWidget(self.jornada)
        gl.addWidget(gj)
        gr = QGroupBox("Regras padrão")
        grl = QVBoxLayout(gr)
        self.regras = RegrasWidget()
        grl.addWidget(self.regras)
        gl.addWidget(gr)
        self.chk_todos = QCheckBox("Ao salvar, aplicar também a todos os funcionários já cadastrados")
        gl.addWidget(self.chk_todos)
        gl.addStretch()
        rolagem = QScrollArea(); rolagem.setWidgetResizable(True); rolagem.setWidget(geral)
        aba_g = QWidget(); agl = QVBoxLayout(aba_g); agl.setContentsMargins(0, 8, 0, 0)
        agl.addWidget(rolagem, 1)
        bl = QHBoxLayout(); bl.addStretch()
        b_salvar = QPushButton("Salvar"); b_salvar.setObjectName("primario"); b_salvar.setMinimumWidth(120)
        b_salvar.clicked.connect(self._salvar)
        bl.addWidget(b_salvar)
        agl.addLayout(bl)
        self.abas.addTab(aba_g, "Jornada e regras padrão")

        self.feriados = FeriadosWidget(win)
        self.feriados.alterado.connect(win.feriados_alterados)
        self.abas.addTab(self.feriados, "Feriados")

        apar = QWidget(); al = QVBoxLayout(apar); al.setContentsMargins(0, 8, 0, 0)
        gt = QGroupBox("Tema")
        gtl = QVBoxLayout(gt)
        from PySide6.QtWidgets import QRadioButton
        self.r_escuro = QRadioButton("Escuro (padrão)")
        self.r_claro = QRadioButton("Claro")
        gtl.addWidget(self.r_escuro); gtl.addWidget(self.r_claro)
        self.r_escuro.toggled.connect(lambda on: on and win.aplicar_tema("escuro"))
        self.r_claro.toggled.connect(lambda on: on and win.aplicar_tema("claro"))
        al.addWidget(gt); al.addStretch()
        self.abas.addTab(apar, "Aparência")

        upd = QWidget(); ul = QVBoxLayout(upd); ul.setContentsMargins(0, 8, 0, 0); ul.setSpacing(10)
        gu = QGroupBox("Atualizações")
        gul = QFormLayout(gu); gul.setVerticalSpacing(10); gul.setHorizontalSpacing(14)
        gul.addRow("Versão instalada:", QLabel(f"<b>{VERSAO}</b>"))
        self.chk_auto = QCheckBox("Procurar atualizações sempre que o programa abrir")
        self.chk_auto.toggled.connect(lambda on: self.win.banco.set_config("atualizar_auto", on))
        gul.addRow("", self.chk_auto)
        b_procurar = QPushButton("Procurar atualização agora"); b_procurar.setObjectName("primario")
        b_procurar.clicked.connect(lambda: win.procurar_atualizacao(False))
        gul.addRow("", b_procurar)
        ul.addWidget(gu)
        ajuda = QLabel("Quando houver versão nova, o programa mostra o que mudou e pergunta se quer atualizar. "
                       "Ele baixa o instalador, fecha, atualiza e abre de novo sozinho. Seus dados não são tocados.")
        ajuda.setWordWrap(True); ajuda.setObjectName("textoFraco")
        ul.addWidget(ajuda)
        ul.addStretch()
        self.abas.addTab(upd, "Atualizações")

        dad = QWidget(); dl = QVBoxLayout(dad); dl.setContentsMargins(0, 8, 0, 0); dl.setSpacing(10)
        gd = QGroupBox("Dados do programa")
        gdl = QFormLayout(gd); gdl.setVerticalSpacing(10); gdl.setHorizontalSpacing(14)
        self.lb_pasta = QLabel(); self.lb_pasta.setTextInteractionFlags(Qt.TextSelectableByMouse)
        gdl.addRow("Arquivo de dados:", self.lb_pasta)
        linha_d = QHBoxLayout()
        b_abrir = QPushButton("Abrir a pasta"); b_abrir.clicked.connect(self._abrir_pasta_dados)
        b_copia = QPushButton("Fazer cópia de segurança…"); b_copia.setObjectName("primario")
        b_copia.clicked.connect(self._copia_seguranca)
        b_imp = QPushButton("Trazer dados de outro ponto.db…"); b_imp.clicked.connect(self._importar_db)
        linha_d.addWidget(b_abrir); linha_d.addWidget(b_copia); linha_d.addWidget(b_imp); linha_d.addStretch()
        gdl.addRow("", linha_d)
        dl.addWidget(gd)
        nota_d = QLabel("Todos os cadastros, batidas importadas, ajustes e feriados ficam nesse único arquivo. "
                        "Faça uma cópia de segurança de vez em quando (num pen drive ou no Drive). "
                        "“Trazer dados de outro ponto.db” substitui os dados atuais pelos do arquivo escolhido — "
                        "use para passar os dados da versão de teste ou de outro computador.")
        nota_d.setWordWrap(True); nota_d.setObjectName("textoFraco")
        dl.addWidget(nota_d)
        dl.addStretch()
        self.abas.addTab(dad, "Dados")
        self.carregar()

    def carregar(self):
        b = self.win.banco
        self.e_emp.setText(b.get_config("empresa", ""))
        self.e_cnpj.setText(b.get_config("cnpj", ""))
        self.e_ass.setText(b.get_config("assinatura", "Engenheiro(a) / Empresa"))
        p = b.cfg_padrao()
        self.jornada.set(p["jornada"])
        self.regras.set(p)
        self.chk_todos.setChecked(False)
        escuro = b.get_config("tema", "escuro") != "claro"
        for r in (self.r_escuro, self.r_claro):
            r.blockSignals(True)
        self.r_escuro.setChecked(escuro); self.r_claro.setChecked(not escuro)
        for r in (self.r_escuro, self.r_claro):
            r.blockSignals(False)
        self.feriados._carregar()
        self.chk_auto.blockSignals(True)
        self.chk_auto.setChecked(bool(b.get_config("atualizar_auto", True)))
        self.chk_auto.blockSignals(False)
        self.lb_pasta.setText(caminho_db())

    def _abrir_pasta_dados(self):
        from PySide6.QtGui import QDesktopServices
        from PySide6.QtCore import QUrl
        QDesktopServices.openUrl(QUrl.fromLocalFile(pasta_dados()))

    def _copia_seguranca(self):
        import shutil
        nome = f"ponto - copia {dt.date.today():%Y-%m-%d}.db"
        caminho = self.win._onde_salvar(nome, "Dados do PontoObra (*.db)")
        if not caminho:
            return
        self.win.banco.con.commit()
        try:
            destino = __import__("sqlite3").connect(caminho)
            self.win.banco.con.backup(destino)
            destino.close()
        except Exception as e:  # noqa: BLE001
            QMessageBox.warning(self, "Cópia de segurança", f"Não foi possível salvar: {e}")
            return
        self.win.statusBar().showMessage(f"Cópia salva em {caminho}", 6000)

    def _importar_db(self):
        caminho, _ = QFileDialog.getOpenFileName(self, "Escolha o ponto.db com os dados", "",
                                                 "Dados do PontoObra (*.db)")
        if not caminho:
            return
        if os.path.abspath(caminho) == os.path.abspath(caminho_db()):
            return
        if QMessageBox.question(self, "Trazer dados",
                                "Os dados atuais deste computador serão substituídos pelos do arquivo escolhido "
                                "(uma cópia dos atuais fica salva como ponto-antes-da-importacao.db). Continuar?"
                                ) != QMessageBox.Yes:
            return
        self.win.trocar_banco(caminho)

    def _salvar(self):
        b = self.win.banco
        b.set_config("empresa", self.e_emp.text().strip())
        b.set_config("cnpj", self.e_cnpj.text().strip())
        b.set_config("assinatura", self.e_ass.text().strip() or "Engenheiro(a) / Empresa")
        p = {"jornada": self.jornada.get(), **self.regras.get()}
        b.set_config("cfg_padrao", p)
        if self.chk_todos.isChecked():
            if QMessageBox.question(self, "Aplicar a todos",
                                    "Isso substitui a jornada e as regras individuais de todos os "
                                    "funcionários. Continuar?") != QMessageBox.Yes:
                return
            for f in b.funcionarios():
                novo = copy.deepcopy(p)
                novo["usar_funcao"] = f["usar_funcao"]
                f["cfg_proprio"] = novo
                b.salvar_funcionario(f)
            self.chk_todos.setChecked(False)
        self.win.statusBar().showMessage("Configurações salvas.", 3000)
        self.salvo.emit()


class CalendarioPonto(QCalendarWidget):
    """Calendário que mostra, em cada dia, quantos vieram, quantos faltaram e o feriado."""

    def __init__(self):
        super().__init__()
        self.info = {}       # date -> (presentes, faltas)
        self.feriados = {}   # date -> nome
        self.setLocale(QLocale(QLocale.Portuguese, QLocale.Brazil))
        self.setFirstDayOfWeek(Qt.Sunday)
        self.setVerticalHeaderFormat(QCalendarWidget.NoVerticalHeader)
        self.setHorizontalHeaderFormat(QCalendarWidget.ShortDayNames)
        self.setGridVisible(True)
        self.setMinimumSize(560, 460)
        from PySide6.QtWidgets import QTableView
        vista = self.findChild(QTableView)
        if vista is not None:
            vh = vista.verticalHeader()
            vh.setSectionResizeMode(QHeaderView.Fixed)
            self._vista = vista
        else:
            self._vista = None

    def resizeEvent(self, ev):
        super().resizeEvent(ev)
        v = self._vista
        if v is not None:
            cab = 30
            resto = max(v.viewport().height() - cab, 6 * 40)
            v.verticalHeader().resizeSection(0, cab)
            for r in range(1, 7):
                v.verticalHeader().resizeSection(r, resto // 6)

    def paintCell(self, p: QPainter, rect, qdate):
        d = qdate.toPython()
        no_mes = qdate.month() == self.monthShown() and qdate.year() == self.yearShown()
        selecionado = qdate == self.selectedDate()
        p.save()
        fundo = C("cal_celula")
        if d in self.feriados:
            fundo = C("feriado")
        elif d.weekday() >= 5:
            fundo = C("fim_semana")
        if selecionado:
            fundo = C("selecao_dia")
        p.fillRect(rect, fundo)
        if selecionado:
            p.setPen(QPen(C("acento"), 2))
            p.drawRect(rect.adjusted(1, 1, -1, -1))
        cor_txt = C("texto") if no_mes else C("cal_fora")
        f = p.font()
        f.setPointSize(11); f.setBold(True)
        p.setFont(f)
        p.setPen(cor_txt)
        p.drawText(rect.adjusted(6, 4, -4, -4), Qt.AlignLeft | Qt.AlignTop, str(qdate.day()))
        if no_mes:
            f.setPointSize(8); f.setBold(False)
            p.setFont(f)
            y = rect.adjusted(6, 24, -4, -4)
            if d in self.feriados:
                p.setPen(C("feriado_txt"))
                nome = p.fontMetrics().elidedText(self.feriados[d], Qt.ElideRight, y.width())
                p.drawText(y, Qt.AlignLeft | Qt.AlignTop, nome)
            pres, falt = self.info.get(d, (0, 0))
            linhas = []
            if pres:
                linhas.append((f"{pres} vieram", C("positivo")))
            if falt:
                linhas.append((f"{falt} faltaram", C("negativo")))
            base = rect.bottom() - 4 - 14 * len(linhas)
            for i, (txt, cor) in enumerate(linhas):
                p.setPen(cor)
                p.drawText(rect.left() + 6, base + 14 * (i + 1) - 2, txt)
        p.restore()


class CalendarioPage(QWidget):
    abrir_dia = Signal(str, object)   # ident, date

    def __init__(self, win):
        super().__init__()
        self.win = win
        lay = QHBoxLayout(self)
        lay.setContentsMargins(18, 14, 18, 18)
        lay.setSpacing(16)
        card_cal = cartao()
        ccl = QVBoxLayout(card_cal); ccl.setContentsMargins(10, 10, 10, 10)
        self.cal = CalendarioPonto()
        self.cal.clicked.connect(self.mostrar_dia)
        self.cal.currentPageChanged.connect(self._pagina_mudou)
        ccl.addWidget(self.cal)
        lay.addWidget(card_cal, 5)

        dir_ = cartao(); dl = QVBoxLayout(dir_); dl.setContentsMargins(18, 16, 18, 16); dl.setSpacing(8)
        topo = QHBoxLayout()
        self.titulo = QLabel(); self.titulo.setObjectName("tituloCartao")
        self.bt_feriado = QPushButton("Marcar como feriado")
        self.bt_feriado.clicked.connect(self._alternar_feriado)
        topo.addWidget(self.titulo); topo.addStretch(); topo.addWidget(self.bt_feriado)
        dl.addLayout(topo)
        self.lb_feriado = QLabel()
        dl.addWidget(self.lb_feriado)
        self.lb_pres = QLabel("<b>Vieram</b>")
        dl.addWidget(self.lb_pres)
        self.t_pres = self._tabela(["Funcionário", "Batidas", "Trab.", "Extra", "Situação"])
        dl.addWidget(self.t_pres, 3)
        dl.addSpacing(4)
        self.lb_aus = QLabel("<b>Não vieram</b>")
        dl.addWidget(self.lb_aus)
        self.t_aus = self._tabela(["Funcionário", "Situação"])
        dl.addWidget(self.t_aus, 2)
        dica = QLabel("Clique duas vezes num nome para abrir o espelho do funcionário naquele dia.")
        dica.setObjectName("textoFraco"); dica.setWordWrap(True)
        dl.addWidget(dica)
        lay.addWidget(dir_, 4)
        self.data = None

    def _tabela(self, cab):
        t = QTableWidget(0, len(cab))
        t.setHorizontalHeaderLabels(cab)
        t.verticalHeader().setVisible(False)
        t.verticalHeader().setDefaultSectionSize(30)
        t.setShowGrid(False)
        t.setAlternatingRowColors(True)
        t.setEditTriggers(QAbstractItemView.NoEditTriggers)
        t.setSelectionBehavior(QAbstractItemView.SelectRows)
        t.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeToContents)
        t.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
        t.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        t.setWordWrap(False)
        t.cellDoubleClicked.connect(lambda r, c, t=t: self._abrir(t, r))
        return t

    def _abrir(self, t, r):
        ident = t.item(r, 0).data(Qt.UserRole)
        if ident and self.data:
            self.abrir_dia.emit(ident, self.data)

    def _pagina_mudou(self, ano, mes):
        self.win.definir_mes(ano, mes, origem="calendario")

    def atualizar(self):
        """Recarrega os números do mês mostrado."""
        if not self.win.mes_atual:
            return
        ano, mes = self.win.mes_atual
        if (self.cal.yearShown(), self.cal.monthShown()) != (ano, mes):
            self.cal.blockSignals(True)
            self.cal.setCurrentPage(ano, mes)
            self.cal.blockSignals(False)
        info = {}
        for f, dias, _ in self.win.todos_do_mes():
            for d in dias:
                pres, falt = info.get(d.data, (0, 0))
                info[d.data] = (pres + bool(d.marcacoes), falt + d.falta)
        self.cal.info = info
        self.cal.feriados = self.win.banco.feriados(ano)
        self.cal.updateCells()
        sel = self.cal.selectedDate().toPython()
        if sel.year != ano or sel.month != mes:
            sel = dt.date(ano, mes, 1)
            self.cal.setSelectedDate(QDate(sel))
        self.mostrar_dia(QDate(sel))

    def mostrar_dia(self, qdate):
        d = qdate.toPython() if hasattr(qdate, "toPython") else qdate
        if not self.win.mes_atual or (d.year, d.month) != self.win.mes_atual:
            return
        self.data = d
        self.titulo.setText(f"{DIAS_SEMANA[d.weekday()]}, {d:%d/%m/%Y}")
        fer = self.cal.feriados.get(d)
        self.lb_feriado.setText(f"Feriado: {fer}" if fer else "")
        self.lb_feriado.setStyleSheet(f"color:{tema.C['feriado_txt']}; font-weight:600")
        self.bt_feriado.setText("Desmarcar feriado" if fer else "Marcar como feriado")
        pres, aus = [], []
        for f, dias, _ in self.win.todos_do_mes():
            dia = dias[d.day - 1]
            if dia.marcacoes:
                pres.append((f, dia))
            elif dia.falta or dia.abonado:
                aus.append((f, dia))
        t = self.t_pres
        t.setRowCount(len(pres))
        for r, (f, dia) in enumerate(pres):
            extra = fmt(dia.extra50 + dia.extra100)
            vals = [f["nome"], ", ".join(dia.marcacoes), fmt(dia.trabalhado), extra, dia.situacao]
            for c, v in enumerate(vals):
                it = item(v, alinhar=Qt.AlignLeft if c < 1 else Qt.AlignCenter)
                if c == 0:
                    it.setData(Qt.UserRole, f["ident"])
                    it.setToolTip(f"{f['nome']}" + (f" — {f['funcao']}" if f["funcao"] else ""))
                if dia.incompleto:
                    it.setBackground(C("incompleto"))
                t.setItem(r, c, it)
        t2 = self.t_aus
        t2.setRowCount(len(aus))
        for r, (f, dia) in enumerate(aus):
            for c, v in enumerate([f["nome"], dia.situacao]):
                it = item(v, alinhar=Qt.AlignLeft if c < 1 else Qt.AlignCenter)
                if c == 0:
                    it.setData(Qt.UserRole, f["ident"])
                it.setBackground(C("falta") if dia.falta else C("abonado"))
                t2.setItem(r, c, it)
        self.lb_pres.setText(f"<b>Vieram: {len(pres)}</b>")
        self.lb_aus.setText(f"<b>Não vieram: {len(aus)}</b>")

    def _alternar_feriado(self):
        if not self.data:
            return
        b = self.win.banco
        if self.data in self.cal.feriados:
            b.remover_feriado(self.data)
        else:
            dlg = FeriadosDialog(self.win, self.data)
            dlg.n_nome.setFocus()
            dlg.exec()
        self.win.feriados_alterados()


# ======================================================================
#  Janela principal
# ======================================================================
class Janela(QMainWindow):
    SECOES = ["folha", "cadastros", "config"]

    def __init__(self, caminho_db=None):
        super().__init__()
        self.banco = Banco(caminho_db or globals()["caminho_db"]())
        self.mes_atual = None
        self._cache = {}
        self.setWindowTitle(f"{tema.NOME} {VERSAO} — Controle de Ponto")
        self.setWindowIcon(tema.icone())
        self.resize(1366, 728)

        central = QWidget()
        raiz = QVBoxLayout(central); raiz.setContentsMargins(0, 0, 0, 0); raiz.setSpacing(0)

        # ================= barra superior =================
        topo = QFrame(); topo.setObjectName("topo"); topo.setFixedHeight(50)
        tl = QHBoxLayout(topo); tl.setContentsMargins(14, 0, 14, 0); tl.setSpacing(6)
        logo = QLabel(); logo.setPixmap(tema.desenhar_icone(30))
        tl.addWidget(logo)
        nome = QLabel(tema.NOME); nome.setObjectName("marca")
        tl.addWidget(nome)
        tl.addSpacing(22)
        self.bt_menu = {}
        menus = {
            "folha": ("Folha de ponto", [("Calendário", "folha", 0), ("Funcionários do mês", "folha", 1),
                                         ("Resumo do mês", "folha", 2), ("Observações", "folha", 3)]),
            "cadastros": ("Cadastros", [("Funcionários", "cadastros", 0), ("Funções", "cadastros", 1)]),
            "config": ("Configurações", [("Jornada e regras padrão", "config", 0), ("Feriados", "config", 1),
                                         ("Aparência", "config", 2), ("Atualizações", "config", 3),
                                         ("Dados e cópia de segurança", "config", 4)]),
        }
        from PySide6.QtWidgets import QToolButton, QMenu
        for chave, (rotulo, itens) in menus.items():
            bt = QToolButton(); bt.setObjectName("menuTopo"); bt.setText(rotulo + "   ")
            bt.setCheckable(True); bt.setCursor(Qt.PointingHandCursor)
            bt.setPopupMode(QToolButton.InstantPopup)
            m = QMenu(bt)
            for txt, sec, sub in itens:
                a = m.addAction(txt)
                a.triggered.connect(lambda _=False, s=sec, i=sub: self.ir(s, i))
            bt.setMenu(m)
            tl.addWidget(bt)
            self.bt_menu[chave] = bt
        tl.addStretch()
        mv = QVBoxLayout(); mv.setSpacing(0)
        self.lb_titulo = QLabel(); self.lb_titulo.setObjectName("mesTopo"); self.lb_titulo.setAlignment(Qt.AlignRight)
        self.lb_subtitulo = QLabel(); self.lb_subtitulo.setObjectName("mesTopoSub")
        self.lb_subtitulo.setAlignment(Qt.AlignRight)
        mv.addStretch(); mv.addWidget(self.lb_titulo); mv.addWidget(self.lb_subtitulo); mv.addStretch()
        tl.addLayout(mv)
        tl.addSpacing(16)
        b_imp = QPushButton("⤓  Importar AFD"); b_imp.setObjectName("botaoImportar")
        b_imp.setCursor(Qt.PointingHandCursor); b_imp.clicked.connect(self.importar)
        tl.addWidget(b_imp)
        raiz.addWidget(topo)

        # ================= corpo =================
        corpo = QHBoxLayout(); corpo.setContentsMargins(0, 0, 0, 0); corpo.setSpacing(0)
        raiz.addLayout(corpo, 1)

        self.lateral = QFrame(); self.lateral.setObjectName("lateral"); self.lateral.setFixedWidth(150)
        lv = QVBoxLayout(self.lateral); lv.setContentsMargins(12, 14, 12, 12); lv.setSpacing(6)
        t_meses = QLabel("MESES"); t_meses.setObjectName("tituloLateral")
        lv.addWidget(t_meses)
        self.lista_meses = QListWidget(); self.lista_meses.setObjectName("listaMeses")
        self.lista_meses.setCursor(Qt.PointingHandCursor)
        self.lista_meses.currentItemChanged.connect(self._mes_mudou)
        lv.addWidget(self.lista_meses, 1)
        corpo.addWidget(self.lateral)

        from PySide6.QtWidgets import QStackedWidget
        self.pilha = QStackedWidget()
        corpo.addWidget(self.pilha, 1)

        # ---------- Folha de ponto ----------
        self.folha = QTabWidget()
        self.folha.setDocumentMode(True)
        self.pag_cal = CalendarioPage(self)
        self.pag_cal.abrir_dia.connect(self.abrir_funcionario_dia)
        self.folha.addTab(self.pag_cal, "Calendário")

        aba_f = QWidget()
        af = QHBoxLayout(aba_f); af.setContentsMargins(10, 8, 10, 10); af.setSpacing(10)
        card_l = cartao(); card_l.setFixedWidth(200)
        ll = QVBoxLayout(card_l); ll.setContentsMargins(12, 12, 12, 10); ll.setSpacing(8)
        self.busca = QLineEdit(); self.busca.setObjectName("busca")
        self.busca.setPlaceholderText("🔍  Buscar pelo nome…")
        self.busca.setClearButtonEnabled(True)
        self.busca.textChanged.connect(lambda: self._filtrar(self.lista, self.busca, self.lb_qtd, "no mês"))
        self.busca.returnPressed.connect(lambda: self._primeiro_visivel(self.lista))
        ll.addWidget(self.busca)
        self.lista = QListWidget(); self.lista.setStyleSheet("QListWidget { border: none; background: transparent; }")
        self.lista.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.lista.setTextElideMode(Qt.ElideRight)
        self.lista.currentItemChanged.connect(self._selecionar_folha)
        ll.addWidget(self.lista, 1)
        self.lb_qtd = QLabel(); self.lb_qtd.setObjectName("textoFraco")
        ll.addWidget(self.lb_qtd)
        af.addWidget(card_l)
        self.pag_func = EspelhoPage(self)
        self.pag_func.alterado.connect(self._dados_alterados)
        self.pag_func.editar_cadastro.connect(self.editar_cadastro)
        af.addWidget(self.pag_func, 1)
        self.aba_func = aba_f
        self.folha.addTab(aba_f, "Funcionários do mês")

        aba_r = QWidget(); ar = QVBoxLayout(aba_r); ar.setContentsMargins(12, 10, 12, 12)
        barra_r = QHBoxLayout()
        lb_exp = QLabel("Exportar o mês inteiro:"); lb_exp.setObjectName("textoFraco")
        b_pdf_mes = QPushButton("PDF para assinatura"); b_pdf_mes.setObjectName("primario")
        b_pdf_mes.setCursor(Qt.PointingHandCursor); b_pdf_mes.clicked.connect(self.exportar_pdf_mes)
        b_xls = QPushButton("Planilha Excel"); b_xls.setCursor(Qt.PointingHandCursor)
        b_xls.clicked.connect(self.exportar_excel_mes)
        barra_r.addStretch(); barra_r.addWidget(lb_exp); barra_r.addWidget(b_pdf_mes); barra_r.addWidget(b_xls)
        ar.addLayout(barra_r)
        ar.addSpacing(4)
        self.t_resumo = QTableWidget()
        self.t_resumo.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.t_resumo.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.t_resumo.verticalHeader().setVisible(False)
        self.t_resumo.verticalHeader().setDefaultSectionSize(30)
        self.t_resumo.setAlternatingRowColors(True)
        self.t_resumo.setShowGrid(False)
        self.t_resumo.setSortingEnabled(True)
        self.t_resumo.cellDoubleClicked.connect(self._abrir_do_resumo)
        ar.addWidget(self.t_resumo)
        dica_r = QLabel("Clique no título de uma coluna para ordenar. Dois cliques num funcionário abrem a folha dele.")
        dica_r.setObjectName("textoFraco")
        ar.addWidget(dica_r)
        self.folha.addTab(aba_r, "Resumo do mês")

        obs = QWidget(); ol = QVBoxLayout(obs); ol.setContentsMargins(12, 10, 12, 12); ol.setSpacing(8)
        fl = QHBoxLayout(); fl.setSpacing(10)
        self.cb_tipo_obs = QComboBox(); self.cb_tipo_obs.setMinimumWidth(220)
        self.cb_tipo_obs.addItems(["Todas", "Batidas desconsideradas", "Batidas faltando", "Faltas",
                                   "Intervalo de almoço", "Descanso entre jornadas", "Extra acima de 2h",
                                   "Ajustes manuais", "Observações escritas"])
        self.cb_tipo_obs.currentIndexChanged.connect(self.atualizar_obs)
        self.busca_obs = QLineEdit(); self.busca_obs.setObjectName("busca")
        self.busca_obs.setPlaceholderText("🔍  Filtrar por nome…"); self.busca_obs.setClearButtonEnabled(True)
        self.busca_obs.setMaximumWidth(320)
        self.busca_obs.textChanged.connect(self.atualizar_obs)
        fl.addWidget(QLabel("Tipo:")); fl.addWidget(self.cb_tipo_obs); fl.addWidget(self.busca_obs); fl.addStretch()
        ol.addLayout(fl)
        fl2 = QHBoxLayout(); fl2.setSpacing(16)
        self.chk_avisos = QCheckBox("Mostrar avisos (faltas, extra acima de 2h, descanso, intervalo, ajustes)")
        self.chk_avisos.toggled.connect(self.atualizar_obs)
        self.chk_resolvidas = QCheckBox("Mostrar resolvidas")
        self.chk_resolvidas.toggled.connect(self.atualizar_obs)
        b_res = QPushButton("Marcar como resolvida"); b_res.setObjectName("primario")
        b_res.clicked.connect(lambda: self._resolver_obs(True))
        b_reab = QPushButton("Reabrir"); b_reab.clicked.connect(lambda: self._resolver_obs(False))
        fl2.addWidget(self.chk_avisos); fl2.addWidget(self.chk_resolvidas); fl2.addStretch()
        fl2.addWidget(b_res); fl2.addWidget(b_reab)
        ol.addLayout(fl2)
        self.t_obs = QTableWidget(0, 5)
        self.t_obs.setHorizontalHeaderLabels(["Data", "Funcionário", "Batidas", "Tipo", "Observação"])
        self.t_obs.horizontalHeader().setSectionResizeMode(4, QHeaderView.Stretch)
        for c in range(4):
            self.t_obs.horizontalHeader().setSectionResizeMode(c, QHeaderView.ResizeToContents)
        self.t_obs.verticalHeader().setVisible(False)
        self.t_obs.verticalHeader().setDefaultSectionSize(30)
        self.t_obs.setAlternatingRowColors(True)
        self.t_obs.setShowGrid(False)
        self.t_obs.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.t_obs.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.t_obs.cellDoubleClicked.connect(self._abrir_da_obs)
        ol.addWidget(self.t_obs)
        self.lb_obs = QLabel(); self.lb_obs.setObjectName("textoFraco")
        ol.addWidget(self.lb_obs)
        self.folha.addTab(obs, "Observações")
        self.pilha.addWidget(self.folha)

        # ---------- Cadastros ----------
        cad = QWidget()
        cl = QHBoxLayout(cad); cl.setContentsMargins(14, 12, 14, 14); cl.setSpacing(12)
        card_c = cartao(); card_c.setFixedWidth(260)
        ccl = QVBoxLayout(card_c); ccl.setContentsMargins(12, 14, 12, 10); ccl.setSpacing(8)
        tt = QLabel("Funcionários"); tt.setObjectName("tituloCartao")
        ccl.addWidget(tt)
        self.busca_cad = QLineEdit(); self.busca_cad.setObjectName("busca")
        self.busca_cad.setPlaceholderText("🔍  Buscar pelo nome…"); self.busca_cad.setClearButtonEnabled(True)
        self.busca_cad.textChanged.connect(lambda: self._filtrar(self.lista_cad, self.busca_cad, self.lb_qtd_cad, "cadastrados"))
        self.busca_cad.returnPressed.connect(lambda: self._primeiro_visivel(self.lista_cad))
        ccl.addWidget(self.busca_cad)
        self.chk_inativos = QCheckBox("Mostrar inativos")
        self.chk_inativos.toggled.connect(self.carregar_lista_cad)
        ccl.addWidget(self.chk_inativos)
        self.lista_cad = QListWidget(); self.lista_cad.setStyleSheet("QListWidget { border: none; background: transparent; }")
        self.lista_cad.currentItemChanged.connect(self._selecionar_cad)
        ccl.addWidget(self.lista_cad, 1)
        self.lb_qtd_cad = QLabel(); self.lb_qtd_cad.setObjectName("textoFraco")
        ccl.addWidget(self.lb_qtd_cad)
        cl.addWidget(card_c)
        card_cd = cartao(); cdl = QVBoxLayout(card_cd); cdl.setContentsMargins(0, 0, 0, 0)
        self.pag_cad = CadastroPage(self)
        self.pag_cad.alterado.connect(self._dados_alterados)
        cdl.addWidget(self.pag_cad)
        cl.addWidget(card_cd, 1)
        self.cadastros = QTabWidget(); self.cadastros.setDocumentMode(True)
        self.cadastros.addTab(cad, "Funcionários")
        self.pag_funcoes = FuncoesPage(self)
        self.pag_funcoes.alterado.connect(self._dados_alterados)
        self.cadastros.addTab(self.pag_funcoes, "Funções")
        self.cadastros.currentChanged.connect(lambda i: i == 0 and self.lista_cad.currentItem()
                                              and self.pag_cad.carregar(self.lista_cad.currentItem().data(Qt.UserRole)))
        self.pilha.addWidget(self.cadastros)

        # ---------- Configurações ----------
        self.pag_cfg = ConfigPage(self)
        self.pag_cfg.salvo.connect(self._dados_alterados)
        self.pilha.addWidget(self.pag_cfg)

        self.setCentralWidget(central)
        self.statusBar()

        self.carregar_lista_cad()
        self.carregar_meses()
        self.ir("folha", 0)

    # ---------------- navegação ----------------
    def ir(self, secao, sub=0):
        idx = self.SECOES.index(secao)
        self.pilha.setCurrentIndex(idx)
        for k, bt in self.bt_menu.items():
            bt.setChecked(k == secao)
        self.lateral.setVisible(secao == "folha")
        if secao == "folha":
            self.folha.setCurrentIndex(sub)
        elif secao == "cadastros":
            self.cadastros.setCurrentIndex(sub)
            if sub == 1:
                self.pag_funcoes.carregar()
        elif secao == "config":
            self.pag_cfg.carregar()
            self.pag_cfg.abas.setCurrentIndex(sub)

    def aplicar_tema(self, nome):
        self.banco.set_config("tema", nome)
        tema.aplicar(QApplication.instance(), nome)
        self.carregar_meses()
        self.carregar_lista_cad()
        self._recarregar_mes()

    # ---------------- cálculo ----------------
    def calcular(self, func, ano, mes):
        ini = dt.date(ano, mes, 1)
        fim = (dt.date(ano + (mes == 12), mes % 12 + 1, 1) - dt.timedelta(days=1))
        b = self.banco
        bats = b.batidas_periodo(func["ident"], ini - dt.timedelta(days=1), fim)
        ontem = bats.pop(ini - dt.timedelta(days=1), [])
        ult = max(ontem) if len(ontem) >= 2 else None
        dias, resumo = calc.calcular_mes(func, ano, mes, bats, b.ajustes(func["ident"], ini, fim), b.feriados(ano), ult)
        originais = {}
        janela = int(func["cfg"]["janela_duplicada"])
        for data, lst in bats.items():
            v, _ = calc._dedup(lst, janela)
            originais[data] = calc.classificar([m.strftime("%H:%M") for m in v], func["cfg"])[0]
        return dias, resumo, originais

    def todos_do_mes(self):
        if not self.mes_atual:
            return []
        if self.mes_atual in self._cache:
            return self._cache[self.mes_atual]
        ano, mes = self.mes_atual
        ini = dt.date(ano, mes, 1)
        fim = dt.date(ano + (mes == 12), mes % 12 + 1, 1) - dt.timedelta(days=1)
        com = self.banco.idents_com_batida(ini, fim)
        out = []
        for f in self.banco.funcionarios():
            # a folha do mês mostra só quem bateu ponto nele
            if f["ident"] in com:
                dias, res, _ = self.calcular(f, ano, mes)
                out.append((f, dias, res))
        self._cache[self.mes_atual] = out
        return out

    # ---------------- listas ----------------
    def carregar_meses(self):
        atual = self.lista_meses.currentItem().data(Qt.UserRole) if self.lista_meses.currentItem() else None
        if not atual and self.mes_atual:
            atual = f"{self.mes_atual[0]:04d}-{self.mes_atual[1]:02d}"
        self.lista_meses.blockSignals(True)
        self.lista_meses.clear()
        ano_ant = None
        escolhido = primeiro = None
        for m in self.banco.meses():
            a, mm = int(m[:4]), int(m[5:7])
            if a != ano_ant:
                cab = QListWidgetItem(str(a))
                cab.setFlags(Qt.NoItemFlags)
                fnt = cab.font(); fnt.setBold(True); fnt.setPointSize(9); cab.setFont(fnt)
                cab.setForeground(QBrush(C("texto3")))
                self.lista_meses.addItem(cab)
                ano_ant = a
            it = QListWidgetItem(f"   {MESES[mm - 1]}")
            it.setData(Qt.UserRole, m)
            self.lista_meses.addItem(it)
            if primeiro is None:
                primeiro = it
            if m == atual:
                escolhido = it
        escolhido = escolhido or primeiro
        self.lista_meses.blockSignals(False)
        if escolhido is not None:
            self.lista_meses.setCurrentItem(escolhido)
            self._mes_mudou()
        else:
            self.lb_titulo.setText("Nenhum registro ainda")
            self.lb_subtitulo.setText("Clique em “Importar AFD” e escolha o .txt do relógio")
            self.pag_func.limpar()

    def _item_mes(self, chave):
        for i in range(self.lista_meses.count()):
            if self.lista_meses.item(i).data(Qt.UserRole) == chave:
                return self.lista_meses.item(i)
        return None

    def carregar_lista_folha(self):
        """Só quem bateu ponto no mês selecionado."""
        lst = self.lista
        atual = lst.currentItem().data(Qt.UserRole) if lst.currentItem() else None
        lst.blockSignals(True)
        lst.clear()
        dados = sorted(self.todos_do_mes(), key=lambda x: x[0]["nome"])
        for f, _, res in dados:
            it = QListWidgetItem(f["nome"])
            it.setData(Qt.UserRole, f["ident"])
            dicas = [f"{res.dias_trabalhados} dias trabalhados"]
            if res.faltas:
                dicas.append(f"{res.faltas} faltas")
            if res.incompletos:
                dicas.append(f"{res.incompletos} incompletos")
            it.setToolTip(" · ".join(dicas))
            lst.addItem(it)
        lst.blockSignals(False)
        self._filtrar(self.lista, self.busca, self.lb_qtd, "no mês")
        if not lst.count():
            self.pag_func.limpar()
            return
        if not (atual and self._selecionar_em(lst, atual)):
            self._primeiro_visivel(lst) if self.busca.text() else lst.setCurrentRow(0)

    def carregar_lista_cad(self):
        lst = self.lista_cad
        atual = lst.currentItem().data(Qt.UserRole) if lst.currentItem() else None
        lst.blockSignals(True)
        lst.clear()
        for f in self.banco.funcionarios(so_ativos=not self.chk_inativos.isChecked()):
            it = QListWidgetItem(f["nome"])
            it.setData(Qt.UserRole, f["ident"])
            if not f["ativo"]:
                it.setForeground(QBrush(C("fraco")))
            lst.addItem(it)
        lst.blockSignals(False)
        self._filtrar(self.lista_cad, self.busca_cad, self.lb_qtd_cad, "cadastrados")
        if not (atual and self._selecionar_em(lst, atual)) and lst.count():
            lst.setCurrentRow(0)

    def _selecionar_em(self, lst, ident):
        for i in range(lst.count()):
            if lst.item(i).data(Qt.UserRole) == ident:
                lst.item(i).setHidden(False)
                lst.setCurrentRow(i)
                lst.scrollToItem(lst.item(i))
                return True
        return False

    def _filtrar(self, lst, campo, rotulo, sufixo):
        t = campo.text().strip().lower()
        vis = 0
        for i in range(lst.count()):
            it = lst.item(i)
            esconde = bool(t) and t not in it.text().lower()
            it.setHidden(esconde)
            vis += not esconde
        total = lst.count()
        rotulo.setText(f"{vis} de {total} funcionários" if t else f"{total} funcionários {sufixo}")

    def _primeiro_visivel(self, lst):
        for i in range(lst.count()):
            if not lst.item(i).isHidden():
                lst.setCurrentRow(i)
                return

    def _selecionar_folha(self, it, _prev=None):
        if it:
            self.pag_func.carregar(it.data(Qt.UserRole))

    def _selecionar_cad(self, it, _prev=None):
        if it:
            self.pag_cad.carregar(it.data(Qt.UserRole))

    def _mes_mudou(self, it=None, _prev=None):
        it = self.lista_meses.currentItem()
        if not it or not it.data(Qt.UserRole):
            return
        m = it.data(Qt.UserRole)
        self.mes_atual = (int(m[:4]), int(m[5:7]))
        self._recarregar_mes()

    def definir_mes(self, ano, mes, origem=""):
        """Muda o mês a partir do calendário (mesmo que não haja batidas nele)."""
        self.mes_atual = (ano, mes)
        self.lista_meses.blockSignals(True)
        it = self._item_mes(f"{ano:04d}-{mes:02d}")
        if it:
            self.lista_meses.setCurrentItem(it)
        else:
            self.lista_meses.setCurrentItem(None)
            self.lista_meses.clearSelection()
        self.lista_meses.blockSignals(False)
        self._recarregar_mes()

    def _atualizar_cabecalho(self):
        if not self.mes_atual:
            return
        ano, mes = self.mes_atual
        self.lb_titulo.setText(f"{MESES[mes - 1]} de {ano}")
        dados = self.todos_do_mes()
        emp = self.banco.get_config("empresa", "")
        faltas = sum(r.faltas for _, _, r in dados)
        pend = sum(len(d.pendencias) for _, dias, _ in dados for d in dias)
        partes = [f"{len(dados)} funcionários", f"{faltas} faltas", f"{pend} pendências"]
        if emp:
            partes.insert(0, emp)
        self.lb_subtitulo.setText("  ·  ".join(partes))

    def _recarregar_mes(self):
        self._cache.clear()
        self._atualizar_cabecalho()
        self.carregar_lista_folha()
        self.pag_func.recalcular()
        self.atualizar_resumo()
        self.atualizar_obs()
        self.pag_cal.atualizar()

    def feriados_alterados(self):
        self._recarregar_mes()

    def abrir_funcionario_dia(self, ident, data):
        self.ir("folha", 1)
        self.busca.clear()
        self._selecionar_em(self.lista, ident)
        self.pag_func.ir_para_dia(data)

    def editar_cadastro(self, ident):
        self.ir("cadastros", 0)
        if not self.banco.funcionario(ident)["ativo"] and not self.chk_inativos.isChecked():
            self.chk_inativos.setChecked(True)
        self.busca_cad.clear()
        self._selecionar_em(self.lista_cad, ident)

    def _dados_alterados(self):
        self._cache.clear()
        self.carregar_lista_cad()
        self._recarregar_mes()

    # ---------------- resumo ----------------
    def atualizar_resumo(self):
        cab = ["Funcionário", "Função", "Dias", "Faltas", "Incompl.", "Abon.", "Extra 50%",
               "Extra 100%", "Dom./Fer.", "Diárias", "Débito", "Saldo", "Saldo (h)"]
        t = self.t_resumo
        t.setSortingEnabled(False)
        t.clear()
        t.setColumnCount(len(cab))
        t.setHorizontalHeaderLabels(cab)
        dados = self.todos_do_mes()
        t.setRowCount(len(dados))
        for r, (f, _, s) in enumerate(dados):
            vals = [f["nome"], f["funcao"], s.dias_trabalhados, s.faltas, s.incompletos, s.abonados,
                    fmt(s.extra50), fmt(s.extra100), s.domingos_feriados, s.diarias,
                    fmt(s.debito), fmt(s.saldo, True), dec(s.saldo, True)]
            for c, v in enumerate(vals):
                it = item(str(v), alinhar=Qt.AlignLeft if c < 2 else Qt.AlignCenter)
                if isinstance(v, int):
                    it.setData(Qt.DisplayRole, v)
                if c == 0:
                    it.setData(Qt.UserRole, f["ident"])
                if c in (11, 12) and s.saldo < 0:
                    it.setForeground(QBrush(C("negativo")))
                if c == 3 and s.faltas:
                    it.setBackground(C("falta"))
                if c == 4 and s.incompletos:
                    it.setBackground(C("incompleto"))
                t.setItem(r, c, it)
        hh = t.horizontalHeader()
        hh.setSectionResizeMode(0, QHeaderView.Stretch)
        hh.setSectionResizeMode(1, QHeaderView.ResizeToContents)
        for c, w_ in zip(range(2, len(cab)), [58, 62, 74, 62, 84, 86, 82, 66, 72, 76, 80]):
            hh.setSectionResizeMode(c, QHeaderView.Fixed)
            hh.resizeSection(c, w_)
        t.setColumnHidden(1, not any(f["funcao"] for f, _, _ in dados))
        t.setSortingEnabled(True)

    def _abrir_do_resumo(self, r, _c):
        ident = self.t_resumo.item(r, 0).data(Qt.UserRole)
        self.ir("folha", 1)
        self.busca.clear()
        self._selecionar_em(self.lista, ident)

    # ---------------- observações ----------------
    def atualizar_obs(self):
        tipo = self.cb_tipo_obs.currentText()
        chaves = {
            "Batidas desconsideradas": "desconsiderada", "Batidas faltando": "falta a",
            "Intervalo de almoço": "art. 71", "Descanso entre jornadas": "art. 66",
            "Extra acima de 2h": "art. 59", "Ajustes manuais": "ajustadas",
        }
        tipos_aviso = {"Faltas", "Intervalo de almoço", "Descanso entre jornadas", "Extra acima de 2h",
                       "Ajustes manuais"}
        ver_avisos = self.chk_avisos.isChecked() or tipo in tipos_aviso
        ver_resolvidas = self.chk_resolvidas.isChecked()
        filtro = self.busca_obs.text().lower()
        linhas = []
        pend_total = 0
        for f, dias, _ in self.todos_do_mes():
            if filtro and filtro not in f["nome"].lower():
                continue
            for d in dias:
                itens = [("Pendência", p) for p in d.pendencias]
                pend_total += len(d.pendencias)
                if d.conferido and ver_resolvidas:
                    itens.append(("Resolvida", "Pendências deste dia marcadas como resolvidas"))
                if d.obs_usuario:
                    itens.append(("Obs.", "Obs.: " + d.obs_usuario))
                if ver_avisos:
                    if d.falta:
                        itens.append(("Aviso", "Falta — nenhuma batida em dia de trabalho"))
                    itens += [("Aviso", o) for o in d.obs]
                for tp, o in itens:
                    if tipo == "Faltas" and not o.startswith("Falta —"):
                        continue
                    if tipo == "Observações escritas" and not o.startswith("Obs.:"):
                        continue
                    if tipo in chaves and chaves[tipo] not in o:
                        continue
                    linhas.append((d.data, f, ", ".join(d.marcacoes), tp, o))
        linhas.sort(key=lambda x: (x[0], x[1]["nome"]))
        t = self.t_obs
        t.setRowCount(len(linhas))
        cores = {"Pendência": C("acento"), "Aviso": C("texto2"), "Resolvida": C("positivo"), "Obs.": C("editado")}
        for r, (data, f, bats, tp, o) in enumerate(linhas):
            it = item(data.strftime("%d/%m/%Y"))
            it.setData(Qt.UserRole, (f["ident"], data.isoformat()))
            t.setItem(r, 0, it)
            t.setItem(r, 1, item(f["nome"], alinhar=Qt.AlignLeft))
            t.setItem(r, 2, item(bats))
            ti = item(tp); ti.setForeground(QBrush(cores[tp]))
            fnt = ti.font(); fnt.setBold(tp == "Pendência"); ti.setFont(fnt)
            t.setItem(r, 3, ti)
            oi = item(o, alinhar=Qt.AlignLeft)
            if tp == "Aviso":
                oi.setForeground(QBrush(C("texto2")))
            t.setItem(r, 4, oi)
        txt = f"{pend_total} pendência(s) para resolver no mês."
        if not pend_total:
            txt = "Nenhuma pendência no mês."
        self.lb_obs.setText(txt + " Dois cliques abrem o dia do funcionário; corrigido o problema, a pendência some.")

    def _resolver_obs(self, valor):
        dias = {self.t_obs.item(i.row(), 0).data(Qt.UserRole) for i in self.t_obs.selectedIndexes()}
        if not dias:
            QMessageBox.information(self, "Observações", "Selecione uma ou mais linhas primeiro.")
            return
        for ident, data in dias:
            self.banco.marcar_conferido(ident, dt.date.fromisoformat(data), valor)
        self._dados_alterados()

    def _abrir_da_obs(self, r, _c):
        ident, data = self.t_obs.item(r, 0).data(Qt.UserRole)
        self.abrir_funcionario_dia(ident, dt.date.fromisoformat(data))

    # ---------------- ações ----------------
    def importar(self):
        caminhos, _ = QFileDialog.getOpenFileNames(self, "Escolha o arquivo AFD do relógio de ponto", "",
                                                   "Arquivos AFD (*.txt *.afd);;Todos (*.*)")
        if not caminhos:
            return
        tot_b = tot_f = 0
        for c in caminhos:
            try:
                res = afd.ler_afd(c)
            except Exception as e:  # noqa: BLE001
                QMessageBox.critical(self, "Erro", f"Não foi possível ler {os.path.basename(c)}:\n{e}")
                continue
            nb, nf = self.banco.importar(res)
            tot_b += nb; tot_f += nf
        self._cache.clear()
        self.carregar_lista_cad()
        self.carregar_meses()
        QMessageBox.information(self, "Importação concluída",
                                f"{tot_b} batidas novas e {tot_f} funcionários novos importados.\n"
                                "Batidas que já estavam no programa foram ignoradas.")

    # ---------------- atualização ----------------
    def procurar_atualizacao(self, silencioso=True):
        self._t_busca = Tarefa(atualizador.ultima_versao)
        self._t_busca.pronto.connect(lambda info: self._resultado_busca(info, silencioso))
        self._t_busca.falhou.connect(lambda msg: (not silencioso) and QMessageBox.warning(self, "Atualizações", msg))
        self._t_busca.start()
        if not silencioso:
            self.statusBar().showMessage("Procurando atualização…", 4000)

    def _resultado_busca(self, info, silencioso):
        if not atualizador.mais_nova(info["versao"]):
            if not silencioso:
                QMessageBox.information(self, "Atualizações", f"Você já está na versão mais nova ({VERSAO}).")
            return
        notas = info["notas"].strip() or "(sem descrição)"
        caixa = QMessageBox(self)
        caixa.setWindowTitle("Atualização disponível")
        caixa.setText(f"<b>Versão {info['versao']} disponível</b> (você está na {VERSAO}).<br><br>O que mudou:")
        caixa.setInformativeText(notas[:1500])
        if not getattr(sys, "frozen", False):
            caixa.addButton("OK", QMessageBox.AcceptRole)
            caixa.setDetailedText("Você está rodando pelo código-fonte; a atualização automática "
                                  "só funciona no programa instalado.")
            caixa.exec()
            return
        b_sim = caixa.addButton("Atualizar agora", QMessageBox.AcceptRole)
        caixa.addButton("Depois", QMessageBox.RejectRole)
        caixa.exec()
        if caixa.clickedButton() is b_sim:
            self._baixar_e_instalar(info)

    def _baixar_e_instalar(self, info):
        from PySide6.QtWidgets import QProgressDialog
        destino = os.path.join(atualizador.pasta_temporaria(), info["arquivo"])
        prog = QProgressDialog("Baixando a atualização…", None, 0, 100, self)
        prog.setWindowTitle("Atualizando o PontoObra")
        prog.setWindowModality(Qt.WindowModal)
        prog.setMinimumDuration(0)
        prog.setValue(0)

        def tarefa(avisar):
            return atualizador.baixar(info["url"], destino,
                                      lambda feito, total: avisar(int(feito * 100 / total) if total else 0))
        self._t_down = Tarefa(tarefa, com_progresso=True)
        self._t_down.progresso.connect(prog.setValue)

        def ok(caminho):
            prog.close()
            try:
                self.banco.con.commit()
                atualizador.executar_instalador(caminho)
            except atualizador.ErroAtualizacao as e:
                QMessageBox.warning(self, "Atualização", str(e))
                return
            QApplication.instance().quit()

        def erro(msg):
            prog.close()
            QMessageBox.warning(self, "Atualização", msg)
        self._t_down.pronto.connect(ok)
        self._t_down.falhou.connect(erro)
        self._t_down.start()

    def trocar_banco(self, novo):
        """Substitui os dados atuais pelos de outro ponto.db (guardando uma cópia dos atuais)."""
        import shutil
        import sqlite3
        atual = caminho_db()
        self.banco.con.commit()
        copia = os.path.join(pasta_dados(), "ponto-antes-da-importacao.db")
        try:
            dst = sqlite3.connect(copia); self.banco.con.backup(dst); dst.close()
            self.banco.con.close()
            shutil.copy2(novo, atual)
        except Exception as e:  # noqa: BLE001
            QMessageBox.warning(self, "Trazer dados", f"Não foi possível copiar o arquivo: {e}")
        self.banco = Banco(atual)
        self.pag_cfg.carregar()
        self._cache.clear()
        self.carregar_lista_cad()
        self.carregar_meses()
        self.statusBar().showMessage("Dados trazidos com sucesso.", 5000)

    # ---------------- exportação ----------------
    def _info_export(self):
        ano, mes = self.mes_atual
        b = self.banco
        return {"empresa": b.get_config("empresa", ""), "cnpj": b.get_config("cnpj", ""), "ano": ano, "mes": mes,
                "mes_nome": MESES[mes - 1], "assinatura": b.get_config("assinatura", "Engenheiro(a) / Empresa")}

    def _onde_salvar(self, nome, filtro):
        from PySide6.QtCore import QStandardPaths
        pasta = self.banco.get_config("pasta_export") or QStandardPaths.writableLocation(QStandardPaths.DocumentsLocation)
        caminho, _ = QFileDialog.getSaveFileName(self, "Salvar como", os.path.join(pasta, nome), filtro)
        if caminho:
            self.banco.set_config("pasta_export", os.path.dirname(caminho))
        return caminho

    def _abrir_arquivo(self, caminho):
        from PySide6.QtGui import QDesktopServices
        from PySide6.QtCore import QUrl
        self.statusBar().showMessage(f"Arquivo salvo: {caminho}", 6000)
        QDesktopServices.openUrl(QUrl.fromLocalFile(caminho))

    def _erro_export(self, e):
        if isinstance(e, ImportError):
            QMessageBox.critical(self, "Falta um componente",
                                 "Falta instalar o componente de exportação.\nFeche o programa e abra de novo pelo "
                                 "“1 - Abrir o programa.bat”, que ele instala sozinho.")
        elif isinstance(e, PermissionError):
            QMessageBox.warning(self, "Arquivo em uso",
                                "Não foi possível salvar: o arquivo parece estar aberto em outro programa. "
                                "Feche-o e tente de novo.")
        else:
            QMessageBox.critical(self, "Erro ao exportar", str(e))

    def _dados_export(self):
        dados = sorted(self.todos_do_mes(), key=lambda x: x[0]["nome"])
        if not dados:
            QMessageBox.information(self, "Exportar", "Ninguém bateu ponto neste mês.")
        return dados

    def exportar_pdf_mes(self):
        dados = self._dados_export() if self.mes_atual else []
        if not dados:
            return
        info = self._info_export()
        caminho = self._onde_salvar(f"Folha de ponto - {info['mes_nome']} {info['ano']}.pdf", "PDF (*.pdf)")
        if not caminho:
            return
        try:
            QApplication.setOverrideCursor(Qt.WaitCursor)
            exportar.pdf_mes(caminho, info, dados)
        except Exception as e:  # noqa: BLE001
            QApplication.restoreOverrideCursor()
            self._erro_export(e)
            return
        QApplication.restoreOverrideCursor()
        self._abrir_arquivo(caminho)

    def exportar_excel_mes(self):
        dados = self._dados_export() if self.mes_atual else []
        if not dados:
            return
        info = self._info_export()
        caminho = self._onde_salvar(f"{info['mes']:02d} - {info['mes_nome'].upper()} - {info['ano']}.xlsx",
                                    "Planilha Excel (*.xlsx)")
        if not caminho:
            return
        try:
            QApplication.setOverrideCursor(Qt.WaitCursor)
            exportar.xlsx_mes(caminho, info, dados)
        except Exception as e:  # noqa: BLE001
            QApplication.restoreOverrideCursor()
            self._erro_export(e)
            return
        QApplication.restoreOverrideCursor()
        self._abrir_arquivo(caminho)

    def exportar_pdf_funcionario(self, func, dias, resumo):
        if not self.mes_atual:
            return
        info = self._info_export()
        caminho = self._onde_salvar(f"Folha de ponto - {func['nome']} - {info['mes_nome']} {info['ano']}.pdf",
                                    "PDF (*.pdf)")
        if not caminho:
            return
        try:
            exportar.pdf_funcionario(caminho, info, func, dias, resumo)
        except Exception as e:  # noqa: BLE001
            self._erro_export(e)
            return
        self._abrir_arquivo(caminho)

    def configurar(self, aba=0):
        self.ir("config", aba if isinstance(aba, int) else 0)


class Tarefa(QThread):
    """Roda uma função fora da tela (para a internet não travar o programa)."""
    pronto = Signal(object)
    falhou = Signal(str)
    progresso = Signal(int)

    def __init__(self, funcao, com_progresso=False):
        super().__init__()
        self.funcao, self.com_progresso = funcao, com_progresso

    def run(self):
        try:
            r = self.funcao(self.progresso.emit) if self.com_progresso else self.funcao()
            self.pronto.emit(r)
        except atualizador.ErroAtualizacao as e:
            self.falhou.emit(str(e))
        except Exception as e:  # noqa: BLE001
            self.falhou.emit(f"Erro inesperado: {e}")


def preparar_app(argv=None):
    if sys.platform == "win32":
        try:  # faz o Windows mostrar o ícone do programa na barra de tarefas
            import ctypes
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("PontoObra.ControlePonto")
        except Exception:  # noqa: BLE001
            pass
    app = QApplication(argv or sys.argv)
    app.setStyle("Fusion")
    tema.aplicar(app, "escuro")
    app.setWindowIcon(tema.icone())
    app.setApplicationName(tema.NOME)
    QLocale.setDefault(QLocale(QLocale.Portuguese, QLocale.Brazil))
    return app


def main():
    if "--autoteste" in sys.argv:
        import autoteste
        sys.exit(autoteste.rodar())
    app = preparar_app()
    w = Janela()
    tema.aplicar(app, w.banco.get_config("tema", "escuro"))
    w.aplicar_tema(w.banco.get_config("tema", "escuro"))
    w.showMaximized()
    if getattr(sys, "frozen", False) and not w.banco.funcionarios() and not w.banco.get_config("perguntou_importar"):
        w.banco.set_config("perguntou_importar", True)
        if QMessageBox.question(w, "Bem-vindo ao PontoObra",
                                "Você já usava a versão de teste do PontoObra?\n\nSe sim, posso trazer os dados de "
                                "lá: escolha o arquivo ponto.db que fica na pasta antiga do programa.") == QMessageBox.Yes:
            w.pag_cfg._importar_db()
    if w.banco.get_config("atualizar_auto", True):
        from PySide6.QtCore import QTimer
        QTimer.singleShot(2500, lambda: w.procurar_atualizacao(silencioso=True))
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
