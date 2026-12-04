# PontoObra

Controle de ponto para obra a partir do **AFD** do relógio (Portaria 671/2021 e 1510/2009).

- Lê o arquivo AFD e organiza as batidas (entrada, almoço, saída) com regras de jornada por função ou por funcionário.
- Calcula horas trabalhadas, extras 50% e 100%, débito, faltas e diárias, com a tolerância do art. 58 §1º da CLT.
- Separa pendências (batida faltando, batida fora das regras) para conferência.
- Exporta a folha de ponto em **PDF** (duas vias para assinatura) e a planilha **Excel** com fórmulas.
- Tema escuro, calendário do mês, cadastro de funcionários, funções e feriados.

## Rodar

Windows: clique duas vezes em `1 - Abrir o programa.bat` (instala o Python e as dependências na primeira vez).

Manual: `python -m venv .venv`, `pip install -r requirements.txt`, `python app.py`.

## Dados

Tudo fica em `ponto.db` (SQLite), na pasta do programa. Esse arquivo **não** vai para o repositório.

## Publicar uma versão

1. Altere `VERSAO` em `versao.py` (ex.: `1.1.0`).
2. `python ferramentas/gerar_pacote.py` gera `dist/PontoObra-v1.1.0.zip`.
3. Crie uma Release com a tag `v1.1.0` e anexe o zip. O texto da Release aparece no aviso de atualização.

O programa procura a última Release pela API do GitHub usando um token *fine-grained* somente leitura
(Contents: Read-only, apenas este repositório), configurado em **Configurações → Atualizações**.
