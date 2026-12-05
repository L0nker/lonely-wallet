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

Write-Host "1/5 - Conferindo o APK..." -ForegroundColor Cyan
$ResolvedApk = (Resolve-Path -LiteralPath $ApkPath -ErrorAction Stop).Path
$ApkInfo = Get-Item -LiteralPath $ResolvedApk
if ($ApkInfo.Length -ne $ExpectedSize) {
    throw "Tamanho inesperado: $($ApkInfo.Length) bytes. Esperado: $ExpectedSize bytes."
}
$ActualSha256 = (Get-FileHash -LiteralPath $ResolvedApk -Algorithm SHA256).Hash.ToLowerInvariant()
if ($ActualSha256 -ne $ExpectedSha256) {
    throw "SHA-256 não confere. Esperado: $ExpectedSha256; recebido: $ActualSha256"
}
Write-Host "APK verificado: $($ApkInfo.Length) bytes; SHA-256 correto." -ForegroundColor Green

Write-Host "2/5 - Localizando GitHub CLI..." -ForegroundColor Cyan
$GhCommand = Get-Command gh.exe -ErrorAction SilentlyContinue
if ($GhCommand) {
    $GhExe = $GhCommand.Source
} else {
    $GhCandidates = @(
        (Join-Path $env:ProgramFiles "GitHub CLI\gh.exe"),
        (Join-Path ${env:ProgramFiles(x86)} "GitHub CLI\gh.exe"),
        (Join-Path $env:LOCALAPPDATA "Programs\GitHub CLI\gh.exe"),
        (Join-Path $env:LOCALAPPDATA "Microsoft\WinGet\Links\gh.exe")
    ) | Where-Object { $_ -and (Test-Path -LiteralPath $_) }
    $GhExe = $GhCandidates | Select-Object -First 1
}
if (-not $GhExe) {
    throw "Não localizei gh.exe. Feche e reabra o PowerShell; se continuar, instale GitHub CLI com winget install --id GitHub.cli -e."
}
Write-Host "GitHub CLI: $GhExe" -ForegroundColor Green

Write-Host "3/5 - Conferindo autenticação..." -ForegroundColor Cyan
& $GhExe auth status --hostname github.com
if ($LASTEXITCODE -ne 0) {
    Write-Host "É necessário autenticar sua conta GitHub. Siga o login no navegador..." -ForegroundColor Yellow
    & $GhExe auth login --hostname github.com --web
    if ($LASTEXITCODE -ne 0) { throw "Falha na autenticação GitHub." }
}

Write-Host "4/5 - Conferindo arquivos de publicação..." -ForegroundColor Cyan
$NotesPath = Join-Path $PSScriptRoot "RELEASE-NOTES.md"
$ChecksumPath = Join-Path $PSScriptRoot "SHA256SUMS.txt"
if (-not (Test-Path -LiteralPath $NotesPath)) { throw "Notas não encontradas: $NotesPath" }
if (-not (Test-Path -LiteralPath $ChecksumPath)) { throw "Checksum não encontrado: $ChecksumPath" }
& $GhExe release view $Tag --repo $Repo *> $null
if ($LASTEXITCODE -eq 0) {
    throw "A Release $Tag já existe. Nenhum arquivo foi enviado nem sobrescrito."
}

Write-Host "5/5 - Criando Release e anexando APK..." -ForegroundColor Cyan
$StagingApk = Join-Path $env:TEMP $AssetName
Copy-Item -LiteralPath $ResolvedApk -Destination $StagingApk -Force
& $GhExe release create $Tag $StagingApk $ChecksumPath --repo $Repo --title "Lonely Wallet Android v7.0.37" --notes-file $NotesPath --target main
if ($LASTEXITCODE -ne 0) { throw "O GitHub CLI falhou ao criar a Release ou enviar os assets." }
Write-Host "Release publicada. Conferindo os assets..." -ForegroundColor Green
& $GhExe release view $Tag --repo $Repo
if ($LASTEXITCODE -ne 0) { throw "A Release foi criada, mas não consegui confirmar sua leitura." }
Write-Host "Concluído: https://github.com/L0nker/lonely-wallet/releases/tag/v7.0.37" -ForegroundColor Green