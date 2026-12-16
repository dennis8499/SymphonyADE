#Requires -Version 7.0
param([switch]$Full)
$ErrorActionPreference = 'Stop'
$codexSetting = $env:ADE_TEST_CODEX
$solution = Join-Path $PSScriptRoot '../SymphonyADE.slnx'
dotnet restore $solution --verbosity quiet
if ($LASTEXITCODE) { throw 'Package restore failed.' }
$endpoint = if ($env:DOCKER_HOST) { $env:DOCKER_HOST } else { docker context inspect --format '{{.Endpoints.docker.Host}}' }
if ($endpoint -notmatch '^(npipe|unix)://') { throw "Only local Docker contexts are supported." }
$listener = [Net.Sockets.TcpListener]::new([Net.IPAddress]::Loopback,0)
$listener.Start()
$port = $listener.LocalEndpoint.Port
$listener.Stop()
$url = "http://127.0.0.1:$port"
$name = 'ade-test-'+[Guid]::NewGuid().ToString('N')
$config = "external_url '$url'; letsencrypt['enable']=false; prometheus_monitoring['enable']=false; gitlab_rails['usage_ping_enabled']=false; puma['worker_processes']=2; sidekiq['concurrency']=5"
$id = docker run --detach --rm --pull=never --name $name --hostname ade.test --shm-size 256m --publish "127.0.0.1:${port}:$port" --env "GITLAB_OMNIBUS_CONFIG=$config" gitlab/gitlab-ce:16.11.10-ce.0
if ($LASTEXITCODE -ne 0 -or $id -notmatch '^[a-f0-9]{64}$') { throw "Local fixture creation failed." }
try {
    Write-Output "Waiting for isolated GitLab CE 16.11.10 on loopback."
    for ($n=0; $n -lt 120; $n++) {
        docker exec $id curl --max-time 4 -fs "$url/-/readiness" *> $null
        if ($LASTEXITCODE -eq 0) { break }
        Start-Sleep -Seconds 5
    }
    if ($n -ge 120) { throw 'GitLab startup timed out.' }
    $bootstrap = "u=User.find_by_username!('root'); t=u.personal_access_tokens.create!(name:'ade_fixture',scopes:[:api],expires_at:Date.tomorrow); puts t.token"
    $fixture = docker exec $id gitlab-rails runner $bootstrap
    if ($LASTEXITCODE -ne 0) { throw 'Cannot provision disposable account.' }
    $env:ADE_LOCAL_FIXTURE = $url
    $env:ADE_LOCAL_TOKEN = @($fixture)[-1]
    Write-Output 'Running against isolated GitLab.'
    if ($Full) {
        $env:ADE_TEST_CODEX = '1'
        dotnet test $solution --configuration Release --no-restore --verbosity minimal
    } else {
        dotnet test "$PSScriptRoot/../tests/SymphonyADE.IntegrationTests" --filter 'FullyQualifiedName~GitLabTests' --no-restore
    }
    if ($LASTEXITCODE) { throw 'GitLab integration test failed.' }
} finally {
    $env:ADE_TEST_CODEX = $codexSetting
    $env:ADE_LOCAL_TOKEN = $null
    $env:ADE_LOCAL_FIXTURE = $null
    docker stop --time 15 $id | Out-Null
    Write-Output 'Stopped isolated GitLab.'
}
