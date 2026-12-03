[CmdletBinding()]
param(
    [string]$ResourceGroupName = "rg-aqar-ai-live",
    [string]$Location = "uaenorth",
    [string]$VmName = "aqar-ai-live",
    [string]$DnsLabel = "",
    [string]$AdminUsername = "aqaradmin",
    [string]$SubscriptionId = ""
)

$ErrorActionPreference = "Stop"

$scriptDirectory = Split-Path -Parent $MyInvocation.MyCommand.Path
$localDirectory = Join-Path $scriptDirectory ".local"
$keyPath = Join-Path $localDirectory "id_ed25519"
$publicKeyPath = "${keyPath}.pub"
$parametersPath = Join-Path $localDirectory "deployment-parameters.json"

if (-not (Get-Command az -ErrorAction SilentlyContinue)) {
    throw "Azure CLI is required. Install it from https://learn.microsoft.com/cli/azure/install-azure-cli-windows"
}
if (-not (Get-Command ssh-keygen -ErrorAction SilentlyContinue)) {
    throw "OpenSSH Client (ssh-keygen) is required to generate a VM administrator key."
}

$null = & az account show --only-show-errors --output json
if ($LASTEXITCODE -ne 0) {
    throw "Azure CLI is not signed in. Run 'az login' and select the intended subscription."
}

if ($SubscriptionId) {
    $null = & az account set --subscription $SubscriptionId
    if ($LASTEXITCODE -ne 0) {
        throw "Could not select the requested Azure subscription."
    }
}

if (-not $DnsLabel) {
    $suffix = [Guid]::NewGuid().ToString("N").Substring(0, 8)
    $DnsLabel = "aqar-ai-${suffix}"
}
if ($DnsLabel -notmatch '^[a-zA-Z0-9-]{3,63}$') {
    throw "DnsLabel must be 3–63 characters and contain only letters, numbers, and hyphens."
}
if ($Location -ne "uaenorth") {
    throw "This reviewed estimate and endpoint configuration target UAE North (uaenorth)."
}

New-Item -ItemType Directory -Path $localDirectory -Force | Out-Null
if (-not (Test-Path -LiteralPath $publicKeyPath)) {
    & ssh-keygen -q -t ed25519 -N "" -C $VmName -f $keyPath
    if ($LASTEXITCODE -ne 0) {
        throw "Could not generate the administrator SSH key."
    }
}

$sshPublicKey = (Get-Content -LiteralPath $publicKeyPath -Raw).Trim()
$publicFqdn = "${DnsLabel}.${Location}.cloudapp.azure.com"
$bootstrapTemplate = Get-Content -LiteralPath (Join-Path $scriptDirectory "cloud-init.sh") -Raw
$bootstrapScript = $bootstrapTemplate.Replace("__PUBLIC_FQDN__", $publicFqdn)

$parameters = @{
    '$schema' = "https://schema.management.azure.com/schemas/2019-04-01/deploymentParameters.json#"
    contentVersion = "1.0.0.0"
    parameters = @{
        location = @{ value = $Location }
        vmName = @{ value = $VmName }
        adminUsername = @{ value = $AdminUsername }
        sshPublicKey = @{ value = $sshPublicKey }
        dnsLabel = @{ value = $DnsLabel }
        bootstrapScript = @{ value = $bootstrapScript }
        vmSize = @{ value = "Standard_B2s" }
    }
}
$parameters | ConvertTo-Json -Depth 10 | Set-Content -LiteralPath $parametersPath -Encoding utf8NoBOM

Write-Host "Creating resource group ${ResourceGroupName} in ${Location}..."
$null = & az group create --name $ResourceGroupName --location $Location --only-show-errors --output json
if ($LASTEXITCODE -ne 0) {
    throw "Could not create or access the Azure resource group."
}

Write-Host "Creating the Aqar-AI VM and public endpoint..."
$deploymentJson = & az deployment group create `
    --resource-group $ResourceGroupName `
    --template-file (Join-Path $scriptDirectory "main.bicep") `
    --parameters "@${parametersPath}" `
    --only-show-errors `
    --output json
if ($LASTEXITCODE -ne 0) {
    throw "Azure deployment failed. Review the deployment operation details in the portal."
}

$deployment = $deploymentJson | ConvertFrom-Json
$siteUrl = $deployment.properties.outputs.appUrl.value
Write-Host "Deployment submitted. The VM is bootstrapping the app and data import."
Write-Host "Live URL: ${siteUrl}"
Write-Host "Resource group: ${ResourceGroupName}"
