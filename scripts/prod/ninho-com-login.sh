#!/usr/bin/env bash
# Ask routes of prod's ninho server with Lucas's session, to check the 200 of a data route after a
# prod change (df-0ch6x; the rule is in CLAUDE.md and docs/commands.md, "Prod is busy").
#
#   scripts/prod/ninho-com-login.sh /api/eu /api/financas/transacoes ...
#
# Reads NINHO_LOGIN_NOME and NINHO_LOGIN_SENHA from ~/.config/dataforge/ninho-login.env (outside the
# repository, mode 600, written by Lucas; NINHO_LOGIN_ENV overrides the path), logs in on
# http://127.0.0.1:8100 from Windows, sends a GET to each route with the session cookie, prints one
# "<route> <status>" line per route, and logs out. It never prints the password, the token or a body.
# The cookie is Secure, so PowerShell would not send it back over http on its own, and Windows
# PowerShell drops a Cookie header given in -Headers: it goes into the web session by hand.
# Exit 0 when every route answered 200, 1 when the login or a route did not, 2 on a usage error.
set -euo pipefail

arquivo="${NINHO_LOGIN_ENV:-$HOME/.config/dataforge/ninho-login.env}"
if [[ $# -eq 0 ]]; then
    echo "uso: $0 /api/rota [/api/outra ...]" >&2
    exit 2
fi
if [[ ! -r "$arquivo" ]]; then
    echo "falta $arquivo: o Lucas cria com o comando de docs/commands.md, 'Prod is busy'" >&2
    exit 2
fi
set -a
# shellcheck source=/dev/null
. "$arquivo"
set +a
: "${NINHO_LOGIN_NOME:?falta NINHO_LOGIN_NOME em $arquivo}" "${NINHO_LOGIN_SENHA:?falta NINHO_LOGIN_SENHA em $arquivo}"
NINHO_ROTAS="$*"
export NINHO_ROTAS
export WSLENV="NINHO_LOGIN_NOME:NINHO_LOGIN_SENHA:NINHO_ROTAS${WSLENV:+:$WSLENV}"

powershell.exe -NoProfile -NonInteractive -Command '
$base = "http://127.0.0.1:8100"
function Status($pedido) {
    try { return [int](& $pedido).StatusCode } catch {
        if ($_.Exception.Response) { return [int]$_.Exception.Response.StatusCode }
        Write-Output ("servidor fora do ar: " + $_.Exception.Message); exit 1
    }
}
$corpo = [Text.Encoding]::UTF8.GetBytes((@{ nome = $env:NINHO_LOGIN_NOME; senha = $env:NINHO_LOGIN_SENHA } | ConvertTo-Json -Compress))
try {
    $entrada = Invoke-WebRequest -UseBasicParsing -Method Post -ContentType "application/json; charset=utf-8" -Body $corpo "$base/api/entrar"
} catch {
    if ($_.Exception.Response) { Write-Output ("login " + [int]$_.Exception.Response.StatusCode) } else { Write-Output ("servidor fora do ar: " + $_.Exception.Message) }
    exit 1
}
if ($entrada.Headers["Set-Cookie"] -notmatch "ninho_sessao=([^;]+)") { Write-Output "login sem cookie"; exit 1 }
$sessao = New-Object Microsoft.PowerShell.Commands.WebRequestSession
$sessao.Cookies.Add((New-Object System.Net.Cookie("ninho_sessao", $Matches[1], "/", "127.0.0.1")))
$falhou = $false
foreach ($rota in $env:NINHO_ROTAS -split " ") {
    $codigo = Status { Invoke-WebRequest -UseBasicParsing -WebSession $sessao "$base$rota" }
    Write-Output "$rota $codigo"
    if ($codigo -ne 200) { $falhou = $true }
}
$null = Status { Invoke-WebRequest -UseBasicParsing -Method Post -WebSession $sessao "$base/api/sair" }
if ($falhou) { exit 1 }
' | tr -d '\r'
exit "${PIPESTATUS[0]}"
