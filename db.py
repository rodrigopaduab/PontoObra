"""Armazenamento local (SQLite) do programa de ponto."""
from __future__ import annotations

import copy
import datetime as dt
import json
import sqlite3
from collections import defaultdict

import feriados as fer

DIAS_SEMANA = ["Segunda", "Terça", "Quarta", "Quinta", "Sexta", "Sábado", "Domingo"]

# Padrão da construção civil: 44h semanais com compensação do sábado
# (seg–qui 9h, sex 8h), intervalo de 1h (CLT art. 71), tolerância de 5 min por
# marcação limitada a 10 min no dia (CLT art. 58 §1º; Súmula 366 do TST).
def _dia(trab, e="07:00", sa="12:00", va="13:00", s="17:00"):
    return {"trabalha": trab, "entrada": e, "saida_almoco": sa, "volta_almoco": va, "saida": s}


CFG_PADRAO = {
    "jornada": {
        "0": _dia(True), "1": _dia(True), "2": _dia(True), "3": _dia(True),
        "4": _dia(True, s="16:00"),
        "5": _dia(False), "6": _dia(False),
    },
    "tol_marcacao": 5,        # minutos por marcação
    "tol_diaria": 10,         # minutos somados no dia
    "pre_assinalado": True,   # 2 batidas no dia -> desconta o almoço previsto (CLT art. 74 §2º)
    "janela_duplicada": 5,    # batidas a menos de X min da anterior são desconsideradas
    "sabado_diaria": False,   # diárias: seg–sex por padrão; True inclui os sábados trabalhados
    "almoco_ini": "11:00",    # janela em que uma batida do meio do dia vale como almoço
    "almoco_fim": "13:00",
    "almoco_tol": 30,         # minutos de tolerância antes/depois da janela
}

SITUACOES = ["", "Atestado", "Falta justificada", "Férias", "Folga/Compensação", "Falta"]


