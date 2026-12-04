"""Feriados nacionais (Leis 662/1949, 6.802/1980 e 14.759/2023) e a Sexta-feira da Paixão.

Os municipais e estaduais são acrescentados pelo usuário na tela de configurações.
"""
import datetime as dt


def pascoa(ano: int) -> dt.date:
    a = ano % 19
    b, c = divmod(ano, 100)
    d, e = divmod(b, 4)
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = divmod(c, 4)
    l = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * l) // 451
    mes = (h + l - 7 * m + 114) // 31
    dia = ((h + l - 7 * m + 114) % 31) + 1
    return dt.date(ano, mes, dia)


FIXOS = [
    (1, 1, "Confraternização Universal"),
    (4, 21, "Tiradentes"),
    (5, 1, "Dia do Trabalho"),
    (9, 7, "Independência do Brasil"),
    (10, 12, "Nossa Senhora Aparecida"),
    (11, 2, "Finados"),
    (11, 15, "Proclamação da República"),
    (11, 20, "Dia Nacional de Zumbi e da Consciência Negra"),
    (12, 25, "Natal"),
]


def feriados_padrao(ano: int) -> list[tuple[dt.date, str]]:
    lista = [(dt.date(ano, m, d), n) for m, d, n in FIXOS]
    lista.append((pascoa(ano) - dt.timedelta(days=2), "Sexta-feira da Paixão"))
    return sorted(lista)
