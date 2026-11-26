# Legendador / Dublador

Programa de terminal (Windows) que **dubla vídeos** (troca a voz original por uma voz sintética em outro idioma, padrão **português do Brasil**), e também transcreve e gera legendas SRT.

```
python main.py                          # abre o MENU, pergunta a PASTA e deixa escolher os vídeos
python main.py --modo dublar            # dubla os vídeos da pasta entrada\ em pt-BR, sem menu
python main.py aula.mp4 --modo dublar --idioma en
python main.py "C:\\Videos\\video.mp4" --modo traduzir --embutir
```

## Escolher a pasta e os vídeos

Sem informar o vídeo, o programa **pergunta a pasta**: cole o caminho (ou arraste a pasta para a janela do terminal), ou
aperte só Enter para abrir a janela de escolher pasta. Ele lista os vídeos da pasta (com tamanho, duração e se vão ser
divididos) e você escolhe: `1`, `1,3`, `2-4` ou `t` (todos); `p` volta para escolher outra pasta. Se você informar o
vídeo na linha de comando (`python main.py "C:\Videos\aula.mp4"`), não pergunta nada.

## Vídeos muito longos (divisão em partes)

O áudio inteiro era carregado na memória, então vídeos de várias horas travavam. Agora, acima de **1h20**, o vídeo é
dividido em partes **iguais de ~1 hora** (1h30 → 2 × 45 min; 3h → 3 × 1h; 10h → 10 × 1h), cada parte é processada
(transcrição, tradução, dublagem...) e os resultados são **juntados** no fim: um `.srt` só (com os tempos certos), um
vídeo dublado só. O corte não recodifica (rápido, sem perda).

