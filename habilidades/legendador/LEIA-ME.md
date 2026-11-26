# Legendador (habilidade da Lumi)

Dubla, legenda e transcreve vídeos **neste computador**. Por padrão tudo é local: o vídeo, o áudio e o texto falado
não saem da máquina. A Lumi aciona por voz; não há interface.

## O que a Lumi consegue pedir

| Você diz | A Lumi chama (`legendar_dublar_video`) |
|---|---|
| "Dubla o vídeo aula.mp4 da pasta Vídeos para português e salva na Área de Trabalho" | `acao=dublar`, `video=aula.mp4`, `pasta_do_video=Vídeos`, `pasta=Área de Trabalho`, `idioma_destino=pt-BR` |
| "Coloca legenda em português nesse vídeo" (grava embaixo da imagem) | `acao=legendar`, `legenda=traduzida`, `legenda_tipo=gravada` |
| "Transcreve o vídeo e traduz para inglês, as duas juntas" | `acao=transcrever`, `transcricao=ambas`, `idioma_destino=en` |
| "Dubla separando as vozes de cada pessoa" | `falantes=true` (opcional `num_falantes=2`) |
| "Dubla com a voz mais natural" (local, Kokoro) | `voz_local=kokoro` (pede instalar o pacote e baixar ~120 MB, com autorização) |
| "Como está?" / "Para isso" | `acao=status` / `acao=cancelar` |

**Vídeos longos.** Acima de 1h20 o vídeo é dividido sozinho em partes iguais de ~1 h (3 h → 3 × 1 h), cada parte é
processada e os resultados são juntados num arquivo só (legendas com os tempos certos). Cortes e partes prontas ficam em
`trabalho\\<video>\\partes\\`, nunca na sua pasta, e são apagados no fim. Se cancelar ou falhar, a parte já pronta é
guardada e pedir de novo continua de onde parou (`motor limpar` com `"tudo": true` apaga tudo). Só dá para juntar
partes que usam o mesmo formato: nas emendas de um vídeo dublado pode haver um estalo de frações de segundo.

Se faltar o **vídeo** ou a **pasta onde salvar**, a Lumi pergunta (nunca inventa). Se já existir um arquivo com o mesmo
nome, o antigo é mantido e o novo sai como `nome (2)`. Dura minutos: roda em segundo plano e a Lumi avisa quando
termina, só depois de conferir os arquivos no disco.

| Parâmetro | Valores |
|---|---|
| `acao` | `dublar` (padrão), `legendar`, `transcrever`, `status`, `cancelar`, `instalar` |
| `video`, `pasta_do_video`, `pasta` | nome ou caminho do vídeo; pasta do vídeo; pasta de saída (obrigatória) |
| `idioma_destino` / `idioma_origem` | código (`pt-BR` padrão, `en`, `es`, `fr`...); origem vazia = detecta |
| `legenda` / `legenda_tipo` | `traduzida`\|`original` / `gravada`\|`faixa` (MKV, rápido) |
| `legenda_na_dublagem` | `nenhuma`\|`traduzida`\|`original` (legenda dentro do vídeo dublado) |
| `transcricao` | `original`\|`traduzida`\|`ambas` (extra na dublagem; padrão ao transcrever: `original`) |
| `voz_local` | só na dublagem local: `piper` (padrão, rápida, mais robótica) ou `kokoro` (mais natural, mais lenta; pt-BR, en, es, fr, it, ja, zh, hi) |
| `falantes`, `num_falantes` | separa quem fala; número de pessoas, se souber |
| `modelo_whisper` | `tiny`, `base`, `small`, `medium`, `large-v3`, `turbo` (padrão) |
| `privacidade` | `local` (padrão) ou `online` (pede autorização na tela) |
| `se_existir` | `numerar` (padrão), `substituir`, `pular` |

**Local x online.** Local usa tradução e voz do próprio computador. Dublagem local só existe em pt-BR, en, es, fr, de,
it, ru, zh, tr e uk (as que têm voz local). O modo online manda o **texto** falado ao Google Tradutor e o texto traduzido
ao serviço de voz da Microsoft (nunca o vídeo nem o áudio) e só roda com autorização na tela.

