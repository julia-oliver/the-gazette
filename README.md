# The Gazette: seu jornal diário do Substack no Kindle

Todo dia, às 5h, o seu computador lê as newsletters que você assina no Substack e monta um EPUB. A edição tem uma **capa de jornal** (masthead, manchete, colunas e fotos em tons de cinza), e cada artigo é diagramado como página de jornal. O arquivo é publicado num **gist secreto** do GitHub, e um plugin do KOReader baixa a edição quando o Kindle acorda.

```
Windows (tarefa agendada, 5h) ──► build.py ──► gist secreto (latest.epub)
                                                       │
                                                       ▼
                                 KOReader (plugin "Jornal da manhã") ──► estante
```

> **Por que no computador e não na nuvem?** O Substack usa a Cloudflare, que bloqueia
> os servidores do GitHub Actions (e de outras nuvens) com uma verificação anti-robô.
> A partir de uma conexão doméstica o acesso funciona normalmente.

## Estrutura

| Caminho | O que é |
|---|---|
| `config.yaml` | nome do jornal, seu usuário e newsletters, regras de seleção, tamanho da tela |
| `build.py` | descobre suas assinaturas, coleta, limpa, seleciona, gera a capa e o EPUB |
| `templates/` | `capa.html` (primeira página), `jornal.css`, `artigo.html`, `sumario.html` |
| `fonts/` | Abril Fatface, Great Vibes, Old Standard TT, PT Serif (todas OFL) |
| `windows/` | `instalar.cmd` (rode uma vez) e `gerar.py` (rodado pela tarefa agendada) |
| `kindle/koreader/plugins/jornal.koplugin/` | plugin do KOReader que baixa a edição |
| `samples/` | newsletters fictícias para testar sem internet |

## Instalação no Windows (uma vez)

1. **Programas necessários.** No PowerShell, se ainda não tiver:
   ```
   winget install Python.Python.3.12
   winget install Git.Git
   ```
2. **Baixe o projeto** para uma pasta fixa **fora de Documentos/OneDrive**, por exemplo a sua pasta de usuário:
   ```
   cd $HOME
   git clone https://github.com/julia-oliver/the-gazette
   ```
   Pastas sincronizadas (OneDrive) ou protegidas pelo antivírus (*Acesso controlado a pastas*) podem bloquear os arquivos.
3. **Crie um gist secreto** em [gist.github.com](https://gist.github.com):
   - nome do arquivo: `edicao.txt`
   - conteúdo: qualquer coisa
   - clique em **Create secret gist** e copie o link da página.
4. **Rode `windows\instalar.cmd`** (dois cliques no Explorer). Ele:
   - instala as dependências e o navegador usado para desenhar a capa;
   - pede o link do gist;
   - gera e publica a primeira edição. Se o Git pedir login no GitHub, entre com a sua conta; isso só acontece desta vez;
   - cria a tarefa agendada **The Gazette**;
   - abre uma pasta com o plugin do Kindle **já configurado**.
5. **Instale o plugin no Kindle:** copie essa pasta `jornal.koplugin` para `koreader/plugins/` no Kindle e reinicie o KOReader.

### Quando a edição é gerada

- **Todo dia às 5h.** Se o computador estiver em suspensão, o Windows o acorda para isso. Em notebooks, isso depende da opção *Permitir temporizadores de ativação* do plano de energia.
- **Se às 5h o computador estiver desligado,** a edição é gerada assim que ele for ligado, ou quando você entrar no Windows.
- Se já existe a edição do dia, a tarefa não faz nada.
- **Para gerar na hora:** rode `.venv\Scripts\python windows\gerar.py --forcar`.
- **Log:** `%LOCALAPPDATA%\TheGazette\gazette.log`.

O Kindle sempre baixa a **edição mais recente** que encontrar. Se o computador gerou a edição na véspera à noite, você lê essa de manhã.

## No Kindle

O plugin busca a edição nova quando:
- o Kindle sai da proteção de tela;
- o Wi-Fi conecta;
- o KOReader é aberto.

A partir das 5h, se o Wi-Fi estiver desligado, ele liga, baixa e desliga de novo (no máximo a cada 3 horas). As edições ficam em `documents/Jornal/`, e as que passaram de 7 dias são apagadas.

O menu **Ferramentas → Jornal da manhã** tem as opções **Abrir a edição mais recente**, **Baixar agora**, **Entrega automática** e **Último status**.

Na estante, a capa de jornal vira a miniatura do livro. Cada edição é marcada como **série** "The Gazette", numerada pela edição, para aparecer agrupada nas estantes que agrupam por série.

## Suas newsletters

`config.yaml` → `substack`:
- **`usuario`:** seu @. O jornal busca sozinho as assinaturas visíveis no seu perfil.
- **`extras`:** lista fixa das suas newsletters (pelo subdomínio). Garante que o jornal funcione mesmo se a busca automática falhar. **Coloque cada item entre aspas.**
- **`ignorar`:** newsletters que você não quer no jornal.

O repositório é atualizado sozinho: antes de cada edição, `gerar.py` roda `git pull`. Então você pode editar o `config.yaml` direto no GitHub.

## Personalizar

- **Quantidade:** `selecao.max_artigos` e `selecao.max_por_publicacao`.
- **Curadoria com IA:** `curadoria.ativa: true` no `config.yaml`, mais a variável de ambiente `ANTHROPIC_API_KEY` no Windows. O Claude escolhe e ordena os textos, e o primeiro vira a manchete.
- **Visual:** `templates/capa.html` (primeira página) e `templates/jornal.css` (artigos).

## Testar sem publicar

```
.venv\Scripts\python build.py --amostra      # edição de teste em out\
```

## Limitações

- Embeds (vídeos, tweets, enquetes) são removidos. Imagens viram JPEG em tons de cinza.
- O jornal só sai nos dias em que o computador for ligado.
