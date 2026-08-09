param(
    [Parameter(Mandatory = $true)]
    [string]$ExpectedAddress
)

$ErrorActionPreference = "Stop"
$addresses = Get-NetIPAddress -AddressFamily IPv4 -PrefixOrigin Manual, Dhcp |
    Where-Object { $_.IPAddress -notlike "127.*" } |
    Select-Object -ExpandProperty IPAddress

if ($addresses -notcontains $ExpectedAddress) {
    throw "找不到固定區網 IP $ExpectedAddress。請先設定 DHCP 保留或固定 IP。"
}

Write-Output "已確認區網 IP：$ExpectedAddress"
