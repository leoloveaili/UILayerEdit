param([switch]$CopyToken)
$ErrorActionPreference = "Stop"
$path = Join-Path (Split-Path $PSScriptRoot -Parent) ".env.m2.local"
if (!(Test-Path -LiteralPath $path)) { throw "Initialize .env.m2.local with GAMEUI_PG_PASSWORD first." }
$content = [IO.File]::ReadAllText($path)
function New-Secret {
    $buffer = New-Object byte[] 32
    $rng = [Security.Cryptography.RandomNumberGenerator]::Create()
    try { $rng.GetBytes($buffer) } finally { $rng.Dispose() }
    return [Convert]::ToBase64String($buffer).Replace('+','-').Replace('/','_')
}
foreach ($name in @('GAMEUI_ADMIN_TOKEN','GAMEUI_VAULT_KEY')) {
    if ($content -notmatch "(?m)^${name}=") {
        $line = [Environment]::NewLine + $name + '=' + (New-Secret) + [Environment]::NewLine
        [IO.File]::AppendAllText($path,$line,[Text.UTF8Encoding]::new($false))
        $content += $line
    }
}
if ($CopyToken) {
    $token = [regex]::Match($content, '(?m)^GAMEUI_ADMIN_TOKEN=([^\r\n]+)').Groups[1].Value
    if ($token.Length -lt 32) { throw "Configure a valid administrator token first." }
    Set-Clipboard -Value $token
    Write-Output 'Admin token copied. Paste it into the local /admin page.'
} else { Write-Output 'Admin credentials initialized. Use -CopyToken to sign in.' }
