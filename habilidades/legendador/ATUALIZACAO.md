# Atualização 2026-11-08 (versão nova do legendador portada para o formato Lumi)

Trazido da versão nova: voz **Kokoro** (opcional), **teste de voz**, **vídeos longos em partes** (divisão, junção,
retomada), trava de rede do modo local, interface atualizada (`ui_temporaria`).
Mantido da versão Lumi: ponte `acao.py`, motor em processo à parte, downloads só pelo `instalar`, SHA-256, cancelamento,
conferência no disco, `trabalho/` para intermediários, `transcricao`/`formato_transcricao`, `se_existir`.
Corrigido (bug da versão nova): ao juntar partes, os `.txt` nunca eram juntados (`Path(".txt").suffix` é vazio).
Não trazidos (não servem à Lumi): menu e perguntas do terminal, `buscador.py`, `preparar_modelos.py` (substituído por
`acao=instalar`), `.bat`.
Novo na ponte: parâmetro `voz_local` (`piper` | `kokoro`). Novo no instalador: `-Kokoro`.
Testes: 205 passam, 3 pulados (novos: tests/test_partes.py e um caso em tests/test_ponte.py). Contrato com a Lumi real (LUMI_RAIZ) não foi rodado.
