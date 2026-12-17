#Requires -Version 7.0
param([string]$Output = (Join-Path $PSScriptRoot '../artifacts/release'))

$ErrorActionPreference = 'Stop'
$root = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '..')).Path
$Output = [IO.Path]::GetFullPath($Output, (Get-Location).Path)
$package = Join-Path $Output 'SymphonyADE-win-x64'
$zip = "$package.zip"
if ((Test-Path -LiteralPath $package) -or (Test-Path -LiteralPath $zip)) {
    throw 'A release already exists. Specify a new destination with -Output to preserve the previous build.'
}
$project = Join-Path $root 'src/SymphonyADE.Desktop/SymphonyADE.Desktop.csproj'
dotnet publish $project -c Release -r win-x64 --self-contained true -o $package -v:minimal
if ($LASTEXITCODE) { throw 'Publish failed.' }
Get-ChildItem -LiteralPath $package -Filter '*.pdb' -Recurse -File | Remove-Item -Force
if (Get-ChildItem -LiteralPath $package -Filter '*.pdb' -Recurse -File) {
    throw 'PDB files must not be included in a release package.'
}
Copy-Item -LiteralPath (Join-Path $root 'README.md') -Destination $package
Copy-Item -LiteralPath (Join-Path $root 'docs') -Destination $package -Recurse
$required = @('SymphonyADE.exe', 'SymphonyADE.dll', 'WebView2Loader.dll', 'coreclr.dll',
    'SymphonyADE.GitLab.dll', 'SymphonyADE.Infrastructure.dll', 'SymphonyADE.Orchestration.dll',
    'wwwroot/index.html', 'wwwroot/main.js', 'wwwroot/main.css', 'wwwroot/worker.js',
    'wwwroot/THIRD-PARTY-NOTICES.txt', 'README.md', 'docs/WORKFLOW.example.md',
    'Tomlyn.dll', 'System.Text.Encoding.CodePages.dll', 'docs/Codex.example.toml', 'docs/WORKFLOW.override.example.md',
    'docs/Codex-Deployment.md', 'docs/skills/verify-acceptance/SKILL.md',
    'docs/WORKFLOW.erp.example.md', 'docs/skills/erp-regression/SKILL.md')
$required += Get-Content -LiteralPath (Join-Path $root 'src/SymphonyADE.Desktop/wwwroot/assets.txt')
foreach ($asset in $required) {
    $path = Join-Path $package $asset
    if (!(Test-Path -LiteralPath $path -PathType Leaf) -or (Get-Item -LiteralPath $path).Length -lt 1) {
        throw "Missing asset $asset"
    }
}
[IO.Compression.ZipFile]::CreateFromDirectory($package, $zip, [IO.Compression.CompressionLevel]::Optimal, $true)
$archive = [IO.Compression.ZipFile]::OpenRead($zip)
try {
    foreach ($asset in $required) {
        if ($null -eq $archive.GetEntry("SymphonyADE-win-x64/$asset")) { throw "Archive missing $asset" }
    }
    if ($archive.Entries | Where-Object { $_.FullName.EndsWith('.pdb', [StringComparison]::OrdinalIgnoreCase) }) {
        throw 'Release archive contains PDB symbol files.'
    }
} finally { $archive.Dispose() }
$hash = (Get-FileHash -LiteralPath $zip -Algorithm SHA256).Hash.ToLowerInvariant()
"$hash  $([IO.Path]::GetFileName($zip))" | Set-Content -LiteralPath "$zip.sha256" -Encoding ascii
Write-Output "Verified $zip"
Write-Output "SHA256 $hash"
