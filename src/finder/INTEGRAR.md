# Integrar: Arquivos comprime e expande como o Finder (zip, tar.*, 7z, rar)

Mudanças em `scripts/remote/arquivos/finder/`:

- `arquivos.py`: seção nova "pacotes" (Compactar/Expandir em thread, progresso no rodapé, folha de senha, lista
  na Visualização Rápida), `Janela.abrir` expande pacotes, `--expandir` na linha de comando. Regras do projeto
  mantidas: cópia/movimento/Lixeira seguem pelo `kioclient5`; nada do usuário é apagado (só a pasta temporária
  oculta `.<nome>.*.expandindo` e o `.<nome>.zip.parcial` que o próprio trabalho criou, quando falha ou é parado).
- `teste_arquivos.py`: 12 casos novos (72 no total).
- `arquivos-expandir.desktop` (novo): o "Utilitário de Compactação" (NoDisplay), para abrir pacotes **fora** do
  Arquivos (Mesa, downloads do Chrome) também expandindo ao lado em vez de abrir o Ark.

Motores: zip e tar.gz/tgz/tar.xz/tar.bz2 pelo Python (sempre presente, sem pacote novo); 7z, rar e zip com AES pelo
`7z` (7-Zip), se instalado. O Ark segue instalado e no "Abrir com".

## 1. Instalação

`40-desktop.sh`, junto do `install -Dm755 "$ARQ/finder/arquivos.py" /usr/local/bin/arquivos`:

```bash
install -Dm644 "$ARQ/finder/arquivos-expandir.desktop" /usr/local/share/applications/arquivos-expandir.desktop
```

Pacote (75-macos.sh, linha `apt_i … xdotool zip qttranslations5-l10n`): acrescentar `7zip` (universe, ~2 MB, LGPL;
expande .7z e zip com AES). Para .rar, também `7zip-rar` (multiverse, licença unRAR, só descompactar) — se o
multiverse não estiver habilitado, fica sem: os Arquivos avisam em português e sugere "Abrir com ▸ Ark".

```bash
apt_i 7zip
```

`70-usuario.sh`, junto dos outros `padrao` (o pacote abre no próprio Arquivos, como o Utilitário de Compactação
do Mac; o Ark continua em "Abrir com"):

```bash
padrao arquivos-expandir.desktop application/zip application/x-compressed-tar application/x-xz-compressed-tar \
  application/x-bzip-compressed-tar application/x-bzip2-compressed-tar application/x-tar application/x-7z-compressed \
  application/vnd.rar
```

## 2. Testes (85-testes.sh)

Nada a acrescentar: o bloco "Arquivos (o nosso Finder)" já roda `finder/teste_arquivos.py` (agora 72 casos;
o comentário "~40 casos" pode virar "~70 casos"). Precisa do `zip` (já no 75-macos) para o caso da senha; o caso
do .7z só roda com o `7zip` instalado (sem ele, passa sem conferir). O tempo cresce ~40 s (compressão de 48 MB
no caso do progresso).

## 3. docs/DECISOES.md

```
| 2026-12-24 | Arquivos expande e comprime sozinho (zip/tar pelo Python, 7z/rar pelo 7-Zip); Ark só em "Abrir com" | Como o Finder e o Utilitário de Compactação: sem janela do Ark, resultado ao lado e selecionado |
| 2026-12-24 | Expansão numa pasta oculta temporária na mesma pasta, renomeada no fim | Nada pela metade aparece; um item no topo sai direto, vários vão para "nome"; conflito vira "nome 2" |
| 2026-12-24 | Senha de zip pedida numa folha e passada ao 7z pela entrada padrão | Nunca em log, disco ou na linha de comando (`ps`) |
```

## 4. scripts/publicar/apps.py (página dos Arquivos)

Em `itens`, trocar o 3º item e acrescentar dois depois dele:

```python
'Nova pasta (⌘⇧N) já abre para renomear; Duplicar (⌘D); Ir para a Pasta (⌘⇧G); Desfazer (⌘Z)',
'Comprimir cria "nome.zip" (ou "Arquivo.zip") ao lado, já com o nome para trocar; abrir um zip, tar.gz, tar.xz, 7z ou rar expande ao lado, sem abrir outro programa',
'Trabalhos longos mostram o progresso no rodapé, com botão de parar; zip com senha pede a senha numa folha; a prévia rápida de um pacote lista o que há dentro',
```

Em `itens_en`:

```python
'New Folder (⌘⇧N) opens straight into renaming; Duplicate (⌘D); Go to Folder (⌘⇧G); Undo (⌘Z)',
'Compress makes "name.zip" (or "Archive.zip") next to the items, ready to rename; opening a zip, tar.gz, tar.xz, 7z or rar expands it in place, without opening another app',
'Long jobs show their progress in the status bar, with a stop button; password-protected zips ask in a sheet; Quick Look on an archive lists its contents',
```

Sem atalhos novos (abrir = ⌘↓/⌘O, já na página). EQUIVALENCIAS: o Utilitário de Compactação do Mac:

- pt: `| Utilitário de Compactação | O próprio Arquivos: abrir um zip/tar/7z expande ao lado; Comprimir no clique direito (o Ark fica em "Abrir com") | sim |`
- en: `| Archive Utility | Files itself: opening a zip/tar/7z expands it in place; Compress on right-click (Ark stays in "Open With") | yes |`

## 5. Marca

Os textos novos não citam o nome do Finder; títulos de aviso e da janelinha de progresso usam
`marca.nome('arquivos')`, como o resto do arquivo. O nome "Utilitário de Compactação" é o do Mac em português e
não depende da marca.

## 6. Limites

- Mesa: o clique duplo num pacote na Mesa segue o padrão do sistema; com o `padrao` acima ele também expande.
- Prévia de .tar.xz/.tar.gz muito grande lista só o que couber em 1,5 s ("mostrando os primeiros N").
- Sem 7-Zip, zip com criptografia ZipCrypto expande pelo Python (devagar em arquivos grandes); com AES, só com 7-Zip.
- Capturas no modo claro feitas num HOME falso não pegaram o tema Kvantum claro; as do modo escuro (sessão real)
  são as representativas.
