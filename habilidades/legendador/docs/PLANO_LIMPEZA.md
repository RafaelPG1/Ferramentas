# Plano de limpeza (somente plano: nada foi apagado)

Eu **não vejo o seu computador**, então não medi o que o desenvolvimento deixou nele. O que está aqui é a lista do que
este projeto instala e onde, com o comando exato para medir e para remover cada item. Quem executa a limpeza é você.

## Passo 1: medir (somente leitura)

```powershell
cd C:\Projetos\Ferramentas_agente_ia\legendador   # ou onde estiver
powershell -ExecutionPolicy Bypass -File .\ferramentas\medir_instalacao.ps1 -Projeto "C:\Projetos\Ferramentas_agente_ia\legendador"
```

Ele lista tamanho real de cada pasta abaixo, os temporários e os pacotes Python **globais** ligados ao projeto. Não apaga
nada. Cole a saída aqui se quiser que eu feche a coluna "tamanho". (O script `.ps1` não foi executado por mim.)

## Passo 2: o que é cada coisa

Referência de tamanho (Linux, só para ter ordem de grandeza; o número real é o do seu PC):

| Item | Onde | Classe | Compartilhado? | Referência |
|---|---|---|---|---|
| `.venv` de desenvolvimento (com PySide6 completo e versões soltas) | `…\legendador\.venv` | **desnecessário** depois da reconstrução | não | ≈ 1,3 GB (motor 0,63 + PySide6 completo 0,67) |
| Modelos já baixados | `…\legendador\modelos\` (`whisper`, `nllb`, `piper`, `diarizacao`) | **necessário: reaproveite** | não | ≈ 2,3 GB para o conjunto típico |
| Cache de transcrição e parciais | `…\legendador\trabalho\` | desnecessário (regenera) | não | varia |
| Resultados antigos | `…\legendador\saida\` | **são seus arquivos**: decida você | não | varia |
| Pasta vazia do menu antigo | `…\legendador\entrada\` | desnecessário | não | 0 |
| Caches do Python | `__pycache__\`, `.pytest_cache\` | desnecessário (regenera) | não | pequeno |
| Temporários da interface | `%TEMP%\legendador_ui`, `legendador_previa_*`, `previa_legenda_*`, `camada_legenda_*` | desnecessário | não | pequeno |
| Cache do pip | `%LOCALAPPDATA%\pip\Cache` | opcional | **sim**, de todos os projetos Python | varia |
| Cache do Hugging Face | `%USERPROFILE%\.cache\huggingface` | opcional | **sim** | pode ser 0 |
| Pacotes Python **globais** (se algum dia rodou `pip install` sem venv) | `site-packages` do Python do sistema | desnecessário se for só deste projeto | **cuidado** | ver abaixo |
| Python do sistema, Git | — | **não remover** | sim | — |
| Node.js / npm / Electron | — | este projeto **não usa**; nada a remover por causa dele | — | — |
| FFmpeg instalado no sistema (winget/choco), se houver | — | não remover sem checar: outros programas podem usar; o motor agora prefere o do `.venv` | sim | — |

**Aponte também o que NÃO deve ser removido:** o Python do sistema, o Git, `numpy` e `huggingface-hub` globais (outros
projetos costumam usar), o pip, e qualquer FFmpeg/Node que você use fora daqui.

## Passo 3: preservar o que vale GBs

Os modelos têm a mesma estrutura na pasta nova. Antes de apagar qualquer coisa:

```powershell
# a pasta nova da habilidade é models\ (o nome antigo era modelos\)
Move-Item "C:\Projetos\Ferramentas_agente_ia\legendador\modelos" "<pasta da habilidade>\models"
```

Se quiser economizar disco, apague só os modelos Whisper que você não usa (cada tamanho fica numa pasta
`models--*--faster-whisper-*` dentro de `models\whisper`).

## Passo 4: comandos de remoção (execute só os que escolher)

```powershell
# 1) ambiente antigo (feche qualquer terminal com o venv ativo antes)
Remove-Item -Recurse -Force "C:\Projetos\Ferramentas_agente_ia\legendador\.venv"
# 2) caches regeneráveis do projeto
Remove-Item -Recurse -Force "C:\Projetos\Ferramentas_agente_ia\legendador\trabalho","C:\Projetos\Ferramentas_agente_ia\legendador\entrada","C:\Projetos\Ferramentas_agente_ia\legendador\.pytest_cache" -ErrorAction SilentlyContinue
Get-ChildItem "C:\Projetos\Ferramentas_agente_ia\legendador" -Recurse -Directory -Force -Filter "__pycache__" | Remove-Item -Recurse -Force
# 3) temporários da interface
Remove-Item -Recurse -Force "$env:TEMP\legendador_*","$env:TEMP\previa_legenda_*","$env:TEMP\camada_legenda_*" -ErrorAction SilentlyContinue
# 4) cache do pip (compartilhado; só reduz espaço, custa re-download depois)
python -m pip cache purge
# 5) pacotes globais ligados SÓ a este projeto (confira a lista do passo 1 antes!)
python -m pip uninstall -y faster-whisper ctranslate2 piper-tts sherpa-onnx sherpa-onnx-core PySide6 PySide6-Essentials PySide6-Addons shiboken6 deep-translator edge-tts sentencepiece imageio-ffmpeg
```

O comando 5 **não** remove `numpy`, `huggingface-hub`, `onnxruntime`, `av` nem `tokenizers` de propósito (compartilháveis).
O cache do Hugging Face (`%USERPROFILE%\.cache\huggingface`) só apague se você não usa Hugging Face em outro projeto.
`saida\` e `modelos\` ficam por sua conta (decisão acima).

## Espaço recuperado

Não calculável daqui. Ordem de grandeza (Linux) só da troca do venv: de ≈ 1,3 GB para ≈ 0,63 GB (motor) ou
≈ 0,9 GB (motor + interface com `PySide6-Essentials`). O real vem do Passo 1.

## Quando terminar

Me diga que a limpeza foi feita; só então a instalação isolada (`instalar.ps1`) deve ser rodada, aprovando cada
download. Eu não executo nenhum desses comandos.
