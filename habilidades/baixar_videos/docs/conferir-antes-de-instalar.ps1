# conferir-antes-de-instalar.ps1 - SOMENTE LEITURA. Nao baixa nenhum arquivo (so cabecalhos e o SHASUMS256.txt) e nao altera nada.
# Mostra o tamanho REAL, informado pelos servidores, do que a habilidade vai baixar, e a linha de hash oficial do node.exe.
# Uso:  powershell -ExecutionPolicy Bypass -File .\docs\conferir-antes-de-instalar.ps1
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
$ver = '24.13.1'   # igual a NODE_VERSION em bvlib\nodeportatil.py

function TamanhoRemoto([string]$url) {
  try {
    $r = Invoke-WebRequest -Uri $url -Method Head -UseBasicParsing -MaximumRedirection 5
    $n = $r.Headers['Content-Length']
    if ($n) { return [int64]($n | Select-Object -First 1) }
  } catch { }
  try {
    $r = Invoke-WebRequest -Uri $url -Headers @{ Range = 'bytes=0-0' } -UseBasicParsing -MaximumRedirection 5
    $cr = [string]($r.Headers['Content-Range'] | Select-Object -First 1)
    if ($cr -match '/(\d+)$') { return [int64]$Matches[1] }
  } catch { }
  return $null
}

$itens = @(
  @{ Nome = "node.exe $ver (nodejs.org)";   Url = "https://nodejs.org/dist/v$ver/win-x64/node.exe" },
  @{ Nome = 'yt-dlp 2026.10.21 (GitHub)';   Url = 'https://github.com/yt-dlp/yt-dlp/releases/download/2026.10.21/yt-dlp.exe' },
  @{ Nome = 'FFmpeg GPL win64 (BtbN)';      Url = 'https://github.com/BtbN/FFmpeg-Builds/releases/download/latest/ffmpeg-master-latest-win64-gpl.zip' }
)
$total = 0L
$linhas = foreach ($i in $itens) {
  $n = TamanhoRemoto $i.Url
  if ($n) { $total += $n }
  [pscustomobject]@{ Item = $i.Nome; Bytes = $n; MB = $(if ($n) { [math]::Round($n / 1MB, 1) } else { 'nao informado' }) }
}
$linhas | Format-Table -AutoSize
"Total medido: {0} MB (some o que o servidor nao informou)" -f [math]::Round($total / 1MB, 1)

""
"Linha oficial do node.exe no SHASUMS256.txt (confira por outro meio de sua confianca antes de fixar):"
try {
  $sums = (Invoke-WebRequest -Uri "https://nodejs.org/dist/v$ver/SHASUMS256.txt" -UseBasicParsing).Content
  ($sums -split "`n") | Where-Object { $_ -match 'win-x64/node\.exe' }
} catch { "Nao consegui ler o SHASUMS256.txt: $($_.Exception.Message)" }
"Para fixar: cole o hash em NODE_SHA256_FIXADO, em bvlib\nodeportatil.py."