O estilo da legenda gravada (fonte, cor, fundo, posição) vem do arquivo `estilo_legenda.json` desta pasta, se existir
(foi criado pela interface temporária); sem ele usa o visual padrão.

## Requisitos

- Windows 11, Python **3.12** 64 bits (verificado; 3.10 a 3.13 aceitos pelo instalador, não verificados). Sem GPU: usa CPU.
- Dependências do motor (versões fixadas em `requirements.txt`): faster-whisper 1.2.1, sentencepiece 0.2.2,
  imageio-ffmpeg 0.6.0 (traz o FFmpeg), piper-tts 1.8.0, sherpa-onnx 1.13.8, numpy 2.5.4, huggingface-hub 2.2.0.
  Voz Kokoro (opcional, `requirements-kokoro.txt`): kokoro-onnx 0.6.1 (+ espeakng-loader, phonemizer). Fora do padrão porque
  não foi testada no Windows.
  Modo online (opcional, `requirements-online.txt`): deep-translator 1.11.4, edge-tts 7.3.1.
  Versão exata de todas as indiretas: `constraints.txt` (o instalador já o usa). Todas têm mais de 14 dias de
  publicadas, exceto `certifi` (corrige um aviso de segurança; veja `docs/SEGURANCA.md`).
- Não usa Node.js, npm nem Electron.

## Tamanhos

| Componente | Download | Disco | Como foi obtido |
|---|---|---|---|
| Pacotes Python do motor local (29 rodas) | 199 MB | ≈ 0,63 GB | **medido** (Linux, Python 3.12; no Windows pode diferir) |
| Pacotes do modo online | 0,09 MB | < 1 MB | medido |
| Interface temporária (PySide6-Essentials) | ≈ 85 MB | ≈ 0,25 GB | medido (o pacote PySide6 completo seria 252 MB / 0,67 GB) |
| Separação de falantes (2 modelos) | 46,6 MB | ≈ 46 MB | **medido** |
| Whisper `turbo` (transcrição) | ≈ 1,6 GB | ≈ 1,6 GB | estimado (a Lumi consulta o tamanho real antes de pedir autorização) |
| NLLB-200 (tradução local) | ≈ 620 MB | ≈ 620 MB | estimado |
| Voz Piper de um idioma | ≈ 65 MB | ≈ 65 MB | estimado |
| Voz Kokoro (modelo + vozes, opcional) | 120,6 MB | 120,6 MB | **medido** (GitHub thewh1teagle/kokoro-onnx) |

Típico (local, dublar para pt-BR): ≈ 2,5 GB de download e ≈ 3 GB em disco.

## Instalação (isolada nesta pasta)

A instalação é feita pelo **Setup da Lumi** (não há mais `instalar.ps1`). Na pasta do projeto, com o `.venv` da Lumi ativo:

```powershell
python setup.py --so-habilidades      # escolha "Dublar, legendar e transcrever"
```

O Setup mostra o tamanho de cada parte, cria o `.venv` desta pasta, instala os pacotes fixados (com `constraints.txt`) com os
caches redirecionados para `models\cache`, pergunta pelo modo online e pela voz Kokoro, e depois oferece baixar os modelos
(mostra o tamanho real antes). Nada global é instalado.
Para rodar na mão: `.\.venv\Scripts\python.exe -m motor ...` (ou `Activate.ps1`).

