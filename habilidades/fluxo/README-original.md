> Esta é a habilidade **Fluxo** (copiar, mover e excluir com conferência). Aqui só o motor (`engine.py`) e a ponte (`worker.py`) são usados; a janela própria dela não foi copiada. Texto original abaixo.

# Fluxo — gerenciador de transferência de pastas para Windows

Aplicativo desktop (Python + PySide6) para **copiar, mover e excluir pastas e arquivos** com progresso em tempo real,
verificação de integridade e cancelamento seguro. Interface escura, inspirada no Windows 11.

## Recursos

- **Pastas e arquivos, inclusive vários de uma vez:** em cada cartão de origem use o botão **Pasta** ou **Arquivos**
  (seleção múltipla) ou arraste itens do Explorador para o cartão. Escolher um arquivo avulso transfere ou exclui
  **só aquele arquivo**: a pasta onde ele está e os outros arquivos não são tocados. O destino é sempre uma pasta.
- **Barra lateral com duas áreas separadas:** "Copiar e mover" e, à parte, a "Zona de risco" com **Excluir**.
  Em janelas estreitas a barra vira só ícones. Atalhos: `Ctrl+1` e `Ctrl+2`. Cada área tem os seus próprios passos
  numerados.
- **Conflito de nome, arquivo a arquivo:** se `teste.txt` já existe no destino, aparece um aviso com tamanho e data
  dos dois arquivos perguntando se deseja **Substituir**, **Manter ambos**, **Pular** ou cancelar. A caixa
  "Fazer o mesmo para os próximos conflitos" aplica a resposta ao restante.
- **Excluir em 3 passos deliberados:** (1) escolher o que excluir **não apaga nada**; (2) o app só **analisa** e
  mostra "Serão excluídos 1.480 arquivos e 31 pastas · 3,9 GB" (ou "Será excluído 1 arquivo"); (3) o botão vermelho só habilita depois disso e
  ainda abre uma confirmação final (o botão padrão é "Cancelar"). A remoção é feita com vários arquivos em
  paralelo. A exclusão é definitiva (não vai para a Lixeira). O app recusa raiz de disco, sua pasta de usuário,
  Documentos, Downloads, Área de Trabalho, as pastas do sistema e qualquer item dentro delas, e nunca segue
  atalhos de pasta.
- **Erros iguais em copiar, mover e excluir:** se um arquivo falhar (em uso, acesso negado...), aparece um aviso
  com **Tentar novamente**, **Pular** ou **Cancelar operação**. "Pular também os próximos erros" evita repetir
  a pergunta. Disco cheio só oferece tentar novamente (depois de liberar espaço) ou cancelar.
- O que falhou fica listado em "Ver detalhes" no final.
- Estrutura de pastas preservada, inclusive pastas vazias, datas e atributos dos arquivos.
- Caminhos longos (> 260 caracteres) suportados no Windows.
- Evita que o Windows suspenda o computador durante a transferência.

## Como o "Mover" protege seus dados

1. **Mesmo disco:** usa renomeação atômica do sistema (instantânea; não há risco de perda).
2. **Discos diferentes:** cada arquivo é copiado para um arquivo temporário, gravado em disco (`fsync`),
   relido e comparado por hash (BLAKE2b) com o original, e só então renomeado para o nome final.
   Apenas depois disso o original é removido. Se o original mudou durante a cópia, ele é mantido.
3. Pastas da origem só são removidas se ficaram vazias **e** existem no destino.

Ao mover entre discos a verificação é sempre feita. Em cópias ela pode ser desligada pelo interruptor
da tela principal (a cópia fica mais rápida; o tamanho gravado ainda é conferido).

Uma pasta escolhida é criada **dentro** do destino (`Destino\NomeDaPasta\...`), como no Explorador; um arquivo
avulso vai direto para o destino (`Destino\arquivo.txt`). Com vários itens, cada um segue essa regra.

## Requisitos

- Windows 10/11 e Python 3.10 ou superior (https://www.python.org/downloads/).
  Marque "Add python.exe to PATH" na instalação.

## Instalação e execução

```bat
py -3 -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
python main.py
```

Atalho: dê dois cliques em `run.bat` (cria o ambiente na primeira vez e abre o app).

## Testes

```bat
pip install -r requirements-dev.txt
python -m pytest
```

Cobrem: cópia e movimentação de pastas, arquivos avulsos e seleções mistas, estrutura/conteúdo/datas, verificação de integridade, conflito por arquivo
(substituir/manter/pular/cancelar/aplicar a todos), tentar novamente/pular/cancelar em copiar, mover e excluir,
exclusão em paralelo, travas de pastas protegidas, atalhos de pasta, cancelamento no meio da operação, disco cheio,
validações e o fluxo completo da interface com a thread real.

## Gerar o .exe

```bat
build.bat
```

O script cria o ambiente, instala as dependências, roda os testes e executa o PyInstaller.
O resultado é **`dist\Fluxo.exe`** (arquivo único, sem console).
Manualmente: `pip install -r requirements-dev.txt` e `pyinstaller --noconfirm fluxo.spec`.

Para regenerar o ícone: `python tools\make_icon.py`.

> Se o Windows SmartScreen avisar sobre um executável não assinado, é esperado para apps compilados
> localmente: clique em "Mais informações" > "Executar assim mesmo".

## Estrutura

| Arquivo | Função |
| --- | --- |
| `main.py` | Ponto de entrada |
| `ui.py` | Janela principal: barra lateral, páginas Copiar/mover e Excluir, diálogos e fluxo da operação |
| `widgets.py` | Tema, ícones SVG e componentes visuais (barra lateral, cartões, barra de progresso, interruptor, avisos) |
| `worker.py` | Executa o motor em `QThread` (e a análise da pasta a excluir) e conversa com a interface por sinais |
| `engine.py` | Motor de transferência, sem dependência de Qt (varredura, cópia, verificação, progresso) |
| `tests/` | Testes do motor e da interface |
| `fluxo.spec`, `build.bat` | Empacotamento com PyInstaller |
