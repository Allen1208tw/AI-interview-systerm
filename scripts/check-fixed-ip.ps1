param(
    [Parameter(Mandatory = $true)]
    [string]$ExpectedAddress
)

$ErrorActionPreference = "Stop"
$addresses = Get-NetIPAddress -AddressFamily IPv4 -PrefixOrigin Manual, Dhcp |
    Where-Object { $_.IPAddress -notlike "127.*" } |
    Select-Object -ExpandProperty IPAddress

if ($addresses -notcontains $ExpectedAddress) {
    throw "Configured LAN IP $ExpectedAddress was not found. Set a DHCP reservation or static IP first."
}

Write-Output "Confirmed LAN IP: $ExpectedAddress"
