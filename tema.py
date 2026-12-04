"""Aparência do PontoObra: temas escuro (padrão) e claro, estilos e ícone.

As cores ficam em C (tema atual). O resto do programa lê dali, então trocar de tema
é só chamar aplicar() e redesenhar as telas.
"""
import os
import tempfile

from PySide6.QtCore import Qt, QRectF, QPointF
from PySide6.QtGui import QColor, QPalette, QPainter, QPixmap, QIcon, QLinearGradient, QPen, QBrush

NOME = "PontoObra"

TEMAS = {
    "escuro": {
        "acento": "#f07a2e", "acento_esc": "#d9651c", "acento_suave": "#3a2a20", "acento_borda": "#6b4128",
        "fundo": "#14181e", "superficie": "#1c2129", "superficie2": "#232a34", "elevado": "#2a323e",
        "borda": "#2f3744", "borda_campo": "#3b4554", "texto": "#e7eaef", "texto2": "#98a2b3",
        "texto3": "#6b7585", "topo": "#0f1217", "lateral": "#171b22",
        "falta": "#4a2327", "incompleto": "#463b18", "abonado": "#1d3a2a", "feriado": "#1b2f4b",
        "fim_semana": "#1f252e", "editado": "#7ab3ff", "fraco": "#5d6676", "positivo": "#4cc38a",
        "negativo": "#ff6b6b", "feriado_txt": "#7ab3ff", "selecao_dia": "#3a2a20",
        "cal_celula": "#1c2129", "cal_fora": "#4a5260",
    },
    "claro": {
        "acento": "#ee6c1f", "acento_esc": "#d4580f", "acento_suave": "#fdeee3", "acento_borda": "#f8d2b8",
        "fundo": "#f2f4f7", "superficie": "#ffffff", "superficie2": "#f6f7f9", "elevado": "#ffffff",
        "borda": "#e1e5eb", "borda_campo": "#cfd5de", "texto": "#1d2939", "texto2": "#667085",
        "texto3": "#98a2b3", "topo": "#1d2939", "lateral": "#ffffff",
        "falta": "#fde2e2", "incompleto": "#fff4cc", "abonado": "#e4f5e4", "feriado": "#e3eefc",
        "fim_semana": "#f3f4f6", "editado": "#1a56c4", "fraco": "#a8b0bd", "positivo": "#0a7a0a",
        "negativo": "#c01818", "feriado_txt": "#1a56c4", "selecao_dia": "#fde7d6",
        "cal_celula": "#ffffff", "cal_fora": "#c3c9d2",
    },
}

ATUAL = "escuro"
C = dict(TEMAS[ATUAL])


def cor(nome: str) -> QColor:
    return QColor(C[nome])


def paleta() -> QPalette:
    p = QPalette()
    cores = {
        QPalette.Window: C["fundo"], QPalette.WindowText: C["texto"], QPalette.Base: C["superficie"],
        QPalette.AlternateBase: C["superficie2"], QPalette.Text: C["texto"], QPalette.Button: C["superficie2"],
        QPalette.ButtonText: C["texto"], QPalette.Highlight: C["acento"], QPalette.HighlightedText: "#ffffff",
        QPalette.ToolTipBase: C["elevado"], QPalette.ToolTipText: C["texto"],
        QPalette.PlaceholderText: C["texto3"], QPalette.BrightText: "#ffffff", QPalette.Light: C["elevado"],
        QPalette.Midlight: C["borda"], QPalette.Mid: C["borda_campo"], QPalette.Dark: C["fundo"],
        QPalette.Shadow: "#000000", QPalette.Link: C["acento"],
    }
    for grupo in (QPalette.Active, QPalette.Inactive, QPalette.Disabled):
        for papel, valor in cores.items():
            p.setColor(grupo, papel, QColor(valor))
    for papel in (QPalette.WindowText, QPalette.Text, QPalette.ButtonText):
        p.setColor(QPalette.Disabled, papel, QColor(C["fraco"]))
    return p


