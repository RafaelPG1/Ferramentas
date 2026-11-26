# Segurança e privacidade do Legendador

Auditoria feita em 2026-10-31 sobre o código desta pasta e sobre as dependências instaladas num ambiente limpo
(Linux, Python 3.12). **O que roda no seu Windows não foi auditado** (veja "Riscos restantes").

## 1. Dependências (`pip-audit`)

Resultado final, ambiente instalado exatamente por `pip install -r requirements.txt -c constraints.txt`:

| Ambiente | Resultado |
|---|---|
| Motor local (o que a Lumi usa) | **No known vulnerabilities found** |
| Completo (motor + modo online + interface) | 1 aviso: `deep-translator` 1.11.4, PYSEC-2022-252 (item abaixo) |

Achados e o que foi feito:

| Achado | Decisão |
|---|---|
| `pip 24.0` embutido em todo venv novo: 13 vulnerabilidades (corrigidas no pip 26.x) | O instalador atualiza o pip **dentro do .venv** antes de instalar. Reauditado depois: some. |
| `filelock 4.2.0`: 17 vulnerabilidades (corrigidas na 4.2.1) | Fixado em 4.2.1. |
| `certifi` anterior a 2026.10.18 confia em raízes emSign cujos intermediários tiveram a chave comprometida (PYSEC-2026-4320): quem estiver no caminho poderia interceptar HTTPS (`requests`, `httpx`, `pip`) | Fixado em 2026.10.19. **Exceção à regra de 14 dias** (tem 11): o aviso pesa mais que a idade. |
| `deep-translator` 1.11.4, PYSEC-2022-252: sequestro da conta do projeto no PyPI em 2022 (versão maliciosa). O aviso **não traz faixa de versões nem versão corrigida**; o PyPI o associa a todas | Não dá para afirmar que a 1.11.4 está contaminada nem que está limpa. Inspecionei o conteúdo instalado: 29 arquivos, todos com o hash do `RECORD` correto; sem `.pth`, sem `exec`/`eval`/`subprocess`/`pickle`/`ctypes`/`socket`; só hosts de serviços de tradução; as leituras de variável de ambiente são chaves de API de outros serviços. Nada suspeito, **mas não é garantia**. Por isso o pacote é **opcional** (só modo online, `requirements-online.txt`) e o padrão da Lumi não o instala. Última versão publicada há ≈ 3 anos (sem manutenção recente). |

**Idade das versões.** Versão recém-publicada teve pouco escrutínio. Todas as 47 dependências foram resolvidas com
`pip install --uploaded-prior-to 2026-10-18` (nenhuma com menos de 14 dias), exceto o `certifi` acima. Três dependências
diretas tiveram a versão mais nova (publicadas há 2 a 5 dias) trocada pela anterior: imageio-ffmpeg 0.6.0, sherpa-onnx
1.13.8, huggingface-hub 2.2.0. Tudo foi retestado (suíte completa e separação de falantes real).

Sem typosquatting: os nomes são os dos projetos oficiais. Todas as diretas têm versão nova publicada nos últimos
meses, exceto `deep-translator` e, em menor grau, `faster-whisper` (≈ 1 ano, estável).

## 2. Segredos e dados sensíveis

Varredura de padrões de chave/token/senha em todo o projeto (fora dos testes): **nada encontrado**. Não há `.env`,
`api_keys.json`, `.pem` nem `.key`. O `.gitignore` exclui `.venv`, `models`, `bin`, `trabalho`, `saida`, `logs`,
`estilo_legenda.json` e `.env`. A ponte não grava caminhos ou textos do vídeo em arquivo de log; o histórico da Lumi
recebe só o nome dos arquivos e a pasta.

## 3. Telemetria

| Fonte | Situação |
|---|---|
| huggingface_hub | `HF_HUB_DISABLE_TELEMETRY=1` (definido pelo motor antes de importar) |
| onnxruntime (Windows envia eventos por padrão) | `onnxruntime.disable_telemetry_events()` antes de usar o Piper |
| Geral | `DO_NOT_TRACK=1` |
| faster-whisper, ctranslate2, sentencepiece, sherpa-onnx, piper-tts, numpy | sem telemetria conhecida |
| imageio-ffmpeg | traz o binário dentro do pacote; não baixa nada ao executar |

Não tenho como provar ausência de telemetria nas bibliotecas; só afirmo o que li e o que está desligado.

## 4. O que sai do computador

| Modo | O que é enviado | Para onde | Necessário? |
|---|---|---|---|
| Local (padrão) | **nada** durante o trabalho | — | — |
| Baixar modelos (autorizado na tela) | só o pedido do arquivo (sem dado seu) | huggingface.co, github.com | uma vez |
| Consulta de tamanho antes de autorizar | nome do repositório do modelo | huggingface.co | não; sem internet usa a estimativa |
| Online (autorizado na tela) | **texto** falado no vídeo (nunca vídeo nem áudio) | Google Tradutor; o texto traduzido vai ao serviço de voz da Microsoft (dublagem) | não: o modo local faz o mesmo |

