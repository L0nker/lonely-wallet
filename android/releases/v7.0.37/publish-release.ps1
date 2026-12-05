[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)]
    [string]$ApkPath
)

$ErrorActionPreference = "Stop"

$Repo = "L0nker/lonely-wallet"
$Tag = "v7.0.37"
$AssetName = "LonelyWallet-Android-v7.0.37-debug.apk"
$ExpectedSize = 18072826
$ExpectedSha256 = "f0eb47c9a278d33c6955964e88813a15d729724d4468a8461d528bfdb6294607"

$ResolvedApk = (Resolve-Path -LiteralPath $ApkPath -ErrorAction Stop).Path
$ApkInfo = Get-Item -LiteralPath $ResolvedApk

if ($ApkInfo.Length -ne $ExpectedSize) {
    throw "Tamanho inesperado do APK: $($ApkInfo.Length) bytes. Esperado: $ExpectedSize bytes."
}

$ActualSha256 = (Get-FileHash -LiteralPath $ResolvedApk -Algorithm SHA256).Hash.ToLowerInvariant()
if ($ActualSha256 -ne $ExpectedSha256) {
    throw "SHA-256 do APK não confere. Esperado: $ExpectedSha256; recebido: $ActualSha256"
}

if (-not (Get-Command gh -ErrorAction SilentlyContinue)) {
    throw "GitHub CLI (gh) não encontrado. Instale com: winget install --id GitHub.cli -e"
}

& gh auth status --hostname github.com
if ($LASTEXITCODE -ne 0) {
    throw "Faça login no GitHub CLI com: gh auth login"
}

& gh release view $Tag --repo $Repo *> $null
if ($LASTEXITCODE -eq 0) {
    throw "A Release $Tag já existe. Não foi sobrescrita; confira-a antes de publicar novamente."
}

$NotesPath = Join-Path $PSScriptRoot "RELEASE-NOTES.md"
$ChecksumPath = Join-Path $PSScriptRoot "SHA256SUMS.txt"
if (-not (Test-Path -LiteralPath $NotesPath)) { throw "Arquivo de notas não encontrado: $NotesPath" }
if (-not (Test-Path -LiteralPath $ChecksumPath)) { throw "Arquivo de checksum não encontrado: $ChecksumPath" }

$StagingApk = Join-Path $env:TEMP $AssetName
Copy-Item -LiteralPath $ResolvedApk -Destination $StagingApk -Force

Write-Host "Publicando $AssetName em $Repo, tag $Tag..." -ForegroundColor Cyan
& gh release create $Tag $StagingApk $ChecksumPath --repo $Repo --title "Lonely Wallet Android v7.0.37" --notes-file $NotesPath --target main
if ($LASTEXITCODE -ne 0) {
    throw "O GitHub CLI não conseguiu criar a Release. Verifique a mensagem acima."
}

Write-Host "Release publicada com sucesso:" -ForegroundColor Green
& gh release view $Tag --repo $Repo --web