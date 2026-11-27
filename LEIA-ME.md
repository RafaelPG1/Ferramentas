# Ferramentas

App de janelas (PySide6): uma caixa de habilidades da Lumi, organizada em áreas na barra lateral.

| Habilidade | O que faz de verdade | Pasta |
|---|---|---|
| `baixar_videos` | **Baixa** vídeo/áudio de um link (yt-dlp + FFmpeg). *Não cria vídeo.* | `habilidades/baixar_videos/` |
| `fluxo` | **Copia, move e exclui** pastas/arquivos com conferência de hash (SHA-256) e proteção de pastas do sistema | `habilidades/fluxo/` |
| `duplicadas`, `renomear`, `texto` | Ferramentas próprias deste app (sem internet): achar arquivos idênticos, renomear em lote, contar/limpar/trocar texto | `app/duplicadas.py`, `app/renomear.py`, `app/texto.py` |
| `legendador` | Transcreve (Whisper), traduz (NLLB ou Google), **legenda** e **dubla** (Piper, Kokoro ou Edge), separa falantes, divide vídeos longos | `habilidades/legendador/` |

O legendador é a versão nova (`legendador.zip`). O código dele está intacto; só o arquivo `main.py` dele virou `legendador_main.py`, porque o `main.py` da raiz é o ponto de entrada deste projeto. A janela própria dele (`gui.py`) não é aberta: o app usa as peças dela (trabalho em segundo plano, janela de estilo da legenda, janela de teste de voz, perguntas de vídeo longo).

## Como abrir

O ponto de entrada é o **`main.py`**, na pasta raiz.

- Primeira vez: dois cliques em **`instalar.bat`** (ou `python main.py --instalar`). Cria o `.venv` e instala os pacotes (alguns GB: o motor de transcrição e as vozes trazem bibliotecas grandes; leva vários minutos).
- Depois: dois cliques em **`iniciar.bat`**, ou no terminal `python main.py`.
- Não precisa ativar o ambiente: se existir `.venv`, o `main.py` se relança dentro dele sozinho, de qualquer pasta e com qualquer Python.

Precisa de Windows 10/11 e **Python 3.12** (python.org, marque "Add to PATH"). Node.js é opcional: se tiver Node 22+ ele é usado; senão o app baixa um portátil.

Depois de abrir: página **Instalação** → ela verifica sozinha → instale o baixador (~296 MB) e os modelos do uso que quiser (Whisper `small` ~0,5 GB, tradução ~0,6 GB, voz Piper ~65 MB). Cada botão mostra o tamanho e pede confirmação. Se você pular esta etapa, o programa avisa o que vai baixar na primeira execução e pede confirmação. Nada baixa sem você aceitar.

## Barra lateral (áreas) e abas

A barra lateral mostra **só as áreas**: Vídeo, Arquivos, Sistema. Ao clicar numa área, as ferramentas dela aparecem em **abas** no alto da tela:

- **Vídeo**: abas *Baixar* | *Legendar*; dentro de *Legendar*, uma segunda linha com *Legendar arquivo* e *Link → Legenda*.
- **Arquivos**: abas *Copiar, mover e excluir* (Copiar e mover | Excluir, em vermelho) e *Organizar* (Duplicadas | Renomear em lote | Comparar pastas | Espaço em disco); *Copiar, mover e excluir* também tem **Backup incremental**.
- **Texto**: uma ferramenta só, sem abas.
- **Vídeo** ganhou os grupos *Editar* (Extrair áudio | Comprimir | Cortar trecho | Juntar vídeos) e, em *Legendar*, a aba *Ajustar legendas*.
- **Sistema**: Instalação (uma só, sem abas).
- Ao voltar para uma área, abre a última aba que você usou nela. Ctrl+1… trocam de página direto.

**Como juntar uma habilidade nova:** (1) crie a página em `app/janela.py` e coloque o nome em `PAGINAS` (na ordem das páginas); (2) acrescente uma linha `(nome, ícone, índice)` em `AREAS`, dentro da área/grupo certo, ou crie uma área nova. A barra lateral só ganha item quando nasce uma área nova; o resto vira aba.

## Caixas de confirmação

Todas seguem o mesmo padrão: **Cancelar à esquerda, confirmar à direita** (Cancelar | Excluir). Esc ou fechar a caixa = Cancelar. Nas ações perigosas o Enter aciona Cancelar.

## Páginas