O motor roda com downloads **bloqueados** (`HF_HUB_OFFLINE=1`, `LEGENDADOR_OFFLINE=1`); só o comando `instalar` os libera.

## 5. Execução de comandos e permissões

- Nenhum `shell=True`, `os.system`, `os.popen`, `eval`, `pickle`, `marshal` no código do projeto (o `exec()` que aparece
  três vezes na interface é o do Qt). A ponte chama o motor com lista de argumentos e `CREATE_NO_WINDOW`.
- Não existe entrada do usuário interpretada como comando. O vídeo e a pasta passam pela validação da Lumi
  (`_resolve_path` / `_is_safe_path`) e são recusados fora das pastas permitidas; a ponte não cria pastas.
- O motor nunca apaga arquivos do usuário: só o próprio cache em `trabalho/` (`limpar_parciais` recusa qualquer outra pasta).
- Nomes repetidos nunca sobrescrevem (`nome (2)`); `substituir` só vale se o usuário pedir.
- Cancelar encerra o motor e o `ffmpeg` filho (e, no último caso, a árvore de processos) e limpa o que ficou pela metade.
- Não há Node, Electron, `nodeIntegration`, `contextIsolation`, `webSecurity` nem yt-dlp neste projeto.

## 6. Downloads executados

| Download | Verificação |
|---|---|
| Modelos de falantes (GitHub) | **SHA-256 fixado**; se não bater, o arquivo é descartado |
| Voz Kokoro (GitHub, 2 arquivos, 120,6 MB) | **tamanho e SHA-256 fixados** (medidos em 2026-11-08 com **um** download de cada, não dois independentes; o autor não publica assinatura); se não bater, descartado |
| Whisper, NLLB (Hugging Face) | o `huggingface_hub` confere o arquivo recebido, mas **não há assinatura** |
| Voz Piper | baixada pelo `piper-tts`, **sem verificação de hash** |
| Pacotes Python | versões fixadas, sem `--require-hashes` (não implementado) |
| FFmpeg | vem dentro da roda do `imageio-ffmpeg`; mesmo ponto acima |

## 7. Corrigido durante a preparação

- Cancelar durante a gravação da legenda não matava o `ffmpeg` (esperava terminar): corrigido e testado.
- O motor engolia o cancelamento durante a transcrição (um `except Exception` o tratava como falha de modelo): o
  cancelamento agora é uma `BaseException`; coberto por teste contra a função real.
- O Piper baixava vozes ignorando o modo offline: agora respeita o bloqueio.
- A ordem de busca do FFmpeg preferia o do sistema: agora o do pacote isolado vem primeiro.
- O `piper-tts` grava a voz direto no arquivo final: um download interrompido deixava um `.onnx` truncado que a checagem
  de "instalado" (tamanho > 0) aceitava. Agora a voz só conta se os dois arquivos existem, o `.onnx` passa do tamanho
  mínimo e o `.json` é válido, e o download vai para uma pasta temporária e só é movido depois de conferido.
- O download dos modelos de falantes passou a ser verificado por SHA-256.

## 8. Riscos restantes

1. **Nada disto foi executado no seu Windows**: instalação, scripts `.ps1`, execução real de Whisper, NLLB e Piper
   (sem acesso à internet aos modelos neste ambiente) e antivírus. Os testes usam transcrição, tradução e voz simuladas.
2. Os downloads do Hugging Face e da voz Piper não têm assinatura/hash fixos; os pacotes Python não usam `--require-hashes`.
3. O audit das dependências foi feito em Linux; pacotes só do Windows não foram auditados.
4. `deep-translator` (opcional): aviso sem faixa de versões; conteúdo inspecionado, não garantido.
5. O modo online depende de endpoints não oficiais do Google Tradutor e do serviço de voz da Microsoft (podem mudar ou
   bloquear); envia o texto falado a terceiros quando autorizado.
6. A exceção do `certifi` (11 dias) e as versões novas no `constraints.txt` podem ser contestadas; a alternativa é
   subir a data de corte e aceitar o aviso de TLS.
7. Os termos "proibidos de marca" que a Lumi valida nos textos não foram informados; não conferi essa regra.

## 7. Atualização de 2026-11-08 (Kokoro, vídeos longos, trava de rede)

- Dependências novas e opcionais (`requirements-kokoro.txt`): kokoro-onnx 0.6.1 e indiretas, todas com mais de 14 dias;
  `pip-audit` sem vulnerabilidades conhecidas; resolução conferida contra `constraints.txt`. **Não testadas no Windows.**
- Trava de rede em Python no modo local (`motor/bloqueio_rede.py`): conexões externas e DNS externo falham e são
  registrados como `[BLOQUEADO]`. É uma camada extra; não cobre o FFmpeg.
- Vídeos longos: cortes e partes ficam em `trabalho/`; só os arquivos finais vão para a pasta do usuário. O pedido da
  Lumi não consegue ligar o "passo a passo" (que gravaria pastas na saída).
