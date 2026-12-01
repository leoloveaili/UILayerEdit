$ErrorActionPreference = 'Stop'
$path = Join-Path (Split-Path $PSScriptRoot -Parent) '.env.m2.local'
$envText = [IO.File]::ReadAllText($path)
foreach ($name in @('GAMEUI_LOCAL_S3_USER','GAMEUI_LOCAL_S3_SECRET')) {
    if ($envText -notmatch "(?m)^${name}=") {
        $bytes = New-Object byte[] 32
        $rng = [Security.Cryptography.RandomNumberGenerator]::Create()
        try { $rng.GetBytes($bytes) } finally { $rng.Dispose() }
        $value = [Convert]::ToBase64String($bytes).Replace('+','-').Replace('/','_').TrimEnd('=')
        [IO.File]::AppendAllText($path, [Environment]::NewLine + $name + '=' + $value + [Environment]::NewLine, [Text.UTF8Encoding]::new($false))
    }
}
if ($envText -notmatch '(?m)^COMPOSE_FILE=' -and $envText -notmatch '(?m)^COMPOSE_PATH_SEPARATOR=') {
    $options = [Environment]::NewLine + 'COMPOSE_PATH_SEPARATOR=;' + [Environment]::NewLine +
        'COMPOSE_FILE=compose.yaml;compose.s3.yaml' + [Environment]::NewLine
    [IO.File]::AppendAllText($path, $options, [Text.UTF8Encoding]::new($false))
}
Write-Output 'Local storage credentials initialized.'
