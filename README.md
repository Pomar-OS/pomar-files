🇧🇷 Português · [🇺🇸 English](README.en.md)

# Pomar Arquivos

O gerenciador de arquivos: barra lateral, ícones, lista e colunas, prévia rápida com espaço, Lixeira com Pôr de Volta e servidores de rede.

Faz parte do **[Pomar OS](https://github.com/Pomar-OS/pomar-os)**, que dá o jeito do Mac a qualquer computador com Ubuntu 24.04, principalmente aos Macs antigos. O desenvolvimento acontece no `pomar-os`; este repositório é uma cópia sincronizada a cada versão, para quem quer estudar ou reaproveitar só este programa.

![Arquivos](https://raw.githubusercontent.com/Pomar-OS/pomar-os/main/docs/imagens/arquivos-colunas.webp)

## O que faz

- Visões em ícones, lista e colunas (⌘1, ⌘2, ⌘3), com miniaturas de fotos e vídeos
- Prévia rápida com a barra de espaço (imagem, PDF, texto, áudio e vídeo); as setas trocam o arquivo
- Nova pasta (⌘⇧N) já abre para renomear; Duplicar (⌘D); Ir para a Pasta (⌘⇧G); Desfazer (⌘Z)
- Comprimir cria "nome.zip" (ou "Arquivo.zip") ao lado, já com o nome para trocar; abrir um zip, tar.gz, tar.xz, 7z ou rar expande ao lado, sem abrir outro programa
- Trabalhos longos mostram o progresso no rodapé, com botão de parar; zip com senha pede a senha numa folha; a prévia rápida de um pacote lista o que há dentro
- Copiar e colar; ⌘⌥V move; o rodapé mostra os itens e o espaço livre
- Clique direito igual ao do macOS: arquivo, pasta, vários itens, área vazia, Lixeira, barra lateral, discos e servidores
- Rede na barra lateral e Conectar ao Servidor (⌘K); ⏏ para ejetar discos e desconectar servidores
- Excluir sempre manda para a Lixeira; cópias e movimentos passam pelo KIO do KDE
- Atende o "Mostrar na pasta" dos navegadores (D-Bus org.freedesktop.FileManager1)

## Atalhos

| Atalho | O que faz |
|---|---|
| Espaço | prévia rápida |
| Enter | renomear |
| ⌘↓ / ⌘↑ | abrir / pasta de cima |
| ⌘⌫ | mover para a Lixeira |
| ⌘I | informações |
| ⌘⇧. | arquivos ocultos |
| ⌘F | buscar |

## Usar

O jeito mais simples é instalar o Pomar OS inteiro: veja o [guia de instalação](https://github.com/Pomar-OS/pomar-os/blob/main/docs/INSTALAR.md).

Para estudar ou rodar só este programa num Ubuntu 24.04 com KDE Plasma 5, o código está em `src/` (com `src/comum/`, a biblioteca comum dos apps). As dependências de cada app estão na etapa `75-macos.sh` do pomar-os.

Os nomes que aparecem na tela vêm do pacote de marca (`src/comum/marca.py`).

## Testes

Os arquivos `teste_*.py` rodam sem tela (`QT_QPA_PLATFORM=offscreen`), com dados e serviços falsos.

## Licença e autores

GPL-3.0. Criado por **Alan Grossi** e **Claude** (Anthropic), 2026.