QSS = """
* {{ font-family: "Segoe UI", "Noto Sans", sans-serif; font-size: 10pt; color: {texto}; }}
QMainWindow, QDialog, QStackedWidget > QWidget {{ background: {fundo}; }}
QToolTip {{ background: {elevado}; color: {texto}; border: 1px solid {borda}; padding: 5px; }}

/* ---------- barra superior ---------- */
#topo {{ background: {topo}; border-bottom: 1px solid {borda}; }}
#marca {{ color: white; font-size: 14pt; font-weight: 700; }}
#menuTopo {{ background: transparent; color: #c9d0db; border: none; border-radius: 7px;
             padding: 7px 14px; font-weight: 600; font-size: 10pt; }}
#menuTopo:hover {{ background: rgba(255,255,255,0.08); color: white; }}
#menuTopo:checked {{ background: rgba(240,122,46,0.18); color: {acento}; }}
#menuTopo::menu-indicator {{ image: url(@SETA_TOPO@); subcontrol-position: right center;
                             subcontrol-origin: padding; right: 4px; width: 9px; height: 9px; }}
#mesTopo {{ color: white; font-size: 11pt; font-weight: 700; }}
#mesTopoSub {{ color: #8c96a6; font-size: 9pt; }}
#botaoImportar {{ background: {acento}; color: white; border: none; border-radius: 8px;
                  padding: 7px 14px; font-weight: 700; }}
#botaoImportar:hover {{ background: {acento_esc}; }}

/* ---------- barra lateral (meses) ---------- */
#lateral {{ background: {lateral}; border-right: 1px solid {borda}; }}
#tituloLateral {{ color: {texto3}; font-size: 8pt; font-weight: 700; letter-spacing: 1px; }}
#listaMeses {{ background: transparent; border: none; outline: 0; }}
#listaMeses::item {{ color: {texto}; padding: 6px 10px; border-radius: 7px; margin: 1px 0; }}
#listaMeses::item:hover {{ background: {superficie2}; }}
#listaMeses::item:selected {{ background: {acento}; color: white; }}

/* ---------- textos e cartões ---------- */
#tituloPagina {{ font-size: 15pt; font-weight: 700; }}
#tituloCartao {{ font-size: 12pt; font-weight: 700; }}
#nomeFunc {{ font-size: 14pt; font-weight: 700; }}
#textoFraco {{ color: {texto2}; }}
#cartao {{ background: {superficie}; border: 1px solid {borda}; border-radius: 12px; }}
#painelResumo {{ background: {superficie}; border: 1px solid {borda}; border-radius: 12px; }}
#rotuloResumo {{ color: {texto2}; font-size: 9pt; }}
#valorResumo {{ font-size: 12pt; font-weight: 700; }}
#linhaResumo {{ background: {borda}; max-height: 1px; min-height: 1px; border: none; }}

/* ---------- abas ---------- */
QTabWidget::pane {{ border: none; background: transparent; top: -1px; }}
QTabWidget::tab-bar {{ left: 12px; }}
QTabBar {{ qproperty-drawBase: 0; background: transparent; }}
#espelho, #espelho QHeaderView::section {{ font-size: 9pt; }}
QTabBar::tab {{ background: transparent; color: {texto2}; padding: 6px 16px; margin-right: 2px;
               border: none; border-bottom: 3px solid transparent; font-weight: 600; }}
QTabBar::tab:hover {{ color: {texto}; }}
QTabBar::tab:selected {{ color: {acento}; border-bottom: 3px solid {acento}; }}

/* ---------- campos ---------- */
QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox, QTimeEdit, QDateEdit, QPlainTextEdit {{
    background: {superficie2}; border: 1px solid {borda_campo}; border-radius: 7px; padding: 5px 8px;
    min-height: 20px; selection-background-color: {acento}; selection-color: white; }}
QLineEdit:focus, QComboBox:focus, QSpinBox:focus, QDoubleSpinBox:focus, QTimeEdit:focus,
QDateEdit:focus, QPlainTextEdit:focus {{ border: 1px solid {acento}; }}
QLineEdit:disabled, QSpinBox:disabled, QTimeEdit:disabled, QDateEdit:disabled,
QDoubleSpinBox:disabled, QComboBox:disabled {{ background: {fundo}; color: {fraco}; border-color: {borda}; }}
QLineEdit[readOnly="true"] {{ background: {fundo}; color: {texto2}; }}
#busca {{ border-radius: 17px; padding: 6px 14px; }}
QComboBox QAbstractItemView {{ background: {elevado}; border: 1px solid {borda}; color: {texto};
    selection-background-color: {acento_suave}; selection-color: {texto}; outline: 0; }}
QComboBox::drop-down, QDateEdit::drop-down {{ border: none; width: 24px; }}
QComboBox::down-arrow, QDateEdit::down-arrow {{ image: url(@SETA@); width: 10px; height: 10px; }}
QSpinBox::up-button, QSpinBox::down-button, QDoubleSpinBox::up-button, QDoubleSpinBox::down-button,
QTimeEdit::up-button, QTimeEdit::down-button {{ width: 16px; border: none; background: transparent; }}
QSpinBox::up-arrow, QDoubleSpinBox::up-arrow, QTimeEdit::up-arrow {{ image: url(@CIMA@); width: 8px; height: 8px; }}
QSpinBox::down-arrow, QDoubleSpinBox::down-arrow, QTimeEdit::down-arrow {{ image: url(@SETA@); width: 8px; height: 8px; }}

QCheckBox, QRadioButton {{ spacing: 8px; background: transparent; }}
QCheckBox::indicator, QGroupBox::indicator {{ width: 17px; height: 17px; border: 1.5px solid {borda_campo};
    border-radius: 4px; background: {superficie2}; }}
QCheckBox::indicator:checked, QGroupBox::indicator:checked {{ background: {acento}; border-color: {acento};
    image: url(@CHECK@); }}
QCheckBox::indicator:disabled {{ background: {fundo}; }}
QRadioButton::indicator {{ width: 16px; height: 16px; border: 1.5px solid {borda_campo}; border-radius: 9px;
    background: {superficie2}; }}
QRadioButton::indicator:checked {{ background: {acento}; border: 4px solid {superficie2};
    outline: 1px solid {acento}; }}

/* ---------- botões ---------- */
QPushButton {{ background: {superficie2}; border: 1px solid {borda_campo}; border-radius: 8px;
               padding: 7px 14px; font-weight: 600; }}
QPushButton:hover {{ background: {elevado}; border-color: {texto3}; }}
QPushButton:pressed {{ background: {fundo}; }}
QPushButton#primario, QPushButton:default {{ background: {acento}; color: white; border: none; }}
QPushButton#primario:hover, QPushButton:default:hover {{ background: {acento_esc}; }}
QPushButton#link {{ background: transparent; border: none; color: {acento}; padding: 2px 4px; }}
QPushButton#link:hover {{ text-decoration: underline; }}

/* ---------- grupos ---------- */
QGroupBox {{ background: {superficie}; border: 1px solid {borda}; border-radius: 12px; margin-top: 14px;
             padding: 18px 14px 12px 14px; font-weight: 700; }}
QGroupBox::title {{ subcontrol-origin: margin; left: 14px; top: 2px; padding: 0 4px; color: {texto}; }}
QGroupBox QLabel, QGroupBox QCheckBox {{ font-weight: 400; }}

/* ---------- tabelas e listas ---------- */
QTableWidget, QListWidget {{ background: {superficie}; border: 1px solid {borda}; border-radius: 10px;
    gridline-color: {borda}; alternate-background-color: {superficie2}; outline: 0; }}
QTableWidget::item {{ padding: 0px 4px; }}
QTableWidget::item:selected {{ background: {acento_suave}; color: {texto}; }}
QListWidget::item {{ padding: 5px 8px; border-radius: 6px; }}
QListWidget::item:hover {{ background: {superficie2}; }}
QListWidget::item:selected {{ background: {acento_suave}; color: {acento}; font-weight: 600; }}
QHeaderView {{ background: {superficie2}; }}
QHeaderView::section {{ background: {superficie2}; color: {texto2}; border: none;
    border-bottom: 1px solid {borda}; border-right: 1px solid {borda}; padding: 4px 4px; font-weight: 700;
    font-size: 9pt; }}
QTableCornerButton::section {{ background: {superficie2}; border: none; }}

QScrollArea {{ border: none; background: transparent; }}
QScrollArea > QWidget > QWidget {{ background: transparent; }}
QScrollBar:vertical {{ background: transparent; width: 10px; margin: 2px; }}
QScrollBar::handle:vertical {{ background: {borda_campo}; border-radius: 4px; min-height: 30px; }}
QScrollBar::handle:vertical:hover {{ background: {texto3}; }}
QScrollBar:horizontal {{ background: transparent; height: 10px; margin: 2px; }}
QScrollBar::handle:horizontal {{ background: {borda_campo}; border-radius: 4px; min-width: 30px; }}
QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; height: 0; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; }}

/* ---------- calendário ---------- */
QCalendarWidget QWidget#qt_calendar_navigationbar {{ background: {superficie}; border-bottom: 1px solid {borda}; }}
QCalendarWidget QToolButton {{ color: {texto}; font-size: 13pt; font-weight: 700; background: transparent;
    border: none; padding: 6px 10px; border-radius: 6px; }}
QCalendarWidget QToolButton:hover {{ background: {superficie2}; }}
QCalendarWidget QToolButton::menu-indicator {{ image: none; }}
QCalendarWidget QTableView {{ border: none; background: {superficie}; selection-background-color: transparent;
    alternate-background-color: {superficie}; }}
QCalendarWidget QSpinBox {{ font-size: 12pt; }}
QCalendarWidget QAbstractItemView:enabled {{ color: {texto}; }}

QMenu {{ background: {elevado}; border: 1px solid {borda}; padding: 6px; border-radius: 8px; }}
QMenu::item {{ padding: 8px 26px 8px 14px; border-radius: 6px; color: {texto}; }}
QMenu::item:selected {{ background: {acento_suave}; color: {acento}; }}
QMenu::separator {{ height: 1px; background: {borda}; margin: 5px 8px; }}
QStatusBar {{ background: {topo}; color: {texto2}; }}
QSplitter::handle {{ background: transparent; }}
QMessageBox {{ background: {superficie}; }}
QMessageBox QLabel {{ color: {texto}; }}
"""


