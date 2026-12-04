"""Regras de cálculo da jornada (CLT).

Referências usadas:
- art. 58 §1º CLT e Súmula 366 TST: variações de até 5 min por marcação, limitadas a
  10 min no dia, não contam; passando disso, conta-se o tempo todo.
- art. 59 CLT: no máximo 2h extras por dia (gera alerta).
- art. 66 CLT: 11h de descanso entre jornadas (gera alerta).
- art. 71 CLT: intervalo de 1h a 2h para jornada acima de 6h (gera alerta).
- art. 74 §2º CLT: o intervalo pode ser pré-assinalado (2 batidas no dia).
- art. 7º XVI CF: hora extra com adicional mínimo de 50%.
- Lei 605/1949 e Súmula 146 TST: domingo/feriado trabalhado sem folga = 100%.
- Portaria 671/2021: marcações originais preservadas; ajustes ficam identificados.
"""
from __future__ import annotations

import calendar
import datetime as dt
from dataclasses import dataclass, field

SIT_SEM_PREVISTO = {"Atestado", "Falta justificada", "Férias", "Folga/Compensação"}


def hm(txt: str) -> int:
    h, m = txt.split(":")
    return int(h) * 60 + int(m)


def fmt(minutos: int, sinal=False) -> str:
    if minutos == 0 and not sinal:
        return ""
    s = "-" if minutos < 0 else ("+" if sinal and minutos > 0 else "")
    m = abs(minutos)
    return f"{s}{m // 60:02d}:{m % 60:02d}"


@dataclass
class Dia:
    data: dt.date
    marcacoes: list[str] = field(default_factory=list)
    descartadas: list[str] = field(default_factory=list)
    editado: bool = False
    previsto: int = 0
    trabalhado: int = 0
    extra50: int = 0
    extra100: int = 0
    debito: int = 0
    situacao: str = ""        # texto exibido (Normal, FALTA, Incompleto, Feriado...)
    feriado: str = ""
    obs: list[str] = field(default_factory=list)          # avisos informativos (ficam ocultos por padrão)
    pendencias: list[str] = field(default_factory=list)   # pedem ação de quem confere o ponto
    conferido: bool = False                                # pendências do dia marcadas como resolvidas
    obs_usuario: str = ""
    falta: bool = False
    incompleto: bool = False
    abonado: bool = False
    domingo_feriado_trab: bool = False
    diaria: bool = False      # dia conta como diária (trabalhou de seg a sex, ou sáb se a regra incluir)
    jornada: dict | None = None   # horário previsto usado no dia (para as fórmulas do Excel)
    pos: list = field(default_factory=lambda: ["", "", "", ""])   # entrada, saída alm., volta alm., saída
    desconsideradas: list = field(default_factory=list)            # batidas fora das regras (não contam)
    usou_pre: bool = False


@dataclass
class Resumo:
    dias_trabalhados: int = 0
    faltas: int = 0
    incompletos: int = 0
    abonados: int = 0
    extra50: int = 0
    extra100: int = 0
    debito: int = 0
    domingos_feriados: int = 0
    diarias: int = 0          # dias trabalhados de seg a sex (e sábado, se a regra incluir)
    previsto: int = 0
    trabalhado: int = 0

    @property
    def saldo(self):
        return self.extra50 - self.debito


def _dedup(momentos: list[dt.datetime], janela: int):
    validas, descartadas = [], []
    for m in sorted(momentos):
        if validas and (m - validas[-1]).total_seconds() < janela * 60:
            descartadas.append((m, validas[-1]))
        else:
            validas.append(m)
    return validas, descartadas


MEIO_DIA = 12 * 60


def classificar(horas: list[str], cfg: dict):
    """Organiza as batidas do dia em entrada / saída do almoço / volta do almoço / saída.

    Regras:
    - 1 batida: antes do meio-dia é entrada; depois, saída.
    - 2 ou mais: a primeira é a entrada e a última é a saída.
    - As do meio só valem como almoço se caírem na janela do almoço (± tolerância).
      Com duas ou mais na janela, a primeira é a saída e a última a volta.
    - Batida do meio fora da janela, ou almoço sem par, é desconsiderada e vira observação.
    Devolve (pos, desconsideradas[(hora, motivo)]).
    """
    hs = sorted(horas, key=hm)
    pos = ["", "", "", ""]
    desc = []
    if not hs:
        return pos, desc
    if len(hs) == 1:
        if hm(hs[0]) < MEIO_DIA:
            pos[0] = hs[0]
        else:
            pos[3] = hs[0]
        return pos, desc
    pos[0], pos[3] = hs[0], hs[-1]
    ini = hm(cfg.get("almoco_ini", "11:00"))
    fim = hm(cfg.get("almoco_fim", "13:00"))
    tol = int(cfg.get("almoco_tol", 30))
    meio = hs[1:-1]
    na_janela = [h for h in meio if ini - tol <= hm(h) <= fim + tol]
    for h in meio:
        if h in na_janela:
            continue
        perto = min(abs(hm(h) - hm(pos[0])), abs(hm(h) - hm(pos[3])))
        if perto <= 30:
            desc.append((h, "perto da entrada/saída — provável batida repetida"))
        else:
            desc.append((h, f"fora do horário do almoço ({cfg.get('almoco_ini', '11:00')}–{cfg.get('almoco_fim', '13:00')})"))
    if len(na_janela) >= 2:
        pos[1], pos[2] = na_janela[0], na_janela[-1]
        for h in na_janela[1:-1]:
            desc.append((h, "batida a mais no horário do almoço"))
    elif len(na_janela) == 1:
        desc.append((na_janela[0], "almoço com uma batida só (falta a saída ou a volta) — usado o almoço previsto"))
    return pos, desc


