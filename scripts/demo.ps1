[CmdletBinding()]
param(
    [string]$BaseUrl = "http://localhost:8000",
    [string]$Username = "demo-owner",
    [string]$Password = $env:DEMO_PASSWORD,
    [ValidateRange(1, 60)]
    [int]$PollIntervalSeconds = 2,
    [ValidateRange(10, 1800)]
    [int]$TimeoutSeconds = 120
)

$ErrorActionPreference = "Stop"
$BaseUrl = $BaseUrl.TrimEnd("/")

if ([string]::IsNullOrWhiteSpace($Password)) {
    throw "Password is required. Pass -Password or set DEMO_PASSWORD."
}

$scanPath = Join-Path (Split-Path -Parent $PSScriptRoot) "examples/secflow-demo-scan.json"
if (-not (Test-Path -LiteralPath $scanPath -PathType Leaf)) {
    throw "Demo scan report was not found: $scanPath"
}

function Invoke-SecFlowJson {
    param(
        [Parameter(Mandatory = $true)]
        [string]$Method,
        [Parameter(Mandatory = $true)]
        [string]$Uri,
        [hashtable]$Headers,
        [object]$Body
    )

    $request = @{
        Method = $Method
        Uri = $Uri
        ErrorAction = "Stop"
    }
    if ($null -ne $Headers) {
        $request.Headers = $Headers
    }
    if ($null -ne $Body) {
        $request.ContentType = "application/json"
        $request.Body = $Body | ConvertTo-Json -Depth 10
    }

    try {
        return Invoke-RestMethod @request
    }
    catch {
        $detail = $_.ErrorDetails.Message
        if ([string]::IsNullOrWhiteSpace($detail)) {
            $detail = $_.Exception.Message
        }
        throw "SecFlow request failed: $Method $Uri. $detail"
    }
}

Write-Host "Authenticating as $Username..."
$login = Invoke-SecFlowJson `
    -Method "POST" `
    -Uri "$BaseUrl/api/auth/token/" `
    -Body @{ username = $Username; password = $Password }

if ([string]::IsNullOrWhiteSpace([string]$login.access)) {
    throw "Authentication succeeded without an access token."
}

$accessToken = [string]$login.access
$login = $null
$Password = $null
$authHeaders = @{ Authorization = "Bearer $accessToken" }
Write-Host "Authentication succeeded. Token is kept in memory and will not be displayed."

$organizations = @(
    Invoke-SecFlowJson -Method "GET" -Uri "$BaseUrl/api/organizations/" -Headers $authHeaders
)
$organization = $organizations | Where-Object { $_.slug -eq "secflow-demo" } | Select-Object -First 1
if ($null -eq $organization) {
    $organization = $organizations | Select-Object -First 1
}
if ($null -eq $organization) {
    throw "No organization is available to this user. Run seed_demo_data first."
}
Write-Host "Organization: $($organization.name)"

$projectsUri = "$BaseUrl/api/organizations/$($organization.id)/projects/"
$projects = @(Invoke-SecFlowJson -Method "GET" -Uri $projectsUri -Headers $authHeaders)
$project = $projects | Where-Object { $_.slug -eq "secflow-demo-project" } | Select-Object -First 1
if ($null -eq $project) {
    $project = $projects | Select-Object -First 1
}
if ($null -eq $project) {
    throw "No project is available in organization $($organization.id)."
}
Write-Host "Project: $($project.name)"

$scansUri = "$projectsUri$($project.id)/scans/"
$reportHash = (Get-FileHash -LiteralPath $scanPath -Algorithm SHA256).Hash.ToLowerInvariant()
$scans = @(Invoke-SecFlowJson -Method "GET" -Uri $scansUri -Headers $authHeaders)
$scan = $scans | Where-Object { $_.file_sha256 -eq $reportHash } | Select-Object -First 1

if ($null -eq $scan) {
    Write-Host "Uploading examples/secflow-demo-scan.json..."
    Add-Type -AssemblyName System.Net.Http
    $client = [System.Net.Http.HttpClient]::new()
    $client.DefaultRequestHeaders.Authorization = `
        [System.Net.Http.Headers.AuthenticationHeaderValue]::new("Bearer", $accessToken)
    $multipart = [System.Net.Http.MultipartFormDataContent]::new()
    $fileStream = [System.IO.File]::OpenRead($scanPath)
    $fileContent = [System.Net.Http.StreamContent]::new($fileStream)
    $fileContent.Headers.ContentType = `
        [System.Net.Http.Headers.MediaTypeHeaderValue]::new("application/json")
    $multipart.Add($fileContent, "file", [System.IO.Path]::GetFileName($scanPath))

    try {
        $response = $client.PostAsync($scansUri, $multipart).GetAwaiter().GetResult()
        $responseBody = $response.Content.ReadAsStringAsync().GetAwaiter().GetResult()
        if (-not $response.IsSuccessStatusCode) {
            throw "Scan upload returned HTTP $([int]$response.StatusCode): $responseBody"
        }
        $scan = $responseBody | ConvertFrom-Json
    }
    finally {
        $multipart.Dispose()
        $client.Dispose()
    }
}
else {
    Write-Host "The same report already exists; reusing Scan $($scan.id)."
}

if ($null -eq $scan.id) {
    throw "The Scan response does not contain an ID."
}

$scanUri = "$scansUri$($scan.id)/"
$terminalStatuses = @("COMPLETED", "PARTIALLY_COMPLETED", "FAILED")
$deadline = [DateTime]::UtcNow.AddSeconds($TimeoutSeconds)

do {
    $scan = Invoke-SecFlowJson -Method "GET" -Uri $scanUri -Headers $authHeaders
    Write-Host "Scan status: $($scan.status)"
    if ($terminalStatuses -contains $scan.status) {
        break
    }
    if ([DateTime]::UtcNow -ge $deadline) {
        throw "Timed out after $TimeoutSeconds seconds while waiting for Scan $($scan.id)."
    }
    Start-Sleep -Seconds $PollIntervalSeconds
} while ($true)

$findingsUri = "$projectsUri$($project.id)/findings/"
$findings = @(Invoke-SecFlowJson -Method "GET" -Uri $findingsUri -Headers $authHeaders)
if ($null -eq $findings) {
    throw "The Findings endpoint returned no response."
}
Write-Host "Scan Findings processed: $($scan.processed_findings)"
Write-Host "Scan counters: total=$($scan.total_findings), processed=$($scan.processed_findings), errors=$($scan.error_findings)"

$accessToken = $null
$authHeaders = $null

if ($scan.status -eq "FAILED") {
    throw "Scan processing finished with FAILED status."
}

Write-Host "Demo read/upload flow completed with status $($scan.status)."
