# SOMENTE LEITURA: mede quanto espaco o desenvolvimento deste projeto ocupou no seu computador. NAO apaga nada.
# Uso:  powershell -ExecutionPolicy Bypass -File .\ferramentas\medir_instalacao.ps1 -Projeto "C:\Projetos\Ferramentas_agente_ia\legendador"
param([string]$Projeto = (Split-Path -Parent (Split-Path -Parent $MyInvocation.MyCommand.Path)))
$ErrorActionPreference = "Continue"
function MB($caminho) {
    if (-not (Test-Path -LiteralPath $caminho)) { return $null }
    $s = (Get-ChildItem -LiteralPath $caminho -Recurse -Force -ErrorAction SilentlyContinue | Measure-Object Length -Sum).Sum
    if ($null -eq $s) { return 0 }
    return [math]::Round($s / 1MB, 1)
}
$itens = @()
function Add-Item($grupo, $nome, $caminho) {
    $mb = MB $caminho
    if ($null -ne $mb) { $script:itens += [pscustomobject]@{ Grupo = $grupo; Item = $nome; MB = $mb; Caminho = $caminho } }
}
# Dentro do projeto
foreach ($n in @(".venv", "modelos", "models", "trabalho", "saida", "entrada", ".pytest_cache")) { Add-Item "Projeto" $n (Join-Path $Projeto $n) }
$pyc = (Get-ChildItem -LiteralPath $Projeto -Recurse -Directory -Force -Filter "__pycache__" -ErrorAction SilentlyContinue |
        ForEach-Object { (Get-ChildItem -LiteralPath $_.FullName -Recurse -Force -ErrorAction SilentlyContinue | Measure-Object Length -Sum).Sum } |
        Measure-Object -Sum).Sum
if ($pyc) { $itens += [pscustomobject]@{ Grupo = "Projeto"; Item = "__pycache__ (soma)"; MB = [math]::Round($pyc / 1MB, 1); Caminho = $Projeto } }
# Caches do usuario (compartilhados com outros projetos: confira antes de apagar)
Add-Item "Cache do usuario" "pip" (Join-Path $env:LOCALAPPDATA "pip\Cache")
Add-Item "Cache do usuario" "huggingface" (Join-Path $env:USERPROFILE ".cache\huggingface")
Add-Item "Cache do usuario" "torch" (Join-Path $env:USERPROFILE ".cache\torch")
Add-Item "Cache do usuario" "imageio" (Join-Path $env:APPDATA "imageio")
# Temporarios que a interface deixa
foreach ($p in @("legendador_ui", "legendador_*", "previa_legenda_*", "camada_legenda_*")) {
    Get-ChildItem -Path (Join-Path $env:TEMP $p) -Force -ErrorAction SilentlyContinue | ForEach-Object { Add-Item "Temporarios" $_.Name $_.FullName }
}
$itens | Sort-Object Grupo, @{ Expression = "MB"; Descending = $true } | Format-Table -AutoSize
Write-Host ("Total listado: {0} MB" -f [math]::Round(($itens | Measure-Object MB -Sum).Sum, 1))
Write-Host ""
# Pacotes Python GLOBAIS (fora de qualquer venv) ligados a este projeto. numpy e huggingface-hub costumam ser de OUTROS projetos.
$nomes = "faster-whisper|ctranslate2|onnxruntime|piper-tts|sherpa-onnx|sherpa-onnx-core|PySide6|shiboken6|deep-translator|edge-tts|sentencepiece|imageio-ffmpeg|huggingface-hub|numpy|av|tokenizers"
foreach ($exe in @("python", "py")) {
    if (-not (Get-Command $exe -ErrorAction SilentlyContinue)) { continue }
    Write-Host "== pip list global de '$exe' (filtrado):"
    & $exe -m pip list --format=freeze 2>$null | Where-Object { $_ -match "^($nomes)==" }
    break
}
Write-Host ""
Write-Host "Node.js: este projeto NAO usa Node, npm nem Electron."