class Banco:
    def __init__(self, caminho: str):
        self.con = sqlite3.connect(caminho)
        self.con.row_factory = sqlite3.Row
        self.con.executescript(
            """
            CREATE TABLE IF NOT EXISTS config (chave TEXT PRIMARY KEY, valor TEXT);
            CREATE TABLE IF NOT EXISTS funcionarios (
                ident TEXT PRIMARY KEY, nome TEXT, matricula TEXT DEFAULT '',
                funcao TEXT DEFAULT '', admissao TEXT DEFAULT '', ativo INTEGER DEFAULT 1,
                cfg TEXT);
            CREATE TABLE IF NOT EXISTS batidas (
                ident TEXT, momento TEXT, nsr INTEGER, PRIMARY KEY (ident, momento, nsr));
            CREATE TABLE IF NOT EXISTS ajustes (
                ident TEXT, data TEXT, batidas TEXT, situacao TEXT DEFAULT '',
                obs TEXT DEFAULT '', jornada TEXT, PRIMARY KEY (ident, data));
            CREATE TABLE IF NOT EXISTS feriados (data TEXT PRIMARY KEY, nome TEXT);
            CREATE TABLE IF NOT EXISTS funcoes (nome TEXT PRIMARY KEY, cfg TEXT);
            """
        )
        if "demissao" not in {r[1] for r in self.con.execute("PRAGMA table_info(funcionarios)")}:
            self.con.execute("ALTER TABLE funcionarios ADD COLUMN demissao TEXT DEFAULT ''")
        cols = {r[1] for r in self.con.execute("PRAGMA table_info(ajustes)")}
        if "modo" not in cols:
            self.con.execute("ALTER TABLE ajustes ADD COLUMN modo TEXT DEFAULT ''")
        if "conferido" not in cols:
            self.con.execute("ALTER TABLE ajustes ADD COLUMN conferido INTEGER DEFAULT 0")
        self.con.commit()

    # ---------- configurações gerais ----------
    def get_config(self, chave, padrao=None):
        r = self.con.execute("SELECT valor FROM config WHERE chave=?", (chave,)).fetchone()
        return json.loads(r[0]) if r else padrao

    def set_config(self, chave, valor):
        self.con.execute("INSERT OR REPLACE INTO config VALUES (?,?)", (chave, json.dumps(valor)))
        self.con.commit()

    def cfg_padrao(self):
        return self.get_config("cfg_padrao", copy.deepcopy(CFG_PADRAO))

    # ---------- importação ----------
    def importar(self, res) -> tuple[int, int]:
        """Grava funcionários e batidas do AFD. Devolve (novas batidas, novos funcionários)."""
        cur = self.con.cursor()
        novos_f = 0
        padrao = json.dumps(self.cfg_padrao())
        for f in res.funcionarios.values():
            r = cur.execute("SELECT nome FROM funcionarios WHERE ident=?", (f.ident,)).fetchone()
            if r is None:
                cur.execute("INSERT INTO funcionarios (ident, nome, cfg) VALUES (?,?,?)",
                            (f.ident, f.nome, padrao))
                novos_f += 1
            elif r["nome"].startswith("CPF ") and not f.nome.startswith("CPF "):
                cur.execute("UPDATE funcionarios SET nome=? WHERE ident=?", (f.nome, f.ident))
        antes = cur.execute("SELECT COUNT(*) FROM batidas").fetchone()[0]
        cur.executemany("INSERT OR IGNORE INTO batidas VALUES (?,?,?)",
                        [(b.ident, b.momento.isoformat(timespec="seconds"), b.nsr) for b in res.batidas])
        depois = cur.execute("SELECT COUNT(*) FROM batidas").fetchone()[0]
        # admissão padrão = primeira batida (o usuário pode corrigir no cadastro)
        cur.execute("""UPDATE funcionarios SET admissao=(SELECT substr(MIN(momento),1,10)
                       FROM batidas b WHERE b.ident=funcionarios.ident)
                       WHERE admissao='' OR admissao IS NULL""")
        if res.empresa:
            self.set_config("empresa", res.empresa)
            self.set_config("cnpj", res.cnpj)
        self.con.commit()
        return depois - antes, novos_f

    # ---------- funcionários ----------
    def _montar_func(self, r, funcoes=None):
        """Monta o funcionário. Se ele usa as regras da função, "cfg" vem da função;
        as regras próprias ficam guardadas em "cfg_proprio"."""
        d = dict(r)
        d["cfg_proprio"] = self._cfg_completa(d["cfg"])
        d["usar_funcao"] = bool(d["cfg_proprio"].get("usar_funcao", True))
        funcoes = self.funcoes() if funcoes is None else funcoes
        fn = (d.get("funcao") or "").strip()
        if d["usar_funcao"] and fn in funcoes:
            d["cfg"] = funcoes[fn]
            d["regras_de"] = fn
        else:
            d["cfg"] = d["cfg_proprio"]
            d["regras_de"] = ""
        return d

    def funcionarios(self, so_ativos=False):
        q = "SELECT * FROM funcionarios" + (" WHERE ativo=1" if so_ativos else "") + " ORDER BY nome"
        funcoes = self.funcoes()
        return [self._montar_func(r, funcoes) for r in self.con.execute(q)]

    def funcionario(self, ident):
        r = self.con.execute("SELECT * FROM funcionarios WHERE ident=?", (ident,)).fetchone()
        return self._montar_func(r) if r else None

    # ---------- funções (cargos) ----------
    def funcoes(self) -> dict:
        return {n: self._cfg_completa(c) for n, c in
                self.con.execute("SELECT nome, cfg FROM funcoes ORDER BY nome")}

    def salvar_funcao(self, nome, cfg, nome_antigo=None):
        nome = nome.strip()
        if nome_antigo and nome_antigo != nome:
            self.con.execute("DELETE FROM funcoes WHERE nome=?", (nome_antigo,))
            self.con.execute("UPDATE funcionarios SET funcao=? WHERE funcao=?", (nome, nome_antigo))
        self.con.execute("INSERT OR REPLACE INTO funcoes VALUES (?,?)", (nome, json.dumps(cfg)))
        self.con.commit()

    def remover_funcao(self, nome):
        self.con.execute("DELETE FROM funcoes WHERE nome=?", (nome,))
        self.con.commit()

    def qtd_na_funcao(self, nome):
        return self.con.execute("SELECT COUNT(*) FROM funcionarios WHERE funcao=?", (nome,)).fetchone()[0]

    def _cfg_completa(self, txt):
        cfg = copy.deepcopy(self.cfg_padrao())
        if txt:
            salvo = json.loads(txt)
            for k, v in salvo.items():
                if k == "jornada":
                    for dia, j in v.items():
                        cfg["jornada"][dia].update(j)
                else:
                    cfg[k] = v
        return cfg

    def salvar_funcionario(self, f):
        self.con.execute(
            "UPDATE funcionarios SET nome=?, matricula=?, funcao=?, admissao=?, demissao=?, ativo=?, cfg=? "
            "WHERE ident=?",
            (f["nome"], f["matricula"], f["funcao"], f["admissao"], f.get("demissao") or "", int(f["ativo"]),
             json.dumps(f.get("cfg_proprio", f["cfg"])), f["ident"]))
        self.con.commit()

    # ---------- batidas ----------
    def meses(self):
        rows = self.con.execute("SELECT DISTINCT substr(momento,1,7) FROM batidas ORDER BY 1 DESC")
        return [r[0] for r in rows]

    def batidas_periodo(self, ident, inicio: dt.date, fim: dt.date):
        """{data: [datetime,...]} de inicio até fim (inclusive)."""
        rows = self.con.execute(
            "SELECT momento FROM batidas WHERE ident=? AND momento>=? AND momento<? ORDER BY momento, nsr",
            (ident, inicio.isoformat(), (fim + dt.timedelta(days=1)).isoformat()))
        out = defaultdict(list)
        for (m,) in rows:
            d = dt.datetime.fromisoformat(m)
            out[d.date()].append(d)
        return out

    def idents_com_batida(self, inicio: dt.date, fim: dt.date):
        rows = self.con.execute(
            "SELECT DISTINCT ident FROM batidas WHERE momento>=? AND momento<?",
            (inicio.isoformat(), (fim + dt.timedelta(days=1)).isoformat()))
        return {r[0] for r in rows}

    # ---------- ajustes manuais ----------
    def ajustes(self, ident, inicio: dt.date, fim: dt.date):
        rows = self.con.execute(
            "SELECT * FROM ajustes WHERE ident=? AND data>=? AND data<=?",
            (ident, inicio.isoformat(), fim.isoformat()))
        out = {}
        for r in rows:
            out[dt.date.fromisoformat(r["data"])] = {
                "batidas": json.loads(r["batidas"]) if r["batidas"] else None,
                "situacao": r["situacao"] or "",
                "obs": r["obs"] or "",
                "jornada": json.loads(r["jornada"]) if r["jornada"] else None,
                "modo": r["modo"] or "",
                "conferido": bool(r["conferido"]),
            }
        return out

    def salvar_ajuste(self, ident, data: dt.date, batidas, situacao, obs, jornada, modo=None, conferido=None):
        atual = self.ajustes(ident, data, data).get(data, {})
        if modo is None:  # mantém o que já estava gravado
            modo = atual.get("modo", "")
        if conferido is None:
            conferido = atual.get("conferido", False)
        if batidas is None and not situacao and not obs and jornada is None and not modo and not conferido:
            self.con.execute("DELETE FROM ajustes WHERE ident=? AND data=?", (ident, data.isoformat()))
        else:
            self.con.execute(
                "INSERT OR REPLACE INTO ajustes (ident, data, batidas, situacao, obs, jornada, modo, conferido) "
                "VALUES (?,?,?,?,?,?,?,?)",
                (ident, data.isoformat(), json.dumps(batidas) if batidas is not None else None,
                 situacao, obs, json.dumps(jornada) if jornada else None, modo, int(bool(conferido))))
        self.con.commit()

    def marcar_conferido(self, ident, data: dt.date, valor=True):
        a = self.ajustes(ident, data, data).get(data, {})
        self.salvar_ajuste(ident, data, a.get("batidas"), a.get("situacao", ""), a.get("obs", ""),
                           a.get("jornada"), a.get("modo", ""), valor)

    # ---------- feriados ----------
    def garantir_feriados(self, ano):
        if not self.get_config(f"feriados_{ano}"):
            lista = [(d.isoformat(), n) for d, n in fer.feriados_padrao(ano)]
            for mmdd, nome in self.get_config("feriados_repetir", []):
                try:
                    lista.append((dt.date.fromisoformat(f"{ano}-{mmdd}").isoformat(), nome))
                except ValueError:
                    pass
            self.con.executemany("INSERT OR IGNORE INTO feriados VALUES (?,?)", lista)
            self.set_config(f"feriados_{ano}", True)

    def feriados(self, ano=None):
        self.garantir_feriados(ano or dt.date.today().year)
        q = "SELECT data, nome FROM feriados"
        args = ()
        if ano:
            q += " WHERE data LIKE ?"
            args = (f"{ano}-%",)
        return {dt.date.fromisoformat(d): n for d, n in self.con.execute(q + " ORDER BY data", args)}

    def salvar_feriado(self, data: dt.date, nome):
        self.con.execute("INSERT OR REPLACE INTO feriados VALUES (?,?)", (data.isoformat(), nome))
        self.con.commit()

    def remover_feriado(self, data: dt.date):
        self.con.execute("DELETE FROM feriados WHERE data=?", (data.isoformat(),))
        self.con.commit()
