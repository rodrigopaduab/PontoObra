# Padrão visual e técnico dos programas da família "Obra"

Referência para outros programas (ex.: medições de obra) parecerem do mesmo grupo do **PontoObra**.
O código de referência está neste repositório: `tema.py` (cores, estilos, ícone) e `app.py` (estrutura das telas).

## Identidade
- Nome no padrão **<Algo>Obra** (PontoObra, MediçãoObra…), escrito junto, com a primeira letra de cada parte maiúscula.
- Ícone: quadrado de cantos bem arredondados com degradê laranja (`#f7893b` em cima → `#d9520a` embaixo),
  um desenho branco no centro que representa o programa (no PontoObra é um relógio com ponteiros azul-escuros `#1d2939`)
  e o selo verde redondo (`#22a06b`) com um "✓" branco no canto inferior direito. Gerado por código em `tema.desenhar_icone()`.
- Fonte: Segoe UI (Windows), 10 pt na interface.

## Cores (tema escuro é o padrão; claro é opcional em Configurações → Aparência)
Copiar o dicionário `TEMAS` de `tema.py` inteiro. Principais do escuro:
- Acento laranja `#f07a2e` (hover `#d9651c`), acento suave `#3a2a20`
- Fundo `#14181e`, superfícies `#1c2129` / `#232a34`, elevado `#2a323e`, bordas `#2f3744`
- Barra superior `#0f1217`, barra lateral `#171b22`
- Texto `#e7eaef`, secundário `#98a2b3`, fraco `#6b7585`
- Estados: falta/erro `#4a2327`, alerta `#463b18`, ok `#1d3a2a`, informativo `#1b2f4b`; positivo `#4cc38a`, negativo `#ff6b6b`
A folha de estilos (`QSS`) e a paleta (`paleta()`) de `tema.py` devem ser reaproveitadas como estão,
aplicadas com `tema.aplicar(app, "escuro")` (estilo Fusion, paleta fixa — não depende do modo escuro do Windows).

## Estrutura da janela
1. **Barra superior** (50 px, `#topo`): ícone 30 px + nome em branco 14 pt negrito; menus em botões com seta
   (`#menuTopo`, abrem subíndice; o ativo fica laranja); à direita o contexto atual em duas linhas
   (título branco + subtítulo cinza) e o botão de ação principal laranja (`#botaoImportar`).
2. **Barra lateral** opcional (150–210 px, `#lateral`) com lista de navegação (`#listaMeses`: item selecionado laranja).
3. **Subabas** com sublinhado laranja (QTabWidget em document mode).
4. **Cartões** (`#cartao`): fundo superfície, borda 1 px, raio 12 px, margens internas 12–18 px.
5. **Painel lateral de resumo** (`#painelResumo`, ~214 px): título grande, rótulos cinza à esquerda e valores
   em negrito à direita, separadores finos, valor final grande em verde/vermelho.
6. **Tabelas**: cabeçalho cinza em negrito 9 pt, linhas que se ajustam à altura disponível (`TabelaAjustavel`),
   cores de estado no fundo da linha, edição com duplo clique; texto informativo em `#textoFraco`.
7. **Botões**: primário laranja (`objectName="primario"`), secundário com borda, link laranja (`"link"`).
8. Busca com campo arredondado (`#busca`) e ícone 🔍 no texto de exemplo.
Telas pensadas para caber em 1366×768 sem rolagem lateral.

## Técnica (igual ao PontoObra)
- Python 3.12 + PySide6; dados em SQLite no arquivo `%LOCALAPPDATA%\<Nome>\<nome>.db`
  (fora da pasta do programa; aba Configurações → Dados com cópia de segurança e importação).
- Exportações: PDF com reportlab, Excel com openpyxl (fórmulas visíveis, sem linhas de grade, molduras).
- `versao.py` com `VERSAO` e `REPO`; `atualizador.py` consulta a última Release pública do GitHub
  (sem token), baixa o `<Nome>-Setup-X.Y.Z.exe` e roda em modo silencioso.
- Empacotamento: `<Nome>.spec` (PyInstaller, pasta única) + `installer.iss` (Inno Setup, instalação por usuário
  em `%LOCALAPPDATA%\Programs\<Nome>`, sem administrador, em português) + `.github/workflows/instalador.yml`
  (gera ao publicar a Release no site, roda `--autoteste` com dados fictícios e anexa o instalador).
- Textos da interface em português, sem jargão técnico; nada de dados pessoais no repositório (`.gitignore`).
