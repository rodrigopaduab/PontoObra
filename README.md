# PontoObra

Controle de ponto para obra a partir do **AFD** do relógio (Portaria 671/2021 e 1510/2009).

- Lê o AFD e organiza as batidas (entrada, almoço, saída) com regras de jornada por função ou por funcionário.
- Calcula horas trabalhadas, extras 50% e 100%, débito, faltas e diárias, com a tolerância do art. 58 §1º da CLT.
- Separa pendências (batida faltando, batida fora das regras) para conferência.
- Exporta a folha de ponto em **PDF** (duas vias para assinatura) e a planilha **Excel** com fórmulas.
- Tema escuro, calendário do mês, cadastro de funcionários, funções e feriados.

## Instalar

Baixe o `PontoObra-Setup-X.Y.Z.exe` em **rodrigopaduab/PontoObra-releases** e execute.
Não precisa de Python nem de permissão de administrador. Depois disso o programa se atualiza sozinho.

Os dados ficam em `%LOCALAPPDATA%\PontoObra\ponto.db` (fora da pasta do programa, não vão para o GitHub
e não são apagados na desinstalação). Cópia de segurança: **Configurações → Dados**.

## Publicar uma versão nova

1. Altere `VERSAO` em `versao.py` (ex.: `1.1.0`) e faça o commit.
2. Crie uma tag anotada com o texto do que mudou e envie:
   ```
   git tag -a v1.1.0 -m "O que mudou nesta versão"
   git push origin main v1.1.0
   ```
3. O GitHub Actions gera o executável, roda o autoteste, monta o instalador (Inno Setup)
   e publica em `PontoObra-releases`. O texto da tag aparece no aviso de atualização.

Precisa do segredo **RELEASES_TOKEN** neste repositório (token fine-grained com
*Contents: Read and write* só no `PontoObra-releases`).

## Rodar pelo código (desenvolvimento)

```
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt
.venv\Scripts\python app.py
```
