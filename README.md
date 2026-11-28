# The Gazette — seu jornal diário do Substack no Kindle

Todo dia, às 4h37, o GitHub Actions lê as newsletters que você assina no Substack. Ele monta um EPUB com uma **capa de jornal** (masthead, manchete, colunas e fotos em tons de cinza) e cada artigo diagramado como página de jornal. O arquivo é publicado num endereço secreto. Um plugin do KOReader baixa a edição quando o Kindle acorda.

```
Suas assinaturas do Substack ──► GitHub Actions 04:37 ──► GitHub Pages /<segredo>/latest.epub
                                   build.py                         │
                                                                    ▼
                                         KOReader (plugin "Jornal da manhã") ──► estante
```

## Estrutura

| Caminho | O que é |
|---|---|
| `config.yaml` | nome do jornal, seu usuário do Substack, regras de seleção, tamanho da tela |
| `build.py` | descobre suas assinaturas, coleta, limpa, seleciona, gera a capa e o EPUB |
| `templates/` | `capa.html` (primeira página), `jornal.css`, `artigo.html`, `sumario.html` |
| `fonts/` | Abril Fatface, Great Vibes, Old Standard TT, PT Serif (todas OFL) |
| `samples/` | newsletters fictícias para testar sem internet |
| `.github/workflows/edicao-diaria.yml` | agendamento diário + publicação |
| `kindle/koreader/plugins/jornal.koplugin/` | plugin do KOReader que baixa a edição |

## 1. Configurar

Em `config.yaml`, coloque seu @ do Substack em `substack.usuario` (o que aparece em `substack.com/@seu-usuario`). Opcionalmente, mude o nome do jornal.

O jornal usa **todas as newsletters que você assina**. Assinatura nova entra sozinha; para tirar alguma, use `substack.ignorar`. Para incluir uma que você não assina, use `substack.extras`.

## 2. Publicar (GitHub)

1. Crie um repositório (pode ser público, porque o endereço do arquivo fica num secret) e envie esta pasta.
2. **Settings → Pages → Source: GitHub Actions**.
3. **Settings → Secrets and variables → Actions → New repository secret**:
   - `JORNAL_SEGREDO`: uma sequência aleatória, por exemplo a saída de `python -c "import secrets;print(secrets.token_urlsafe(16))"`
   - `SUBSTACK_SID` (recomendado): sua sessão do Substack. Veja abaixo.
   - `ANTHROPIC_API_KEY` (opcional): só se ativar `curadoria.ativa: true`.
4. **Actions → Edição diária → Run workflow** para gerar a primeira edição.
5. Confira se abre: `https://SEU-USUARIO.github.io/SEU-REPO/SEU-SEGREDO/latest.epub`

> Mantenha o segredo para você. A edição contém textos de terceiros e é só para leitura pessoal.
> O GitHub pausa agendamentos em repositórios sem commits há 60 dias. Se isso acontecer, ele avisa por e-mail e um clique reativa.

### `SUBSTACK_SID`: assinaturas ocultas e posts pagos

Sem ele, o jornal só vê as assinaturas visíveis no seu perfil público, e os posts pagos chegam cortados (com o aviso "Prévia"). Com ele, o jornal vê a lista completa e busca o texto inteiro **das newsletters que você paga**, usando a sua própria sessão.

1. Entre em substack.com no navegador do computador.
2. Abra as ferramentas do desenvolvedor (F12) → **Application** (Chrome) ou **Armazenamento** (Firefox) → **Cookies** → `https://substack.com`.
3. Copie o **valor** do cookie `substack.sid` e salve como o secret `SUBSTACK_SID` no GitHub.

Esse valor funciona como uma senha da sua conta: guarde só como secret, nunca no `config.yaml`. Ele deixa de valer se você sair da conta em todos os dispositivos, ou depois de algumas semanas ou meses. Quando os posts pagos voltarem a chegar como "Prévia", é só copiar de novo.

Os endpoints do Substack usados para assinaturas e posts pagos não são oficiais. Se mudarem, essas duas funções podem parar até serem ajustadas. Os posts gratuitos continuam chegando pelo RSS.

## 3. Instalar no Kindle (KOReader)

1. Edite `kindle/koreader/plugins/jornal.koplugin/config.lua` e coloque sua `url_base` (o endereço acima, sem `/latest.epub`).
2. Conecte o Kindle via USB e copie a pasta `jornal.koplugin` para `koreader/plugins/` na raiz do Kindle.
3. Reinicie o KOReader.
4. Para testar, vá em **Menu → Ferramentas → Jornal da manhã → Baixar agora**.

### Como a entrega funciona

O plugin tenta baixar a edição do dia (a partir das 5h) quando:
- o Kindle **sai da proteção de tela**;
- o **Wi-Fi conecta**;
- o KOReader **é aberto**.

Se o Wi-Fi estiver desligado, ele liga, baixa e desliga de novo (`ligar_wifi` no `config.lua`). As edições ficam em `documents/Jornal/` com o nome `Jornal AAAA-MM-DD.epub`. Ao baixar uma nova, as que passaram de 7 dias são apagadas, junto com o progresso de leitura delas.

O Kindle não acorda sozinho de madrugada: a edição chega alguns segundos depois que você liga o aparelho de manhã.

O menu **Jornal da manhã** também tem as opções **Abrir a edição de hoje**, **Entrega automática** (liga/desliga) e **Último status**, útil quando algo dá errado.

### Na estante

- A capa de jornal vira a capa do livro, então aparece como miniatura no modo mosaico.
- Cada edição tem o título "The Gazette — 28 nov. 2026" e é marcada como **série** "The Gazette", numerada pela edição. Estantes que agrupam por série (como a Project: Title) mostram as edições juntas e em ordem.
- Se a estante não mostrar a capa de uma edição nova, atualize a pasta ou abra-a uma vez.

## Testar no computador

```bash
pip install -r requirements.txt
python -m playwright install chromium
python build.py --amostra        # edição de teste em out/
python build.py                  # edição real (use SUBSTACK_SID=... na frente, se quiser)
```

## Personalizar

- **Tamanho da capa**: `capa.largura/altura` (já está em 1072×1448, o do Kindle 11ª geração).
- **Quantidade**: `selecao.max_artigos` e `selecao.max_por_publicacao`.
- **Curadoria com IA**: `curadoria.ativa: true` e escreva seus `interesses`. O Claude escolhe e ordena os textos, e o primeiro vira a manchete.
- **Visual**: `templates/capa.html` (primeira página) e `templates/jornal.css` (artigos).

## Limitações

- Embeds (vídeos, tweets, enquetes) são removidos. Imagens viram JPEG em tons de cinza.
- Posts pagos de newsletters que você não paga aparecem como "Prévia".