def calcular_mes(func: dict, ano: int, mes: int, batidas: dict, ajustes: dict,
                 feriados: dict, ultima_saida_anterior: dt.datetime | None = None):
    cfg = func["cfg"]
    janela = int(cfg.get("janela_duplicada", 5))
    tol_m = int(cfg.get("tol_marcacao", 5))
    tol_d = int(cfg.get("tol_diaria", 10))
    pre = bool(cfg.get("pre_assinalado", True))

    sabado_conta = bool(cfg.get("sabado_diaria", False)) or bool(cfg["jornada"]["5"].get("trabalha"))
    limite_diaria = 6 if sabado_conta else 5
    dias: list[Dia] = []
    resumo = Resumo()
    anterior = ultima_saida_anterior
    n_dias = calendar.monthrange(ano, mes)[1]

    for d in range(1, n_dias + 1):
        data = dt.date(ano, mes, d)
        dia = Dia(data)
        aj = ajustes.get(data, {})
        adm = func.get("admissao") or ""
        if adm and data.isoformat() < adm:
            dia.situacao = "Antes da admissão"
            dias.append(dia)
            continue
        dem = func.get("demissao") or ""
        if dem and data.isoformat() > dem:
            dia.situacao = "Desligado"
            dias.append(dia)
            continue
        dia.obs_usuario = aj.get("obs", "")

        # --- marcações ---
        validas, desc = _dedup(batidas.get(data, []), janela)
        dia.descartadas = [m.strftime("%H:%M") for m, _ in desc]
        for m, ref in desc:
            dia.obs.append(f"Batida {m:%H:%M} desconsiderada (repetida de {ref:%H:%M})")
        originais = [m.strftime("%H:%M") for m in validas]
        pos_orig, desc_orig = classificar(originais, cfg)
        ajb = aj.get("batidas")
        if ajb is not None:
            if isinstance(ajb, dict):          # ajuste guardado por posição (versão nova)
                pos = (list(ajb.get("pos", [])) + ["", "", "", ""])[:4]
                desc_c = []
            else:                              # ajuste antigo: lista simples de horários
                pos, desc_c = classificar(ajb, cfg)
            dia.editado = True
            dia.obs.append("Marcações ajustadas manualmente (relógio: "
                           + (", ".join(originais) if originais else "nenhuma") + ")")
        else:
            pos, desc_c = pos_orig, desc_orig
        dia.pos = pos
        dia.desconsideradas = [h for h, _ in desc_c]
        for h, motivo in desc_c:
            dia.pendencias.append(f"Batida {h} desconsiderada: {motivo}")
        dia.marcacoes = [h for h in pos if h]
        P = [hm(h) if h else None for h in pos]       # minutos por posição
        mins = [x for x in P if x is not None]

        # --- jornada prevista ---
        j = aj.get("jornada") or cfg["jornada"][str(data.weekday())]
        dia.jornada = j
        dia.feriado = feriados.get(data, "")
        domingo = data.weekday() == 6
        trabalha = bool(j.get("trabalha")) and not dia.feriado
        e, sa, va, s = (hm(j["entrada"]), hm(j["saida_almoco"]), hm(j["volta_almoco"]), hm(j["saida"]))
        intervalo_prev = max(va - sa, 0)
        previsto = max((sa - e) + (s - va), 0) if trabalha else 0

        sit = aj.get("situacao", "")
        if sit in SIT_SEM_PREVISTO:
            dia.abonado = True
            previsto = 0
        dia.previsto = previsto

        # --- tempo trabalhado ---
        e_, sa_, va_, s_ = P
        trabalhado = 0
        usou_pre = False
        if e_ is not None and s_ is not None:
            if sa_ is not None and va_ is not None:
                trabalhado = max(sa_ - e_, 0) + max(s_ - va_, 0)
            else:
                trabalhado = max(s_ - e_, 0)
                if pre and trabalhado > 6 * 60 and intervalo_prev:
                    trabalhado -= intervalo_prev
                    usou_pre = True
                    dia.usou_pre = True
        elif mins:
            dia.incompleto = True
            if e_ is not None:
                dia.pendencias.append(f"Só a entrada ({pos[0]}) — falta a saída")
            else:
                dia.pendencias.append(f"Só uma batida, às {pos[3]} (considerada saída) — falta a entrada")
        dia.trabalhado = trabalhado

        # --- tolerância (art. 58 §1º / Súmula 366) ---
        diff = trabalhado - previsto
        if previsto and not dia.incompleto and mins:
            if sa_ is not None and va_ is not None:
                desvios = [abs(e_ - e), abs(sa_ - sa), abs(va_ - va), abs(s_ - s)]
            else:
                desvios = [abs(e_ - e), abs(s_ - s)]
            if max(desvios) <= tol_m and sum(desvios) <= tol_d:
                diff = 0

        # --- classificação do dia ---
        if sit == "Falta":
            dia.falta = True
            dia.situacao = "FALTA"
        elif dia.abonado:
            dia.situacao = sit
            if trabalhado:
                if domingo or dia.feriado:
                    dia.extra100 = trabalhado
                else:
                    dia.extra50 = trabalhado
        elif dia.incompleto:
            dia.situacao = "Incompleto"
            if domingo or dia.feriado:
                dia.situacao = "Incompleto (fer.)" if dia.feriado else "Incompleto (dom.)"
                dia.domingo_feriado_trab = True
        elif not mins:
            if previsto and data > dt.date.today():
                dia.situacao = ""          # dia ainda não chegou: não é falta
            elif previsto:
                dia.falta = True
                dia.situacao = "FALTA"
            else:
                dia.situacao = dia.feriado or ("Domingo" if domingo else "Folga")
        elif domingo or dia.feriado:
            dia.domingo_feriado_trab = True
            dia.extra100 = trabalhado
            dia.situacao = "100% (fer.)" if dia.feriado else "100% (dom.)"
        elif not previsto:
            dia.extra50 = trabalhado
            dia.situacao = "Extra (folga)"
        else:
            dia.situacao = "Normal"
            if diff > 0:
                dia.extra50 = diff
            elif diff < 0:
                dia.debito = -diff

        # --- alertas legais ---
        if sa_ is not None and va_ is not None:
            iv = va_ - sa_
            if trabalhado > 6 * 60 and iv < 60:
                dia.obs.append(f"Intervalo de almoço de {fmt(iv) or '00:00'} — menor que 1h (CLT art. 71)")
            elif iv > 120:
                dia.obs.append(f"Intervalo de almoço de {fmt(iv)} — maior que 2h (CLT art. 71)")
        if dia.extra50 > 120 and dia.situacao == "Normal":
            dia.obs.append(f"{fmt(dia.extra50)} de hora extra — acima de 2h no dia (CLT art. 59)")
        if e_ is not None and anterior is not None:
            entrada = dt.datetime.combine(data, dt.time(e_ // 60, e_ % 60))
            descanso = (entrada - anterior).total_seconds() / 3600
            if 0 < descanso < 11:
                dia.obs.append(f"Descanso entre jornadas de {descanso:.1f}h — menor que 11h (CLT art. 66)")
        if s_ is not None and e_ is not None:
            anterior = dt.datetime.combine(data, dt.time(s_ // 60, s_ % 60))

        # pendências marcadas como resolvidas somem (os avisos continuam no histórico)
        if aj.get("conferido"):
            dia.conferido = True
            dia.pendencias = []

        # --- resumo ---
        if mins and not dia.falta:
            resumo.dias_trabalhados += 1
        resumo.faltas += dia.falta
        resumo.incompletos += dia.incompleto
        resumo.abonados += dia.abonado
        resumo.extra50 += dia.extra50
        resumo.extra100 += dia.extra100
        resumo.debito += dia.debito
        resumo.domingos_feriados += dia.domingo_feriado_trab
        # diária: dia trabalhado de seg a sex; sábado entra se faz parte da jornada (ou se a regra mandar);
        # domingo e feriado trabalhados não são diária (vão para "Dom./feriados")
        if mins and not dia.falta and not dia.feriado and not dia.abonado and data.weekday() < limite_diaria:
            dia.diaria = True
            resumo.diarias += 1
        resumo.previsto += dia.previsto
        resumo.trabalhado += dia.trabalhado
        dias.append(dia)

    return dias, resumo