- As partes ficam numa pasta própria: `saida\<video>\partes\` (ou `<pasta de saída>\<video> (partes)\` na interface).
  Dentro: `cortes\` (os pedaços do vídeo) e `resultados\` (o que cada parte gerou). Ao terminar com sucesso a pasta é
  **apagada** (ocupa o dobro/triplo do vídeo); `--manter-partes` guarda.
- **Cada parte pronta já pode ser assistida:** ao terminar a parte 1, ela aparece em `resultados\` (o programa avisa o
  caminho); o mesmo para a 2, 3... Quando todas terminam, **o programa pergunta se pode juntar** ("Juntar agora" / "Não
  juntar" / "Abrir a pasta das partes"). Se responder "não juntar", as partes ficam como estão; rodando o mesmo vídeo de
  novo ele pergunta outra vez (sem refazer nada). Na interface há a caixa **"Vídeos longos: juntar as partes
  automaticamente (sem perguntar)"**, que dá para ligar/desligar a qualquer hora, até durante o processamento. No
  terminal: `--juntar-auto` junta sem perguntar.
- Se cair no meio (queda de luz, fechou a janela), rode o mesmo comando de novo: as partes prontas são reaproveitadas.
- O idioma falado é detectado na 1ª parte e usado nas outras (evita uma parte ser tratada como outro idioma).
- `--parte-min 90` muda o tamanho da parte; `--parte-min 0` nunca divide.
- Antes de cortar, confere o espaço livre em disco e avisa se não der.
- Nas emendas entre partes de um vídeo dublado pode haver um estalo/pausa de frações de segundo.

## Cortar primeiro e perguntar parte por parte (`--passo-a-passo`)

Para vídeos enormes: o programa **corta tudo primeiro** em `<saída>\cortes\` e, **antes de cada parte**, pergunta se pode
processar (`S` sim, `p` pular, `t` sim e todas as restantes sem perguntar, `n` parar aqui). Os resultados de cada parte
vão para `<saída>\traducao\` e **nada é apagado**. Pode parar quando quiser e rodar o mesmo comando depois: o corte e as
partes prontas são reaproveitados. No fim (todas prontas) pergunta se junta num arquivo só. Na interface: caixa
"Vídeos longos: cortar primeiro e perguntar parte por parte". Vale para qualquer modo (dublar, traduzir...).

```
python main.py "C:\...\manhwa.mp4" --modo dublar --voz kokoro --voz-nome pf_dora --idioma pt-BR --saida "C:\...\manhwa" --saida-direta --passo-a-passo
```

### Continuar de uma parte específica / juntar só algumas

- Rodar o mesmo comando de novo **continua de onde parou**: as partes prontas são puladas sozinhas e ele pergunta pelas
  pendentes. Para ir direto numa parte: `--partes 2,3` (ou `2-5`), sem perguntas.
- "Pronta" = o resultado ainda existe em `traducao\`. Se você apagar o resultado da parte 1, ela volta a contar como
  pendente; se apagar o **corte** de uma parte pendente, só esse corte é refeito. Trocar voz/idioma entre partes não
  apaga as partes já prontas.
- **Juntar só as que sobraram:** rode de novo e, na pergunta, responda `j` ("só juntar as já prontas"); na interface,
  o botão "Só juntar as já prontas". O arquivo sai como `manhwa_partes_2-3_dublado.mp4` (e legendas `.srt`), com a linha
  do tempo começando na primeira parte incluída. Só junta se houver 2 ou mais partes prontas.
- **Apagar as partes depois de juntar:** terminada a junção, ele **pergunta** se quer apagar os cortes e os resultados
  das partes que entraram nela (mostra quantos MB libera). Padrão = manter (`N`); só apaga se responder `s` (interface:
  botão "Apagar as partes"; fechar a janela não apaga nada). O arquivo juntado nunca é apagado. Se rodar o mesmo comando
  depois, as partes apagadas contam como pendentes e são refeitas.

## Testar a voz antes de dublar

Interface: botão **"Testar voz…"** (rodapé). Digite o texto, escolha o idioma e ouça o **Edge** (online, mais natural;
envia só o texto à Microsoft; fica desligado no "Modo 100% local") e o **Piper** (local, mais robótico). "Buscar mais
vozes do Edge" lista todas as vozes do idioma; "Usar esta voz na dublagem" já preenche a janela principal.
Terminal: `python main.py --testar-voz` (ou dois cliques em `testar_voz.bat`). Na 1ª vez o Piper baixa a voz (~60 MB).

## Menu (ao rodar `python main.py` sem `--modo`)

| Opção | O que faz | Saída |
|---|---|---|
| **1 — Somente transcrever** | transcreve e gera a legenda no idioma original; **não** traduz nem dubla | `transcricao.json`, `<video>.<idioma>.srt` |
| **2 — Traduzir e gerar legendas** | traduz as falas e gera os `.srt`; não dubla | + `<video>.pt-BR.srt` |
| **3 — Dublar vídeo** (Enter = padrão) | traduz, gera a voz, sincroniza e exporta o vídeo | **só `<video>_dublado.mp4`**. Legendas, transcrição e trilha são apagadas ao terminar; `--manter-arquivos` guarda tudo |

Nas opções 2 e 3 ele pergunta o idioma de destino (Enter = `pt-BR`). Por argumento: `--modo transcrever|traduzir|dublar` (ou `1|2|3`).
Sem terminal interativo e sem `--modo`, roda como antes (modo 2).

> **Por que antes não saía vídeo?** Só `--embutir`/`--embutir-solta` geravam vídeo, e apenas com a *legenda gravada*. Não existia dublagem. Agora a opção 3 gera o MP4 dublado.

## Como a dublagem funciona (modo 3)

1. FFmpeg extrai o áudio e o **faster-whisper** transcreve com tempos.
2. As falas são agrupadas em frases e **traduzidas** (Google online; se falhar, NLLB local).
3. Cada frase vira áudio com **voz sintética**:
   - **Edge TTS** (padrão): vozes neurais da Microsoft (pt-BR: *Francisca* feminina, *Antonio* masculina). **Online**, sem chave, ótima qualidade. É um serviço não oficial: pode mudar ou sair do ar.
   - **Piper** (offline): voz local em CPU (pt-BR: `pt_BR-faber-medium`, masculina). A voz (~60 MB) é baixada **uma vez** para `modelos\piper\`. Só há vozes masculinas em pt-BR.
   - `--voz auto` (padrão) usa o Edge e, se não houver internet, o Piper para o vídeo inteiro. `--voz edge` / `--voz piper` forçam um deles. `--genero m` troca para voz masculina; `--voz-nome` escolhe uma voz específica.
4. **Sincronia**: cada voz começa quando a fala original começava. Se a voz traduzida for mais longa que o tempo disponível, ela é **acelerada** (até `--vel-max`, padrão 1,5x). Se ainda assim não couber, empurra as falas seguintes um pouco; no fim o programa informa quantas foram aceleradas e o atraso máximo.
5. O **FFmpeg** troca o áudio: a **imagem original é copiada sem recodificar** (se o formato não permitir, recodifica em H.264 sozinho) e a fala original é **silenciada** (`--original-volume 0.15` deixa o original baixinho ao fundo).

### Limitações (honestas)

- **Uma única voz** para o vídeo todo (não separa quem fala) e **sem clonar a voz original**.
- A fala original é silenciada junto com a música/efeitos do vídeo (não há separação de voz e fundo). Com `--original-volume` o original volta baixinho, **inclusive a fala original**.
- Dublagem automática costuma soar mais "lida" que atuada, e a tradução automática pode errar: revise o `.srt` traduzido.
- Frases traduzidas longas são aceleradas; vídeos com fala muito rápida podem ficar corridos ou levemente atrasados.
- Vozes Piper pré-configuradas: pt-BR, en, es, fr, de, it, ru, zh, tr, uk. Outros idiomas: use o Edge ou `--voz-nome` com uma voz do Piper.
- Se a dublagem falhar no meio, a transcrição e as vozes já geradas ficam salvas e rodar de novo continua de onde parou; elas só são apagadas quando o MP4 sai com sucesso.

## Legendar vídeo (`--modo legendar`)

Grava a legenda no vídeo, **embaixo**, e entrega só o vídeo legendado (`<video>.legendado.mp4`).

- `--legenda original|traduzida`: no idioma falado, ou traduzida para `--idioma` (padrão: traduzida);
- `--legenda-tipo fixa|solta`: **fixa** = gravada na imagem (MP4; aparece em qualquer player, mas re-codifica o vídeo,
  então é lento) | **solta** = faixa que o player liga/desliga (MKV; rápida, não mexe na imagem);
- `--manter-arquivos` entrega também os `.srt`.

Tamanho: com a legenda **gravada**, a fonte e a largura das linhas se ajustam ao formato do vídeo. Em vídeo
horizontal (16:9) fica como sempre; em vídeo **vertical** (TikTok/Reels/Shorts, 9:16) a letra é proporcional à
largura e as linhas ficam mais curtas (~29 caracteres), em no máximo 2 linhas. Vídeos de celular gravados "deitados"
com rotação (metadado) são tratados como verticais. O mesmo vale para quadrado e 4:3.

Precisão: na legenda **original** cada bloco começa na palavra realmente falada (usa o tempo de cada palavra do
Whisper). Na **traduzida** o início e o fim de cada frase são reais, mas, quando a frase vira 2+ blocos, o tempo
interno é repartido pelo tamanho do texto (as palavras traduzidas não correspondem às faladas). Os textos dependem
do Whisper (nomes próprios e termos técnicos podem sair errados; o `glossario.txt` ajuda na tradução) e do
tradutor: nenhuma legenda automática é 100% correta, então vale revisar o `.srt` (use `--manter-arquivos`).
Só funciona com arquivos que têm imagem (áudio puro é recusado antes de transcrever).

## Estilo da legenda (só para legenda GRAVADA na imagem)

Na interface: **"Estilo da legenda…"** (aparece quando a legenda é gravada na imagem). Dá para escolher fonte (instalada
ou um arquivo `.ttf`/`.otf`), tamanho (100% = o automático, que já se adapta ao formato do vídeo), cor do texto,
contorno (liga/desliga e cor), fundo atrás do texto (liga/desliga, cor e opacidade) e posição (altura e alinhamento
esquerda/centro/direita). A **prévia** é desenhada pelo próprio FFmpeg/libass que grava a legenda de verdade, sobre um
fundo do mesmo formato do vídeo (ou um quadro dele); clique/arraste na prévia para mudar a altura.

Mover a legenda (arrastar na prévia ou o controle "Altura") é **instantâneo**: a legenda é desenhada uma vez como uma
camada e só é deslocada na janela, sem chamar o FFmpeg; parado o arraste, ela é redesenhada de verdade (exata). Mudar
fonte, tamanho, cores ou fundo precisa redesenhar (o fundo/quadro do vídeo fica em cache e não é refeito).

O estilo fica salvo em `estilo_legenda.json` (na pasta do programa). Na linha de comando: `--estilo-legenda
estilo_legenda.json`; campos ausentes usam o padrão. Na legenda em **faixa** (MKV) quem desenha é o player, então o
estilo não se aplica.

Limites: a largura das linhas é calculada para uma fonte "média" (como a Arial); fontes muito largas podem quebrar uma
linha a mais, e fontes muito estreitas deixam linhas mais curtas do que o necessário. Se a fonte escolhida não for
encontrada, o FFmpeg usa outra sem avisar: a prévia mostra isso.

## Dublar e legendar ao mesmo tempo

Em `--modo dublar`, `--com-legenda` grava a legenda **no próprio vídeo dublado** (sai um arquivo só, dublado e legendado):
`--legenda traduzida` (mesmo idioma da dublagem, padrão) ou `original` (idioma falado), e `--legenda-tipo fixa`
(gravada na imagem, MP4; re-codifica a imagem, mais lento) ou `solta` (faixa ligável, MKV, rápida).
A tradução já é feita para dublar, então a legenda traduzida não custa tradução extra.

## Quando já existe um arquivo com o mesmo nome (saída direta)

`--se-existir numerar|substituir|pular`:

- **numerar** (padrão): nada é apagado. Todos os arquivos daquele vídeo ganham o mesmo número:
  `video_dublado (2).mp4`, `video (2).pt-BR.srt`... (se só um deles já existia, o conjunto inteiro é numerado);
- **substituir**: sobrescreve o que já existia na pasta;
- **pular**: se o resultado principal já existe, nem processa o vídeo (não gasta tempo).

Em qualquer opção, dois vídeos de mesmo nome (ex.: `a\\aula.mp4` e `b\\aula.mp4`) processados na mesma execução para a
mesma pasta **nunca se sobrescrevem**: o segundo vira `aula (2)`.

## Separação de falantes (opcional, 100% local)

Por padrão a dublagem usa **uma voz só**. Com `--falantes` (na interface: "Separar falantes") o programa descobre
quem está falando e:

- **dublagem:** cada pessoa recebe uma voz diferente (Edge alterna feminina/masculina; no Piper, que tem uma voz por
  idioma, a diferença é só de **tom**, o que soa menos natural). Use `--voz-nome "voz1, voz2"` para escolher uma
  voz por falante, na ordem em que começam a falar;
- **transcrição:** as linhas ganham `Falante 1:`, `Falante 2:`... (só quando há mais de um falante).

`--num-falantes N` informa quantas pessoas há (0 = descobrir sozinho; informar costuma acertar mais).

Privacidade: roda na CPU com `sherpa-onnx`; o áudio não sai do computador. O que usa a internet é só o download
**único** dos modelos (~46 MB, do GitHub) para `modelos\diarizacao\`; depois funciona offline. Com a variável
`LEGENDADOR_OFFLINE=1` (a interface define ao marcar "Bloquear downloads") o download nem é tentado.

Limites: falas que se **sobrepõem** (um interrompe o outro) não são separadas; vozes muito parecidas podem ser
juntadas (informe `--num-falantes`); a numeração segue a ordem de fala, não a identidade da pessoa.

## Como funciona

1. **FFmpeg** extrai o áudio.
2. **faster-whisper** (Whisper em CTranslate2, CPU, int8) transcreve com tempos por palavra e filtro de silêncio (VAD).
3. Os trechos são agrupados em **frases** (a tradução com contexto fica melhor que trecho a trecho).
4. **Tradução**: Google (online, gratuito, sem chave) por padrão; se falhar, cai sozinho para o **NLLB-200 600M local** (offline). `--tradutor local` força offline, `--tradutor google` força online.
5. Cada frase traduzida é redividida em blocos de até 2 linhas, com o tempo distribuído dentro do intervalo em que a frase foi falada, sem sobreposição e com duração mínima de leitura.
6. Escreve os `.srt` e, se pedido, o vídeo com legenda.

## Instalação

1. Python **3.11 ou 3.12** (python.org, marque *Add python.exe to PATH*). Python 3.13 não foi verificado.
2. Dê dois cliques em `instalar.bat` (cria `.venv` e instala as dependências).
3. FFmpeg: `winget install Gyan.FFmpeg` (abra um novo terminal depois). Sem ele, o programa tenta usar o binário do pacote `imageio-ffmpeg`, mas **`--embutir` (legenda gravada na imagem) exige um FFmpeg com o filtro `subtitles`**, o que o build da Gyan tem.

Uso: `.venv\Scripts\python main.py "C:\Videos\video.mp4"`

## Pastas

`entrada\` é onde você coloca os vídeos (um nome solto como `aula.mp4` é procurado ali; caminhos completos também funcionam). `saida\` recebe os resultados.

## Saída

```
saida\
  meu_video\
    meu_video.pt-BR.srt        legenda traduzida
    meu_video.en.srt           legenda no idioma original (o código é o idioma detectado)
    transcricao.json           transcrição salva (reaproveitada se rodar de novo; --refazer ignora)
    meu_video_dublado.mp4      modo 3: vídeo dublado (_dublado_es.mp4 etc. se o idioma não for pt-BR)
    meu_video.pt-BR.dublagem.wav  modo 3: só a trilha dublada
    _vozes\                    modo 3: cache das vozes geradas
    meu_video.legendado.mp4    só com --embutir
    meu_video.legendado.mkv    só com --embutir-solta
