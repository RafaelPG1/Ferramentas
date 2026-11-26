# Conexões externas da habilidade `baixar_videos`

Levantamento por leitura do código desta versão. Se uma conexão não está aqui, a habilidade não deve fazê-la.

## O que ela faz sozinha
**Nada.** Ao carregar, não abre conexão. Sem telemetria, anúncios, relatórios de erro, checagem de atualização nem servidor do autor.

## Conexões que existem
| # | Destino | Quando | Quem faz | O que sai | Controle |
|---|---|---|---|---|---|
| 1 | `nodejs.org` — `SHASUMS256.txt` e `win-x64/node.exe` (v24.13.1); medição de tamanho (HEAD / Range 0-0) | Ao autorizar/instalar | Python (`urllib`) | IP e User-Agent `baixar_videos/0.2` | Só https, host `nodejs.org`, cada redirecionamento conferido; limite de tamanho; SHA-256 conferido |
| 2 | `github.com` → `*.githubusercontent.com` — yt-dlp 2026.10.21, FFmpeg (BtbN) e `checksums.sha256`; medição de tamanho | Ao autorizar/instalar | Python (só medir) e motor (baixar) | IP | Allowlist em cada salto; SHA-256 do yt-dlp fixado no código; do FFmpeg pelo checksums da mesma release |
| 3 | Site do vídeo e CDNs | Ao baixar | **yt-dlp** (filho do motor) | IP, URL, cabeçalhos do yt-dlp | http(s) validado; sem cookies; `--ignore-config`, sem plugins; ambiente reduzido |
| 3b | HTML da página colada | **Só** se o yt-dlp disser "endereço não suportado" | motor (fetch do Node) | IP, URL, User-Agent de navegador comum | Hosts internos/loopback bloqueados **antes** de cada salto; até 5 redirecionamentos; 2 MB e 20 s; sem cookies; DNS não resolvido (limite) |
| 4 | YouTube: desafio JS | Em vídeos do YouTube | yt-dlp + `node.exe` portátil (`--js-runtimes node:<caminho>`) | Nada além do item 3 | Scripts vêm dentro do `yt-dlp.exe` fixado; `--remote-components` não é usado |

## Não existe (verificado por busca no código)
Telemetria/analytics · crash reports · upload de logs · atualização automática · cookies do navegador · login/senha enviados ao yt-dlp (o catálogo de opções do `yt-dlp-bridge` as lista, mas o código da habilidade não as usa) · servidor próprio.

## Privacidade local
Log em `logs\baixar_videos.log` (até 512 KB, depois rotaciona): só horário, domínio, formato, bytes e código de erro. Mensagens e histórico da Lumi trocam URLs por `<link>`. O motor recebe só variáveis de ambiente de sistema/proxy (sem chaves da Lumi).

## Riscos residuais
Ver "Riscos restantes" no `LEIA-ME.md`.
