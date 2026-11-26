# Habilidade `baixar_videos` (Lumi)

Baixa um vídeo (ou só o áudio) de um link, por voz. Roda neste computador com **yt-dlp + FFmpeg**, sem conta, sem cookies, sem telemetria e sem atualização automática.

> **Estado desta entrega:** código, motor e testes foram verificados no Linux. No Windows, só os testes Python foram rodados (40 de 41 passaram na primeira rodada; as 2 falhas eram vazamento do teste para a pasta Downloads real, já corrigido com isolamento total e uma trava). **A habilidade não foi instalada nem usada de verdade no Windows.** A seção [Não testado no Windows](#não-testado-no-windows) lista o que falta.

## O que a Lumi consegue pedir por voz
Ferramenta `baixar_video`:

| Frase | Parâmetros |
|---|---|
| "Baixe este vídeo <link> em Downloads" | `acao=baixar`, `url`, `pasta=Downloads` |
| "Baixe só o áudio desse link em Vídeos" | `formato=mp3` (ou `m4a`, `opus`) |
| "Baixe em 720p, MKV" | `qualidade=720`, `formato=mkv` |
| "Como está o download?" | `acao=status` |
| "Cancela o download" / "para" | `acao=cancelar` (ou `parar_execucao`) |
| "Instala o baixador de vídeos" | `acao=instalar` (pede confirmação na tela) |

Sem link ou sem pasta, a ferramenta devolve a pergunta; **nunca inventa** nenhum dos dois. Pastas aceitas: Downloads, Vídeos, Documentos, Área de Trabalho e subpastas existentes delas (se o `file_controller` da Lumi estiver disponível, ele é usado primeiro). A pasta **não é criada**.
`formato`: mp4 (padrão), mkv, mp3, m4a, opus. `qualidade`: `melhor` (padrão) ou a altura (720, 1080). Uma playlist, uma transmissão ao vivo e vídeo com DRM são recusados com mensagem clara.
A Lumi só diz "baixado" depois de `VERIFICADO:`: arquivo existe, tamanho > 0 e duração lida pelo `ffprobe`.

## Requisitos
- Windows 10/11 x64. Nada de Python além do da Lumi; **a habilidade não usa nenhum pacote Python de terceiros** (só biblioteca padrão), então não há `.venv` nem `requirements.txt`.
- Node.js: **não precisa instalar**. A habilidade baixa um `node.exe` portátil, versão **24.13.1** (a mesma que você já usa), para `bin\`. O Node do sistema não é usado.
- `tar.exe` do Windows (vem no Windows 10/11) para abrir o ZIP do FFmpeg.

## Tamanhos
| Componente | Onde | Tamanho |
|---|---|---|
| Pasta da habilidade (código, motor, testes) | `habilidades\baixar_videos\` | **1348 KB, 91 arquivos (medido)** |
| `motor\dist\baixar-videos-motor.mjs` | motor empacotado (zod e yt-dlp-bridge embutidos) | **528,1 KB (medido)** |
| node.exe portátil 24.13.1 | `bin\node.exe` | **87,2 MB** de download (91.406.496 bytes; medido no nodejs.org) |
| yt-dlp 2026.10.21 | `bin\yt-dlp.exe` | **17,1 MB** (17.880.111 bytes; medido no GitHub) |
| FFmpeg GPL (BtbN) | `bin\ffmpeg\` | **192,3 MB** de ZIP baixado (201.656.870 bytes; a release `latest` muda com o tempo). O motor extrai só `ffmpeg.exe`, `ffprobe.exe` e a licença e descarta o ZIP; o espaço final dos `.exe` **não foi medido**. |
| **Download total** | | **296,5 MB** (medido em 29/10/2026 pelo `docs\conferir-antes-de-instalar.ps1`) |

Espaço em disco depois de instalado: **não medido** (some `node.exe` + `yt-dlp.exe` + os dois `.exe` do FFmpeg depois de extraídos). Rode `docs\conferir-antes-de-instalar.ps1` de novo para ver os números do dia.
Na instalação, a Lumi também mostra na tela o tamanho que o servidor informou para cada item, e só baixa se você autorizar.

## Instalação (isolada na pasta)
1. Copie a pasta para `C:\Projetos\Lumi\habilidades\baixar_videos\` e reinicie a Lumi. Nenhum arquivo do núcleo da Lumi é alterado.
2. Peça por voz "instala o baixador de vídeos" (ou use `acao=instalar`) e confirme na tela. Tudo vai para `habilidades\baixar_videos\bin\`:
   - `node.exe` (+ `node.json` com o SHA-256 registrado),
   - `yt-dlp.exe`, `ffmpeg\ffmpeg.exe`, `ffmpeg\ffprobe.exe`, `manifest.json` (hashes).
3. Nada é gravado fora da pasta, exceto o vídeo que você pediu. Caches do yt-dlp ficam em `cache\`, o log em `logs\`, a pasta de trabalho em `saida\_tmp\`.

**Conferir o hash do node.exe por conta própria (recomendado, uma vez):** o `SHASUMS256.txt` do nodejs.org informou, em 29/10/2026, `e3be0545990c90995d7bf3a7af5d64af1f2e0fc1bbd9b79c27f7abc1e9676e50  win-x64/node.exe`. Esse valor **ainda não foi conferido por outra fonte**, então não está fixado no código. Para fixar: `Get-FileHash "C:\Program Files\nodejs\node.exe" -Algorithm SHA256` (se o seu Node 24.13.1 foi instalado pelo instalador oficial, é o mesmo binário); se bater com a linha acima, cole o hash em `NODE_SHA256_FIXADO` (`bvlib\nodeportatil.py`). Sem isso, o hash vem do próprio nodejs.org (mesma origem).

## Comandos do motor (CLI), para diagnóstico
O motor lê **um** pedido JSON no stdin e escreve eventos JSON no stdout. Ele não aceita comando, caminho de programa nem argumento livre. Em PowerShell, dentro da pasta da habilidade:
```powershell
$h = (Get-Location).Path
function Motor($pedido) { $pedido | ConvertTo-Json -Compress | & "$h\bin\node.exe" "$h\motor\dist\baixar-videos-motor.mjs" }
Motor @{ cmd='status';  dataDir=$h }                                   # estado e hashes dos componentes
Motor @{ cmd='probe';   dataDir=$h; url='<link>' }                     # título, duração, qualidades
Motor @{ cmd='download'; dataDir=$h; url='<link>'; format='mp4'; quality='best'; stageDir="$h\saida\_tmp\teste" }
```
Códigos de saída: 0 ok, 1 erro, 2 pedido inválido, 130 cancelado. A habilidade chama o motor com `--cancel-on-eof` (cancela se a Lumi morrer).

## Teste do yt-dlp com o node portátil (necessário para YouTube)
O motor passa `--js-runtimes node:<bin\node.exe>` ao yt-dlp (no lugar do `ELECTRON_RUN_AS_NODE`). Teste real, com um link do YouTube:
```powershell
$h = "C:\Projetos\Lumi\habilidades\baixar_videos"
& "$h\bin\yt-dlp.exe" --js-runtimes "node:$h\bin\node.exe" -F "<link>"   # o que o motor faz
& "$h\bin\yt-dlp.exe" --js-runtimes node -F "<link>"                      # variante pedida (usa o node do PATH)
```
**Passou** se aparecer a tabela de formatos (com vídeo e áudio) sem avisos de falha ao resolver o desafio JS (`n challenge` / `signature`). Se falhar, guarde o texto exato do erro.

## Erros de instalação, causa e solução
**Nenhum registrado:** a instalação ainda não foi executada no Windows. Ao executar, anote aqui o erro exato, a causa e a solução usada. Pontos a verificar, sem presumir que ocorrem: antivírus/SmartScreen bloqueando ou pondo em quarentena `node.exe` / `yt-dlp.exe` (o `status` passaria a mostrar `ausente`); o `tar.exe` falhando ao extrair o FFmpeg; caminho longo (o nome do arquivo baixado é limitado a 150 bytes, mas o caminho total depende de onde a Lumi está). A política de execução do PowerShell não afeta a habilidade (não há venv nem `Activate.ps1`).

## Segurança e privacidade
- Detalhes e riscos: `docs\CONEXOES-EXTERNAS.md`. Nada sai sozinho: só há rede quando você instala ou baixa.
- Origens permitidas para baixar componentes: `nodejs.org`, `github.com`, `*.githubusercontent.com` (https, cada redirecionamento conferido).
- Sem chaves, tokens, cookies, nem URL completa em logs, mensagens ou histórico (vira `<link>`; só o domínio aparece). O motor recebe um ambiente mínimo (as chaves da Lumi não passam).
- yt-dlp roda sem arquivo de configuração e sem plugins; só links http(s) sem usuário/senha.
- O vídeo é baixado numa pasta de trabalho própria e só aparece no destino depois de pronto; cancelar apaga só essa pasta de trabalho. Um arquivo existente nunca é sobrescrito (vira `nome (2).ext`).
- **Riscos restantes:** (1) o hash do `node.exe` vem do mesmo site, e a assinatura GPG não é verificada (por isso o `NODE_SHA256_FIXADO`); (2) a release `latest` do FFmpeg (BtbN) é móvel e sem assinatura; (3) o yt-dlp fica fixo e quebra quando os sites mudam, a atualização é manual (`motor\src\core\binaries\sources.ts`); (4) o fallback que lê o HTML de uma página não resolve DNS, então um nome público que aponte para IP interno não é bloqueado; (5) o bundle foi gerado com `zod 3.25.76 (v4)` por falta de rede, e não com o `zod 4.6.7` fixado, e não há `package-lock.json` (veja abaixo); (6) `npm audit` não foi executado (sem rede onde foi construído).

## Recompilar o motor (só se mudar o código)
```powershell
cd .\motor
npm install          # esbuild 0.28.2 e zod 4.6.7 (gera o package-lock.json; depois use npm ci)
npm run build        # gera dist\baixar-videos-motor.mjs (e .sha256)
npm test             # 64 testes do motor
```
Em uso, **não há `node_modules`**: o `.mjs` é autossuficiente.

## Testes da ponte (Python, sem pacote extra)
```powershell
python -m unittest discover -s tests -t . -v
$env:LUMI_ROOT="C:\Projetos\Lumi"   # opcional: usa o action_loader real da Lumi
```
Os testes **não escrevem fora de uma pasta temporária** (as pastas reais do usuário são isoladas e há uma trava que reprova o teste se o destino sair dela).

## Não testado no Windows
- **Cancelar com Job Object** (`bvlib\jobobject.py`): o código e o tamanho das estruturas (144 bytes) foram conferidos, mas **`CreateJobObjectW`/`AssignProcessToJobObject`/`TerminateJobObject` nunca rodaram no Windows**. Teste: inicie um download longo, diga "cancela", e confira no Gerenciador de Tarefas que `node.exe`, `yt-dlp.exe` e `ffmpeg.exe` sumiram. Repita com "para" (`parar_execucao`). Se o Job falhar, o plano B é `taskkill /T /F`.
- `node.exe` portátil: download, hash, `--version`, e rodar o motor com ele.
- yt-dlp com `--js-runtimes node:<node.exe>` em vídeo do YouTube.
- Instalação de yt-dlp e FFmpeg pelo motor no Windows (`tar.exe`, hashes).
- Pastas conhecidas do Windows (OneDrive, "Área de Trabalho") em `bvlib\destino.py`: o teste `PastasConhecidasReais` roda só no Windows e imprime as 4 pastas encontradas (confira se são as suas). A integração com o `actions.arquivos.file_controller` real continua não testada.
- Voz, tela de confirmação e aviso ao terminar, na Lumi de verdade.
- Download real de qualquer site (nenhum foi feito).

## Integrar e desinstalar
- **Integrar:** copiar a pasta para `C:\Projetos\Lumi\habilidades\` e reiniciar a Lumi.
- **Desinstalar:** feche a Lumi e apague a pasta `habilidades\baixar_videos\`. Isso remove node.exe, yt-dlp, FFmpeg, cache, logs e a pasta de trabalho, sem tocar em Node/Python/Git do sistema, nem em outros projetos, nem nos vídeos já baixados.