1. **Link → Legenda**: cola o link, escolhe legendar / transcrever / dublar; baixa e processa na mesma pasta.
2. **Baixar**: só baixa (MP4, MKV, MP3, M4A, OPUS; qualidade melhor/1080/720/480).
3. **Legendar arquivo**: vídeo ou áudio que você já tem (arraste para a janela).
4. **Instalação**: o que falta, tamanhos, instalar.
5. **Copiar e mover** (Fluxo): escolhe pasta/arquivos (ou arrasta para a janela) e a pasta de destino; confere cada arquivo copiado por hash; no *mover* o original só sai depois de conferido. Se o nome já existe, pergunta: substituir, manter ambos, pular ou cancelar.
6. **Excluir** (Fluxo): primeiro **analisa** (só lê) e mostra quantos itens e quanto espaço; o botão vermelho só habilita depois da análise e a caixa de confirmação vem com **Cancelar** marcado. Recusa pastas de sistema conhecidas (raiz do disco, pasta pessoal, Windows, Program Files…). **Exclusão é definitiva: não vai para a Lixeira.**
7. **Duplicadas**: escolhe a pasta e procura arquivos repetidos de **qualquer tipo**, de dois jeitos juntos no mesmo grupo: **cópia exata** (mesmo conteúdo, SHA-256, certeza total) e **nome parecido** (palpite: ignora acento, maiúscula, número de faixa na frente como `1.` ou `26_`, `(1)`, `- Cópia`; ex.: `1.OH GRANDE AMOR.mp3`, `OH GRANDE AMOR.mp3`, `26_OH_GRANDE_AMOR.mp3`). Só considera a mesma extensão. A caixa "Também achar nomes parecidos" desliga o palpite. Cada arquivo mostra *idêntico ao ★* ou *DIFERENTE do ★*. O ★ é a sugestão de manter (nome limpo e mais antigo). *Marcar todos, exceto o ★* marca **só as cópias exatas**; os de conteúdo diferente você marca à mão. Escolha **quarentena** (recomendado: move para `_quarentena_duplicadas\<data_hora>\` na pasta, com `manifesto_quarentena.csv` dizendo de onde cada um saiu) ou **excluir** (definitivo, confirmação vem em Cancelar). Se algum marcado tiver conteúdo diferente do que fica, a confirmação avisa. Proteções: recusa se todos de um grupo estiverem marcados; confere de novo tamanho, data e hash antes de mexer; ignora `.git`, `node_modules`, `.venv` e links; hardlinks contam como um só. Arquivos vazios só entram por nome parecido.
8. **Renomear em lote**: escolhe arquivos (ou uma pasta; só os arquivos dela). **Procurar** + **Trocar por**: com Procurar preenchido, só esse trecho do nome muda (`teste` → `muito`); com Procurar vazio, *Trocar por* vira o nome inteiro (`Viagem {n}` dá Viagem 1, Viagem 2…). Em *Trocar por*, `{n}` é o número (com *Número inicial* e *Dígitos*) e `{nome}` é o nome atual. Também: letras (minúsculas, MAIÚSCULAS, Cada Palavra) e extensão minúscula. A tabela mostra a prévia de tudo; problemas ficam em vermelho (nome proibido no Windows, reservado, repetido, já existe) e **nada é renomeado enquanto houver problema**. Renomeia em duas fases, então trocar nomes entre arquivos funciona, e se algo falhar no meio o que já mudou volta. **Desfazer o último** vale até fechar o programa.
9. **Texto**: contagem ao vivo (palavras, caracteres, linhas); **remover linhas repetidas** (fica a primeira); **trocar em lote** (`antigo => novo`, uma por linha, em ordem); abrir e salvar `.txt` (abre UTF-8 ou Windows antigo; salva em UTF-8; limite de 20 MB); **Desfazer** volta um passo.

10. **Ajustar legendas** (.srt/.vtt): atrasar/adiantar (segundos, negativo adianta), converter SRT↔VTT, juntar (uma depois da outra, com pausa opcional) e dividir em duas no segundo escolhido. O original nunca muda: sai `nome.ajustado.srt`, `.convertido`, `.juntado`, `.parte1/.parte2`. Lê UTF-8 e Windows antigo; grava UTF-8.
11. **Backup incremental**: pasta A (original) → pasta B (cópia). *Ver o que será copiado* só analisa; *Fazer backup* pede confirmação. Copia só o novo e o alterado (A mais nova que B ou tamanho diferente). **Nunca apaga nada em B**; a versão antiga de um arquivo alterado vai para `B/_versoes_antigas/<data>/`. Cada arquivo vai para um temporário e só então ganha o nome final. Aceita B dentro de A (não copia a si mesmo); recusa A dentro de B.
12. **Comparar pastas**: só em A, só em B, mesmo caminho com conteúdo diferente (byte a byte, ou só tamanho/data se desmarcar). Só lê.
13. **Espaço em disco**: tamanho total, cada subpasta (clique na seta para abrir subpasta de subpasta; *Abrir mais um nível*) e os 30 maiores arquivos. Para liberar espaço: selecione pastas/arquivos (Ctrl/Shift para vários) e **Excluir selecionados…** (a pasta medida em si nunca entra; é a mesma exclusão da tela Excluir: definitiva, recusa pastas do sistema, pede confirmação e mede de novo no fim). Medir só lê; é a soma dos arquivos, não o "tamanho em disco" do Explorer.
14. **Extrair áudio** (MP3, M4A, WAV, OPUS), **Comprimir** (leve/médio/forte, MP4 H.264), **Cortar trecho** (prévia do vídeo com faixa de dois puxadores: arraste ou digite; *Início aqui*/*Fim aqui* usam a posição do vídeo; manter só o trecho, ou remover o trecho e juntar o resto; corte exato no quadro. Se o seu sistema não tocar o vídeo, a faixa e os campos continuam funcionando) **Juntar vídeos** (lista ordenável; resolução e FPS do primeiro, com barras pretas). Usam o núcleo do projeto lumi_video (`habilidades/midia/lumi_core.py`, sem o editor de timeline). Recodificam, então demoram; o original nunca é tocado e nada é sobrescrito (sai `nome.comprimido.mp4`, `nome.trecho.mp4`, `nome.juntado.mp4`...). Precisam do FFmpeg (o mesmo do legendador).
15. **Marcadores no Renomear em lote** (botões na própria tela, com exemplos): `{n}` número, `{nome}` nome atual, `{data}` (AAAA-MM-DD) e `{hora}` (HH-MM-SS) da modificação, `{ano}` `{mes}` `{dia}`, `{foto}` (data em que a foto foi tirada, lida do EXIF de JPEG; sem EXIF usa a data de modificação). Marcador errado (ex.: `{dta}`) aparece como erro na prévia e nada é renomeado.
16. **Início** (primeira área da barra lateral): lista onde fica cada ferramenta (área → grupo → aba) com uma linha do que faz; clicar no nome abre a ferramenta.
17. **Dividir e juntar** (Arquivos → Organizar), para qualquer arquivo. *Dividir*: escolha o arquivo e o tamanho de cada parte (número + KB/MB/GB; 1 KB = 1024 bytes) e a tela mostra quantas partes vão sair. As partes ficam numa pasta ao lado (`nome (dividido)`) como `nome.parte001.ext` (a extensão original é mantida, útil para sites que só aceitam .zip/.pdf…), mais `nome.ext.sha256.txt` com o SHA-256 do original. O app relê as partes e confere o SHA-256 antes de dizer que acabou; cancelar ou falhar apaga as partes dessa execução. Partes antigas do mesmo arquivo na pasta são substituídas. *Juntar*: escolha **qualquer** parte; as outras são achadas na mesma pasta. Avisa quais faltam (ex.: faltam 2), confere o SHA-256 (se o `.sha256.txt` estiver junto; se não bater, nada é salvo) e testa o ZIP. Nunca sobrescreve: se já existe, sai como `nome (juntado).ext`. Limite de 10 000 partes. Também funciona sem o app: junte as partes, em ordem, com `copy /b` no Windows ou `cat` no Linux.
19. **Organizar pasta** (Arquivos → Arrumar): arruma os arquivos *soltos* de uma pasta (ex.: Downloads) em subpastas por tipo (Vídeos, Imagens, Áudio, Documentos, Compactados, Programas, Legendas, Outros), por mês (AAAA-MM) ou os dois. Há prévia antes de mover; subpastas, downloads em andamento (.crdownload, .part…), ocultos e desktop.ini ficam; nome repetido vira “nome (2).ext”; recusa a raiz do disco e pastas do Windows.
20. **Histórico e desfazer** (Arquivos → Arrumar): guarda as últimas 50 operações de Renomear em lote e Organizar pasta (continua depois de fechar o programa). *Desfazer* devolve cada arquivo ao lugar; se algum sumiu ou o lugar antigo foi ocupado, pula e avisa (nada é sobrescrito) e o resto fica para tentar de novo.
21. **Gravar a legenda no vídeo** (Vídeo → Ajustar legendas, modo novo): escolha o vídeo e um .srt/.vtt (por exemplo, o que você ajustou) e sai `nome (legendado).mp4` ao lado, sem sobrescrever. Recodifica o vídeo (demora); Cancelar mata o FFmpeg.
22. **Limpar vazios** (Arquivos → Arrumar): acha pastas vazias (incluindo as que só têm outras pastas vazias), arquivos de 0 bytes e atalhos quebrados (links simbólicos e .lnk de destino local que não existe mais; atalhos de rede ou da loja nunca entram). Ignora `.git`, `node_modules`, `.venv`, nomes que começam com ponto e `__init__.py`/`py.typed`. A busca só lê; tudo vem desmarcado; ao apagar, cada item é conferido de novo (pasta só some se ainda estiver vazia). **Não vai para a Lixeira e não tem desfazer.** A pasta escolhida nunca é apagada. Fotos idênticas: use *Duplicadas* (compara o conteúdo, de qualquer tipo).
23. **Sincronizar legenda com o vídeo** (Vídeo → Ajustar legendas, modo novo): escolha o vídeo e a legenda fora de hora; o [ffsubsync](https://github.com/smacke/ffsubsync) (MIT) ouve a fala do vídeo e acerta o tempo sozinho. Sai `nome.sincronizado.srt` ao lado, sem sobrescrever. *Erro máximo* = o quanto a legenda pode estar errada (o app limita a 1/3 da duração do vídeo: em vídeo curto, limite alto dá resultado falso). A opção de corrigir a velocidade serve para legenda feita para outro FPS. Precisa do pacote `ffsubsync` (o instalar.bat já instala). Para legenda de vídeo sem fala clara (música, ruído) o resultado pode ser ruim: confira.
24. **Texto → Áudio** (Texto → aba Texto → Áudio): a voz lê o texto (colado ou de um .txt) e salva MP3, M4A, WAV ou OPUS como `fala`, sem sobrescrever. Motores: Edge (online), Piper e Kokoro (locais; na 1ª vez baixam a voz e o programa pede confirmação). Texto longo é cortado em frases e o ffmpeg junta os pedaços.
25. **Ouvir** (Texto → Áudio): toca o texto na hora, sem salvar arquivo. Ao escolher Edge, aparece o aviso de que o texto sai do computador.
26. **Caçar segredos** (Dev → Segurança): procura chaves, tokens, .env e senhas no código; valores sempre mascarados; avisa se o arquivo sensível está versionado ou fora do `.gitignore`. Só lê.
27. **Painel Git** (Dev → Projetos): lista repositórios de uma pasta com o que está sem commit, sem enviar e sem remoto. Só lê; não usa a rede.
28. **Lixo de projetos** (Dev → Projetos): acha só `node_modules`, ambientes Python (venv), `__pycache__` e pastas de cache e manda para a Lixeira (`send2trash`). Filtro opcional de “projeto parado há N dias” (padrão: não importa).
29. **Buscar nos arquivos** (Arquivos → Buscar): índice local SQLite FTS5 (PDF, Word, Excel, PowerPoint, EPUB, texto, código); sem acento e sem diferença de maiúscula. O índice guarda o texto dos arquivos em `busca.db` na pasta de dados; “Esquecer índice” apaga.
30. **Ditado** (Texto → Ditado): grava do microfone (F9) e transcreve com o Whisper local já instalado; copia para a área de transferência. Funciona só com a janela em foco.
31. **Audiolivro** (Texto → Audiolivro): EPUB/PDF/DOCX/TXT/MD viram um áudio por capítulo; retoma de onde parou. PDF: usa o OpenDataLoader se houver Java 11+ e `opendataloader-pdf`; senão PyMuPDF.
32. **Resumo com IA** (Texto → Resumo com IA): resume com o Ollama no próprio PC (só `127.0.0.1`). Precisa instalar o Ollama e um modelo (`ollama pull qwen2.5:3b`).
33. **Censurar print** (Dev → Segurança): abra ou cole (Ctrl+V) um print e arraste o mouse sobre senhas, chaves, e-mails ou nomes. Três modos: tarja preta (a única 100% irreversível), pixelar forte e borrar forte. Clique numa área para selecioná-la: arraste para mover, puxe os quadradinhos para mudar o tamanho, setas ajustam 1 px (Shift = 10), Delete apaga; a lista de modos muda o modo dela. Shift+arrastar cria área nova por cima de outra. Ctrl+Z desfaz tudo isso. Salva um PNG novo ao lado do original (`nome_censurado.png`, nunca sobrescreve), sem metadados, ou copia para a área de transferência. O original não é alterado. Não detecta dados sozinho: você marca à mão.
34. **Melhorias das ferramentas de Dev e Busca**: *Caçar segredos* ganhou “Olhar também o histórico do Git” (acha chave/.env apagados mas ainda nos commits antigos) e “Ignorar este” (guarda só um hash, nunca o segredo; “Esquecer ignorados” desfaz). *Painel Git* tem a caixa “Buscar atualizações” (git fetch). *Censurar print* tem zoom (Ctrl+roda ou botões), arrastar a imagem com o botão direito e aceita soltar o arquivo na página. *Buscar* mostra a página do PDF onde achou (o índice antigo é refeito sozinho). *Instalação* mostra o que falta para as ferramentas opcionais (Ollama, Git, Java, microfone). Soltar uma pasta na página também funciona em Caçar segredos, Painel Git, Lixo de projetos e Buscar.
**Lote e “apagar o vídeo sem legenda”** (Vídeo → Baixar, Link → Legenda e Legendar arquivo):
- *Baixar* e *Link → Legenda* aceitam **vários links, um por linha** (Enter inicia, Shift+Enter cria outra linha; linhas em branco e links repetidos são ignorados; erro mostra o número da linha). *Legendar arquivo* aceita **vários arquivos** (Escolher… com várias seleções, arrastar vários) ou uma **pasta** (pega os vídeos/áudios dentro dela, até 500). Em lote, um item que falha não para os outros: no fim a mensagem diz “N de M” e quais falharam; cancelar para no item atual.
- *Apagar o vídeo original (sem legenda) depois de legendar* (só no modo Legendar): em **Link → Legenda** vem **ligado** (o vídeo baixado é só matéria-prima); em **Legendar arquivo** vem **desligado** e, se ligar, pede confirmação (o original é seu). Só apaga se existir OUTRO vídeo novo, com tamanho > 0 e a mesma duração (±2 s, lida pelo ffprobe). Qualquer dúvida (não achou o legendado, não leu a duração, deu erro ao apagar) mantém o original e avisa em “Detalhes”. Apaga de vez, não vai para a Lixeira.

18. **Manutenção** (área própria na barra lateral; **só faz algo no Windows**, no resto avisa). O que não precisa de administrador roda normal; o que precisa abre a janela de permissão do Windows (UAC) **só para aquela ação**, e o resto do app continua sem privilégio. Se você já abriu o app como administrador, não pergunta nada. Se negar a permissão, nada é alterado.
    - **Inicialização**: lista o que abre com o Windows (chaves Run do usuário e de todos, e as pastas Inicializar), ativo ou desativado. *Ligar/desligar o selecionado* usa o mesmo mecanismo do Gerenciador de Tarefas (StartupApproved): não apaga nada, dá para voltar. Itens de **Todos** pedem administrador; os do seu usuário, não. Tarefas agendadas de inicialização não aparecem.
    - **Apps desatualizados**: usa o `winget` (vem com Windows 10/11). Procura, mostra a tabela com versão atual e nova, atualiza os marcados ou todos. Se um programa precisar de administrador, o próprio winget pede.
    - **Relatório de saúde**: só lê. Grava `relatorio_saude_AAAAMMDD_HHMM.txt` em Documentos com sistema, memória, tempo ligado, espaço dos discos, saúde dos discos, Defender, últimas atualizações, reinício pendente, erros críticos recentes e maiores consumidores de memória. Seção que falhar aparece como “não deu para ler” e o resto sai.
    - **Teste de memória** (administrador): agenda o diagnóstico de memória do Windows para o próximo reinício (`bcdedit /bootsequence {memdiag}`); não reinicia agora. Há opção de cancelar o agendamento.
    - **Reparar Windows Update** (administrador): para os serviços (wuauserv, cryptSvc, bits, msiserver), **renomeia** SoftwareDistribution e catroot2 para `.bak_data` (não apaga) e religa. Reinicie depois.
    - **Limpeza**: temporários do usuário, miniaturas do Explorer, Lixeira, cache DNS (sem admin) e Temp do Windows e downloads do Windows Update (admin). *Calcular tamanhos* mostra quanto cada um ocupa. Só apaga arquivos dentro dessas pastas; arquivo em uso é pulado; nunca toca em Documentos/Downloads. Esvaziar a Lixeira não tem volta.
    - **Verificar o Windows** (admin): SFC `/scannow`, DISM CheckHealth / ScanHealth / RestoreHealth, com porcentagem ao vivo.
    - **Verificar disco** (admin): CHKDSK só leitura, ou agendar o reparo para o próximo reinício.
    - **Rede e SSD** (admin): reinicia Winsock, TCP/IP e DNS; ou TRIM no SSD.
    - **Restauração e drivers** (admin): cria ponto de restauração (o Windows deixa 1 a cada 24 h) ou salva os drivers em Documentos\\drivers_AAAAMMDD.
    **Janela de console de verdade**: SFC, DISM, CHKDSK, reset de rede, agendamentos (bcdedit/fsutil), reparo do Windows Update, TRIM, ponto de restauração, backup de drivers e a atualização do winget abrem uma janela de console real, mostrando o progresso do próprio programa (a % do SFC, a barra do winget…). O app só lê o código de saída; a janela fecha sozinha 10 s depois de terminar. Fechar a janela à mão cancela a operação. Relatório, listar atualizações e calcular tamanhos continuam em segundo plano (são leituras rápidas).
    **Cancelar** funciona em tudo: para o programa (winget, SFC, DISM…) e todos os filhos dele em até ~0,2 s. Nas ações de administrador, o Cancelar avisa o processo elevado por arquivo; se ele não responder em 25 s (ex.: a janela de permissão ainda aberta), o app desiste de esperar e ele pode terminar sozinho. Cancelar o reparo do Windows Update religa os serviços antes de sair.
    - **Bateria**: `powercfg /batteryreport`, salva o HTML em Documentos e mostra a saúde (capacidade atual ÷ de fábrica). PC sem bateria: avisa.
    - **Limpeza de navegadores**: cache do Chrome, Edge e Brave (só `Cache`, `Code Cache`, `GPUCache` de cada perfil; senhas, cookies e histórico ficam). Feche o navegador antes: arquivo em uso é pulado.
    - **Inicialização → tarefas agendadas**: tarefas do Agendador que rodam ao ligar/entrar (as da Microsoft não aparecem); ligar/desligar sem apagar (admin).
    O “maiores programas instalados” não foi feito: *Espaço em disco* (Arquivos → Organizar) já cobre o espaço e o Windows já tem Aplicativos instalados.
17. **Legendar arquivo com áudio**: já aceitava MP3, WAV, M4A, FLAC, OGG, AAC. Agora, ao escolher um áudio com o modo *Legendar* (que precisa de imagem), o modo troca sozinho para *Transcrever*; *Dublar* funciona com áudio.
18. **Fila de mídia**: vários vídeos, uma operação (comprimir leve/médio/forte ou extrair áudio), um de cada vez; se um falhar os outros seguem; cancelar para na hora.

## É privado?

- **Quanto à internet, por ferramenta:** *Baixar* sempre usa a internet (é o que ela faz). *Legendar/transcrever/dublar* funciona **sem internet** depois de instalar os modelos (modo privado + *Bloquear a internet*). *Link → Legenda* usa a internet só na etapa de baixar. *Copiar e mover, Excluir, Duplicadas, Renomear em lote, Texto, Ajustar legendas, Backup, Comparar pastas, Espaço em disco e as ferramentas de mídia* nunca abrem conexão.
- **Modo privado (padrão):** transcrição, tradução e voz rodam neste computador. O programa não tem telemetria própria e não envia o seu vídeo, o áudio nem o texto a ninguém.
- **Sai da máquina mesmo assim:** (1) baixar um link contacta o site do vídeo (o endereço vai para ele); (2) instalar o baixador e os modelos contacta nodejs.org, GitHub e Hugging Face (nenhum dado seu vai junto); (3) com o modo privado **desligado**, o texto vai ao Google/Microsoft e, com Groq, o áudio vai ao Groq; o programa lista isso e pede confirmação antes.
- **Garantia forte:** marque **Bloquear a internet** (modo privado + modelos já instalados). Aí qualquer tentativa de conexão do programa falha. Isso não cobre o FFmpeg (programa externo, só lê arquivos locais) nem a página Baixar, que por natureza usa a internet.
- Chave Groq: só pela variável de ambiente `GROQ_API_KEY`; nunca é pedida, mostrada nem salva.

## Opções do legendador (painel das páginas 1 e 3)

- **Ação:** legendar (grava a legenda no vídeo), transcrever (`.txt`), dublar. O campo "Legenda"/"Texto" escolhe original, traduzida ou as duas juntas.
- **Legenda:** gravada na imagem (MP4, lento) ou faixa ligável (MKV, rápido); botão **Estilo da legenda…** (fonte, cores, fundo, posição, com prévia).
- **Dublagem:** voz Piper (local), Kokoro (local, mais natural) ou Edge (online); gênero, nome da voz, velocidade máxima, volume do original ao fundo, legenda junto, botão **Testar voz…**.
- **Modo privado** (ligado por padrão): transcrição, tradução e voz rodam neste computador; **Bloquear a internet** corta de verdade qualquer conexão e consulta de DNS do programa (Python) durante o trabalho; só liberado depois de instalar os modelos. Desligando o modo privado, o programa lista o que sai do computador (texto para Google/Microsoft; áudio para o Groq) e pede confirmação.
- **Avançado:** transcrição na nuvem Groq (precisa da variável de ambiente `GROQ_API_KEY`; o programa **nunca pede nem guarda a chave**, só avisa se ela existe), tradutor, nomes próprios, modo rápido, separar falantes, refazer transcrição, o que fazer se o arquivo já existe, tamanho das partes de vídeo longo, cortar e perguntar parte por parte, juntar sem perguntar.
- **Vídeo longo:** as perguntas (processar a parte, juntar, apagar partes usadas) aparecem em caixas na janela.

Comportamento geral:
- O botão principal fica sempre visível no rodapé da página; o conteúdo rola se a janela for baixa.
- Enter no campo de link inicia. **Cancelar** para o trabalho (o legendador confere o cancelamento entre as etapas, então pode levar alguns segundos).
- Erro de preenchimento: borda vermelha no campo + mensagem no painel da barra lateral, sem janela de aviso.
- O link nunca aparece no log (vira `<link>`). Nada é sobrescrito por padrão (vira `nome (2)`).
- O painel de atividade fica embaixo da barra lateral: estado (ponto colorido), progresso, Cancelar e Abrir pasta. Aparece quando há algo a mostrar e **some sozinho** (12 s depois de terminar, 25 s se falhou; nunca durante um trabalho ou com Detalhes aberto). O log fica em **Detalhes ▸** (janela solta) e abre sozinho quando um trabalho falha.
- A roda do mouse sobre listas e caixas numéricas não muda o valor: ela rola a página.
- Fechar com trabalho rodando pergunta antes; se o legendador não parar em 10 s, o programa encerra à força.
- Modelo padrão `small` (notebook sem placa de vídeo); `turbo` é melhor e bem mais lento.

## Como testar (passo a passo)

**O que verifica:** os testes automáticos, sem internet e sem baixar modelos, sem abrir janela na tela. Eles clicam, digitam e apertam Enter na interface de verdade e conferem: campos por ação; modo privado travando o que usa internet; aviso da chave Groq (sem mostrar a chave); conversão de todas as opções para os argumentos do motor; confirmação do que sai do computador e do que será baixado; erros no campo certo; progresso, falha e cancelamento; fechar rodando; as três perguntas de vídeo longo (clicando nos botões e conferindo a resposta que chega ao motor); instalar modelos; arrastar arquivo; **nada espremido em 800x560, 900x640, 1365x720 e 1920x1080**; o `main.py` abrindo e fechando com código 0. Um teste roda o **motor real do legendador** (FFmpeg de verdade, áudio gerado na hora) com uma transcrição *de mentira* no lugar do Whisper, e confere que o `.txt` sai e que o cancelamento para sem erro.

**Ferramentas:** só o que o `instalar.bat` instalou (+ `pytest`, que o `testar.bat` instala).

**Onde abrir o terminal:** na pasta do projeto (no Explorador, clique na barra de endereço, digite `cmd`, Enter).

**Comando:** `testar.bat` (ou `.venv\Scripts\python -m pytest tests -v`).

**Esperado:** no fim `243 passed`.

| Erro comum | Causa | Solução |
|---|---|---|
| `Faltam pacotes do Python (PySide6)` | falta instalar | `instalar.bat` |
| `'py' não é reconhecido` | Python fora do PATH | reinstale marcando "Add to PATH" |
| `A instalação falhou` | rede/antivírus/disco cheio | tente de novo; leia a linha acima da mensagem |
| `Rode o instalar.bat primeiro` | sem `.venv` | `instalar.bat` |
| Janela abre e fecha | erro no início | rode `python main.py` no terminal e leia a mensagem |
| "A variável GROQ_API_KEY não está definida" | transcrição na nuvem sem chave | use "Local", ou defina a variável no Windows e reabra o programa |

## O que NÃO foi testado (honesto)

Verificado no Linux: janela, as telas novas (legendas, backup, comparar, espaço, mídia com vídeos de teste gerados na hora), os os testes, instalação limpa com `main.py --instalar`, o motor do legendador rodando de ponta a ponta com transcrição falsa, as caixas de vídeo longo. **Não testado:** edição de metadados em arquivos reais (Word/PDF/MP3 de verdade; a edição foi testada com arquivos montados por mim, e o Word costuma ser exigente com o XML); metadados com arquivos reais (fotos de câmera/celular, documentos do Word de verdade, TIFF/HEIC/WebP não são lidos; os testes usam arquivos montados à mão); a transcrição de áudio de verdade (precisa do modelo Whisper, que não baixa aqui; só testei a troca de modo e a validação); a leitura de data de foto foi testada com um JPEG montado à mão, não com fotos de câmeras reais; a prévia/reprodução do vídeo na aba Cortar (o ambiente de teste não tem tela real; os testes cobrem faixa e campos, não o player); backup/comparar/espaço no Windows ou em disco externo/rede; mídia com vídeos reais grandes, no Windows e com o FFmpeg do seu computador (encoders libx264/aac/libmp3lame/libopus); Duplicadas, Renomear e Texto no Windows (testados no Linux; Windows tem regras próprias de nome e arquivo em uso); Duplicadas em pasta com centenas de milhares de arquivos ou em disco de rede (pode ser lento; o botão Cancelar funciona); Fluxo no Windows (caminhos longos, arquivo em uso, junções, disco cheio — só testado no Linux); a proteção cobre só as pastas conhecidas, não impede apagar uma pasta sua importante; download real de modelos (Hugging Face e GitHub ficam bloqueados no ambiente de teste), transcrição, tradução e dublagem de verdade, Groq, Edge, Kokoro, separação de falantes, vídeo longo real, a janela de estilo com vídeo real, a janela de teste de voz tocando som, download de vídeo de um site, Windows. Teste nesta ordem:

1. Instalação → instalar baixador e modelos (small, pt-BR).
2. **Baixar** com link curto: arquivo na pasta e `Pronto`.
3. **Legendar arquivo** com esse vídeo, "Transcrever": `.txt`. Depois "Legendar" em faixa (MKV).
4. **Dublar** um vídeo de 1 min com Piper; depois **Testar voz…**.
5. **Link → Legenda** com vídeo curto; **Cancelar** no meio e veja no Gerenciador de Tarefas que `node`, `yt-dlp` e `ffmpeg` sumiram.

Se falhar, copie a linha de erro do painel lateral e o log.

## Limites

- **Duplicadas**: cópia exata só acha conteúdo idêntico byte a byte. A mesma música em MP3 e FLAC, ou a mesma foto em tamanhos diferentes, só aparece se o NOME for parecido (e aí o conteúdo é marcado como DIFERENTE). O fingerprint de áudio do localizador antigo não foi trazido. O palpite por nome pode juntar coisas sem relação (ex.: `README.md` em várias pastas, `21 Guns` e `Guns`): por isso nada vem marcado sozinho para o que é só nome parecido. Mostra no máximo os 1000 grupos que mais repetem espaço.

- Um trabalho e um arquivo por vez (sem lote nem busca de vídeos no computador, que a janela antiga do legendador tinha).
- O cancelamento do legendador vale entre as etapas: dentro de uma transcrição longa pode demorar.
- Link → Legenda só aceita MP4/MKV.
- A lista "o que será baixado" cobre Whisper, NLLB, Piper, Kokoro e falantes; no modo Automático, o Piper usado como reserva da voz Edge baixa sem aviso prévio.
- yt-dlp é fixo: quando um site mudar, pode quebrar até atualizar (`habilidades/baixar_videos/LEIA-ME.md`).
- Respeite os termos de uso dos sites e os direitos autorais.

## Desinstalar

Feche e apague a pasta. A única coisa fora dela é a última pasta escolhida (configuração do usuário no Windows, guardada pelo Qt).