def _png(nome, desenho, pasta):
    pm = QPixmap(32, 32)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    desenho(p)
    p.end()
    caminho = os.path.join(pasta, f"{nome}.png").replace("\\", "/")
    pm.save(caminho)
    return caminho


def _seta(corx, para_cima=False):
    def d(p):
        p.setPen(QPen(QColor(corx), 4, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        if para_cima:
            p.drawPolyline([QPointF(7, 21), QPointF(16, 11), QPointF(25, 21)])
        else:
            p.drawPolyline([QPointF(7, 11), QPointF(16, 21), QPointF(25, 11)])
    return d


def qss_final() -> str:
    pasta = os.path.join(tempfile.gettempdir(), "pontoobra_ui")
    os.makedirs(pasta, exist_ok=True)

    def check(p):
        p.setPen(QPen(QColor("white"), 4.5, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        p.drawPolyline([QPointF(7, 17), QPointF(13, 23), QPointF(25, 9)])

    q = QSS.format(**C)
    q = q.replace("@CHECK@", _png("check", check, pasta))
    q = q.replace("@SETA@", _png(f"seta_{ATUAL}", _seta(C["texto2"]), pasta))
    q = q.replace("@CIMA@", _png(f"cima_{ATUAL}", _seta(C["texto2"], True), pasta))
    q = q.replace("@SETA_TOPO@", _png("seta_topo", _seta("#8c96a6"), pasta))
    return q


def aplicar(app, nome: str):
    global ATUAL
    ATUAL = nome if nome in TEMAS else "escuro"
    C.clear()
    C.update(TEMAS[ATUAL])
    app.setPalette(paleta())
    app.setStyleSheet(qss_final())


def desenhar_icone(tam: int = 256) -> QPixmap:
    """Ícone: relógio branco sobre quadrado laranja arredondado, com selo de conferido."""
    pm = QPixmap(tam, tam)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    s = tam / 256.0
    grad = QLinearGradient(0, 0, 0, tam)
    grad.setColorAt(0, QColor("#f7893b"))
    grad.setColorAt(1, QColor("#d9520a"))
    p.setPen(Qt.NoPen)
    p.setBrush(QBrush(grad))
    p.drawRoundedRect(QRectF(8 * s, 8 * s, 240 * s, 240 * s), 56 * s, 56 * s)
    p.setBrush(QColor("white"))
    p.drawEllipse(QPointF(118 * s, 124 * s), 82 * s, 82 * s)
    escuro = QColor("#1d2939")
    p.setPen(QPen(escuro, 9 * s, Qt.SolidLine, Qt.RoundCap))
    for ang in range(0, 360, 90):
        p.save()
        p.translate(118 * s, 124 * s)
        p.rotate(ang)
        p.drawLine(QPointF(0, -66 * s), QPointF(0, -56 * s))
        p.restore()
    p.setPen(QPen(escuro, 14 * s, Qt.SolidLine, Qt.RoundCap))
    p.drawLine(QPointF(118 * s, 124 * s), QPointF(118 * s, 72 * s))
    p.drawLine(QPointF(118 * s, 124 * s), QPointF(152 * s, 140 * s))
    p.setPen(Qt.NoPen)
    p.setBrush(escuro)
    p.drawEllipse(QPointF(118 * s, 124 * s), 11 * s, 11 * s)
    p.setBrush(QColor("#22a06b"))
    p.setPen(QPen(QColor("white"), 9 * s))
    p.drawEllipse(QPointF(192 * s, 190 * s), 40 * s, 40 * s)
    p.setPen(QPen(QColor("white"), 12 * s, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
    p.drawPolyline([QPointF(173 * s, 191 * s), QPointF(187 * s, 205 * s), QPointF(212 * s, 178 * s)])
    p.end()
    return pm


def icone() -> QIcon:
    ic = QIcon()
    for t in (16, 24, 32, 48, 64, 128, 256):
        ic.addPixmap(desenhar_icone(t))
    return ic