```
O SRT é UTF-8 sem BOM (funciona em VLC, mpv, YouTube, Premiere, FFmpeg). Se algum player antigo mostrar acentos errados, abra o arquivo no Bloco de Notas e salve como "UTF-8 com BOM".

## Opções

| Opção | Padrão | Para quê |
|---|---|---|
| `--modo` | menu | `transcrever`, `traduzir` ou `dublar` (ou 1/2/3) |
| `--idioma` | `pt-BR` | idioma de destino (legendas e dublagem) |
| `--voz` / `--genero` / `--voz-nome` | `auto` / `f` | motor (`edge`, `piper`), gênero e voz da dublagem |
| `--vel-max` | `1.5` | aceleração máxima da voz para caber no tempo |
| `--original-volume` | `0` | volume do áudio original ao fundo (0 = silenciado) |
| `--origem` | `auto` | idioma falado |
| `--modelo` | `turbo` | `tiny`, `base`, `small`, `medium`, `turbo`, `large-v3` |
| `--tradutor` | `auto` | `auto`, `google`, `local` |
| `--embutir` / `--embutir-solta` | desligado | gera vídeo com legenda |
| `--saida` | `.\saida` | pasta base |
| `--glossario` | `glossario.txt` | `termo=tradução`, aplicado ao texto original antes de traduzir (melhor esforço) |
| `--threads` | metade dos núcleos lógicos | threads de CPU |
| `--parte-min` | `60` | tamanho das partes de vídeos longos (0 = nunca dividir) |
| `--manter-partes` | — | não apaga a pasta das partes ao terminar |
| `--refazer` | — | ignora a transcrição salva |

Idiomas: pt-BR, pt, en, es, fr, de, it, ru, zh, ja, ko, ar, hi, tr, vi, th, id, pl, nl, uk, cs, sv, ro, el, he.


> **Erro `mkl_malloc: failed to allocate memory`?** Faltou RAM para o modelo. O programa agora tenta sozinho com menos threads e depois com modelos menores (`turbo` → `small` → `base` → `tiny`), avisando qual usou. Para evitar a espera, feche navegador/programas pesados ou rode direto com `--modelo small`.

## Modelos, espaço e requisitos (baixados na primeira vez, para a pasta `modelos\`)

| Modelo | Disco (aprox.) | RAM em int8 (números publicados em benchmarks de terceiros, não medidos aqui) |
|---|---|---|
| Whisper `small` | ~0,5 GB | ~1 a 1,5 GB |
| Whisper `turbo` (large-v3-turbo) | ~1,6 GB | ~1,5 GB |
| NLLB-200 600M int8 (só se o tradutor local for usado) | ~0,62 GB | não medido |

Com 16 GB de RAM, nenhum deles é problema de memória. **O que não dá para garantir sem rodar na sua máquina é a velocidade** (veja Limitações).

## Testes

```
python -m unittest testes.test_partes testes.test_gui -v
```
Ver "Limitações" para o que esses testes cobrem e não cobrem.

## Limitações (leia)

- **Velocidade no i5-10210U não foi medida.** O `turbo` é bem mais pesado que o `small` em CPU. Se um vídeo de 10 min demorar demais, use `--modelo small` (pior em idiomas que não sejam inglês/espanhol/etc. e em termos técnicos).
- **Tradução online (Google)** usa o endpoint gratuito sem chave via a biblioteca `deep-translator`: não é um serviço garantido, pode limitar requisições ou mudar sem aviso. Só o **texto** é enviado; o vídeo e o áudio nunca saem do computador. Para nada sair da máquina: `--tradutor local`.
- **Tradução local (NLLB 600M)** é menos fluente que a do Google, e o modelo usado tem licença **CC-BY-NC** (uso não comercial).
- `pt-BR`: o Google usa o código `pt` (na prática, português do Brasil); o NLLB usa `por_Latn`. Nenhum dos dois garante variante brasileira estrita.
- Termos técnicos e nomes próprios podem sair errados na transcrição e na tradução. Revise o `.srt` (é texto puro) quando for importante.
- A distribuição do tempo dentro de uma frase longa é **proporcional ao tamanho do texto**, não alinhamento palavra a palavra: o início e o fim da frase seguem a fala, mas a divisão interna em blocos é aproximada.
- Um idioma falado só (sem separar vozes). Música alta ou fala muito baixa podem gerar trechos perdidos ou "alucinações" do Whisper; há filtros, mas não são perfeitos.
- `--embutir` recodifica o vídeo em H.264 (CRF 20, preset `veryfast`) e o áudio em AAC 192 kbps: em CPU leva pelo menos o tempo do vídeo ou mais. `--embutir-solta` não recodifica, mas muitos players de TV/celular ignoram faixas de legenda em MKV.
- O áudio de cada parte é carregado na RAM (≈ 230 MB por hora): por isso vídeos longos são divididos em partes de ~1 h.

## Estrutura

```
main.py          linha de comando e fluxo
transcricao.py   faster-whisper
traducao.py      Google (online) e NLLB (local), glossário
legendas.py      frases -> blocos -> SRT
video.py         FFmpeg (áudio, legenda solta, legenda fixa)
partes.py        divisão de vídeos longos em partes e junção dos resultados
linguas.py       tabela de idiomas
testes/          testes unitários e de integração
```

## Vozes locais: Piper x Kokoro

- **Piper**: rápida, mais robótica. O nome tem o *nível de qualidade*: `x_low` e `low` (modelo pequeno, som mais fraco),
  `medium` (o equilíbrio; é o `faber`) e `high` (modelo maior, melhor, mais lento). É só o tamanho/qualidade do modelo.
- **Kokoro**: mais natural, porém mais lenta (perto do tempo real em CPU comum). pt-BR: `pf_dora` (feminina),
  `pm_alex` e `pm_santa` (masculinas). Escolha "Somente Kokoro" na interface ou `--voz kokoro`. Na 1ª vez baixa ~120 MB
  para `modelos\kokoro\`. Compare tudo no botão "Testar voz…".

## Velocidade

- `--rapido` (ou a caixa "Modo rápido"): Whisper `small` (se o modelo for o `turbo`), busca gulosa (beam 1) e sem tempo por palavra (volta com `--falantes`). Bem mais rápido, um pouco menos preciso.
- Voz: o Edge (padrão em `--voz auto`) usa 8 pedidos simultâneos e quase não gasta CPU; o Kokoro é local e mais lento.
- No fim de cada vídeo/parte aparece "Tempo por etapa: ..." para ver onde o tempo foi.
- A montagem lê WAV direto e decodifica/acelera as frases em paralelo.
- Dica: notebook na tomada, plano "Alto desempenho", navegador fechado.

## Transcrição na nuvem (Groq) e nomes próprios

- `--asr groq`: Whisper **large-v3** em GPU na nuvem do Groq (~190× mais rápido que o tempo real; $0,111 por hora de áudio; plano gratuito: ~2 h de áudio por hora e 8 h por dia, depois ele espera). `--asr groq-turbo`: turbo ($0,04/h, um pouco menos preciso). Dados em 2026-11-10; confira em console.groq.com.
- O **áudio** do vídeo é enviado ao Groq. Precisa de uma chave: crie em console.groq.com e defina a variável de ambiente
  `GROQ_API_KEY` (Windows: `setx GROQ_API_KEY "sua_chave"`, feche e abra o terminal). A chave nunca é gravada em arquivo.
  Não funciona com "Modo 100% local".
- Nomes: `--nomes "Sung Jin-woo, Cha Hae-in"` (e os termos do `glossario.txt`) vão como dica para o Whisper escrever certo,
  no modo local e no Groq. Nenhum reconhecimento de voz acerta 100%: confira os nomes na legenda gerada.