Os **modelos** não vêm no instalador: a Lumi responde `[FALTA_INSTALAR]`, pergunta e, se você aceitar, mostra na tela
os tamanhos e a origem (huggingface.co, github.com) e só baixa depois de você confirmar. Se você já tem uma pasta
`modelos\` do desenvolvimento, mova-a para `models\` (mesma estrutura) e não baixa de novo.

## Comandos do motor

`python -m motor <comando> --pedido pedido.json` (o pedido é JSON; `-` lê da entrada padrão). A saída é uma linha JSON
por evento (`progresso`, `log`, `estado`, `plano`, `resultado`, `erro`).

| Comando | O que faz |
|---|---|
| `processar` | executa o pedido (`modo`, `video`, `saida`, ...) com downloads **bloqueados** |
| `estado` | diz o que falta (pacotes, FFmpeg, modelos) para o pedido; não baixa nada |
| `instalar [--plano]` | baixa os modelos que faltam (`--plano` só lista tamanhos); é o único que libera downloads |
| `limpar` | apaga parciais de uma execução cancelada (mantém o cache da transcrição) |

Códigos de saída: 0 ok · 2 pedido inválido · 3 arquivo de entrada ausente · 4 falta componente · 5 erro no
processamento · 130 cancelado.

## Erros de instalação

Nenhum erro de instalação ocorreu nos testes (Linux, Python 3.12). A instalação **no Windows ainda não foi executada**
por quem escreveu estes scripts. Registrado até agora:

| Observado | Causa | Solução |
|---|---|---|
| `Activate.ps1` não roda (política de execução) — visto na sua sessão do PowerShell | política padrão do Windows bloqueia scripts | `Set-ExecutionPolicy -Scope Process -ExecutionPolicy RemoteSigned` (vale só na janela atual) |
| `pip-audit` apontou 13 vulnerabilidades no `pip 24.0` que vem dentro de todo venv novo | pip embutido desatualizado | o instalador roda `pip install --upgrade pip` dentro do `.venv` |

Previstos e **não verificados**: antivírus bloqueando o `ffmpeg` do pacote `imageio-ffmpeg`; caminho da pasta muito longo
(mantenha a pasta da Lumi perto da raiz); falta de espaço (veja Tamanhos).

## Segurança e privacidade

- No modo local o motor ainda liga uma **segunda trava**: qualquer conexão de rede que não seja da própria máquina falha
  (`motor/bloqueio_rede.py`, vinda da versão nova). Vale só para o Python do motor, não para o FFmpeg.
- Tudo local por padrão. Rede só para baixar modelos (autorizado na tela) e, se você autorizar, no modo online.
- Sem telemetria: `HF_HUB_DISABLE_TELEMETRY`, `DO_NOT_TRACK` e a telemetria do onnxruntime desligadas.
- Sem chaves, tokens nem senhas no código; nada disso é gravado em logs.
- O motor roda como processo à parte, sem `shell`, e a Lumi só o deixa ler e gravar nas pastas permitidas.
- Os downloads do GitHub (falantes e voz Kokoro) são verificados por SHA-256; os do Hugging Face não têm assinatura (veja `docs/SEGURANCA.md`).

Detalhes, achados da auditoria e riscos restantes: `docs/SEGURANCA.md`.

## Integrar na Lumi

Copie esta pasta (sem `.venv`, `models`, `bin`, `trabalho`, `saida`) para `c:\Projetos\Lumi\habilidades\legendador\`
e rode o Setup (`python setup.py --so-habilidades`). Nada do núcleo da Lumi é alterado. A Lumi descobre `acao.py` sozinha ao iniciar. A pasta
`ui_temporaria\` (agora com voz Kokoro, "Testar voz" e vídeos longos em partes/passo a passo) e `tests\` podem ser apagadas depois que você não precisar mais delas.

Conferir o contrato sem rodar a habilidade (aponta para a pasta da Lumi):

```powershell
$env:LUMI_RAIZ = "c:\Projetos\Lumi"
.\.venv\Scripts\python.exe -m pytest tests\test_contrato_lumi.py tests\test_acao_estatica.py -q
```

(`pytest` não vem no `.venv` padrão: `.\.venv\Scripts\python.exe -m pip install pytest==9.1.1`.)

## Desinstalar

Pelo desinstalador da Lumi (`py desinstalar.py`): ele apaga `.venv`, `models`, `trabalho`, `logs` e `bin` desta pasta, junto com o resto do que o Setup criou, e pede confirmação.

Depois apague a pasta da habilidade. Não mexe no Python do sistema, em outros projetos nem nos vídeos e legendas que a
habilidade salvou nas suas pastas.
