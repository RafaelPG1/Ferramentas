# Avisos de terceiros

## Código vendorizado (MIT)
Copiados sem alteração de `packages/` do projeto Arroxy (https://github.com/antonio-orionus/Arroxy), cada pacote com seu LICENSE:

- `vendor/yt-dlp-bridge` v0.6.2 — MIT, © 2026 Antonio Orionus (`vendor/yt-dlp-bridge/LICENSE`)
- `vendor/ytdlp-errors` — MIT, © 2026 Antonio Orionus (`vendor/ytdlp-errors/LICENSE`)

Nenhum outro código do Arroxy (licenciado GPL-3.0-or-later) foi copiado; o nome e a identidade "Arroxy" não são usados.

## Programas baixados em tempo de execução (NÃO redistribuídos neste projeto)
- **yt-dlp** — https://github.com/yt-dlp/yt-dlp (licença: Unlicense; o `.exe` oficial embute outros componentes, veja a página da release). Baixado do GitHub na máquina do usuário.
- **FFmpeg, build GPL da BtbN** — https://github.com/BtbN/FFmpeg-Builds . Licença GPL; o texto exato vem em `LICENSE.txt` dentro do zip e é copiado para `bin\ffmpeg\FFMPEG-LICENSE.txt`. Código-fonte do FFmpeg: https://ffmpeg.org/ ; scripts de build: repositório da BtbN. O motor apenas executa `ffmpeg.exe` como processo separado (não o liga ao código do app).
  - **Se um dia a habilidade passar a incluir o FFmpeg**, a habilidade passa a *distribuir* um binário GPL: será preciso incluir o texto da licença e a oferta/link do código-fonte correspondente à versão incluída.

## Programa baixado e usado em tempo de execução
- **Node.js** (portátil, `bin/node.exe`, v24.13.1) — https://nodejs.org , licença MIT (texto completo em https://github.com/nodejs/node/blob/main/LICENSE). Baixado do site oficial na máquina do usuário; não redistribuído aqui.

## Dependências npm (só para recompilar o motor)
zod (MIT) e esbuild (MIT). Em uso, nada de npm: o motor é um arquivo só com zod e os dois pacotes vendorizados embutidos.

## Código próprio
Licença do código próprio (`motor/src/cli`, `bvlib/`, `acao.py`, `tests/`): **ainda não definida** — decisão do autor.
