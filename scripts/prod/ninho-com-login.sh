#!/usr/bin/env bash
# Ask routes of prod's ninho server with Lucas's session, to check the 200 of a data route after a
# prod change (df-0ch6x; the rule is in CLAUDE.md and docs/commands.md, "Prod is busy").
#
#   scripts/prod/ninho-com-login.sh /api/eu /api/financas/transacoes ...
#   scripts/prod/ninho-com-login.sh POST=202:/api/financas/aplicar
#   scripts/prod/ninho-com-login.sh 'POST=202:/api/financas/coleta#origem=tela'
#
# A route is "/api/rota" (a GET that must answer 200) or "METODO[=STATUS]:/api/rota": another method
# and the status it must answer (200 when left out). It goes with no body, unless "#campo=valor&outro=valor"
# follows the path of a method other than GET: then the body is the JSON object of those fields, each a string
# (df-qa063). A fragment never reaches a server, so "#" cannot be part of a route; no name or value may hold a
# space, "&" or "#", and a name no "=". A POST on prod does what the
# route does: /api/financas/aplicar runs the job (df-898a3).
# Reads NINHO_LOGIN_NOME from ~/.config/dataforge/ninho-login.env (outside the repository, mode 600,
# written by Lucas; NINHO_LOGIN_ENV overrides the path; any other line of it is ignored), opens a
# session with that name on http://127.0.0.1:8100 from Windows (there is no password, df-szrn9),
# asks each route with the session cookie, prints one "<route> <status>" line per route, and ends
# the session. It never prints the name, the token or a body. The name is all that says who Lucas
# is: when he changes it in the Ajustes, the file has to be written again, and the 401 says so.
# The cookie is Secure, so PowerShell would not send it back over http on its own, and Windows
# PowerShell drops a Cookie header given in -Headers: it goes into the web session by hand.
# Exit 0 when every route answered its expected status, 1 when the login or a route did not, 2 on a
# usage error.
set -euo pipefail

arquivo="${NINHO_LOGIN_ENV:-$HOME/.config/dataforge/ninho-login.env}"
if [[ $# -eq 0 ]]; then
    echo "uso: $0 [METODO[=STATUS]:]/api/rota[#campo=valor&...] ..." >&2
    exit 2
fi
for rota in "$@"; do
    campos='#[^&=#[:space:]]+=[^&#[:space:]]*(&[^&=#[:space:]]+=[^&#[:space:]]*)*'
    if [[ ! "$rota" =~ ^((GET|POST|PUT|PATCH|DELETE)(=[0-9]{3})?:)?/[^#[:space:]]*$ ]] \
        && [[ ! "$rota" =~ ^(POST|PUT|PATCH|DELETE)(=[0-9]{3})?:/[^#[:space:]]*$campos$ ]]; then
        echo "rota inválida: $rota (uso: [METODO[=STATUS]:]/api/rota[#campo=valor&...])" >&2
        exit 2
    fi
done
if [[ ! -r "$arquivo" ]]; then
    echo "falta $arquivo: o Lucas cria com o comando de docs/commands.md, 'Prod is busy'" >&2
    exit 2
fi
set -a
# shellcheck source=/dev/null
. "$arquivo"
set +a
: "${NINHO_LOGIN_NOME:?falta NINHO_LOGIN_NOME em $arquivo}"
NINHO_ROTAS="$*"
export NINHO_LOGIN_NOME NINHO_ROTAS NINHO_LOGIN_ARQUIVO="$arquivo"
export WSLENV="NINHO_LOGIN_NOME:NINHO_LOGIN_ARQUIVO:NINHO_ROTAS${WSLENV:+:$WSLENV}"

powershell.exe -NoProfile -NonInteractive -Command '
$base = "http://127.0.0.1:8100"
function Status($pedido) {
    try { return [int](& $pedido).StatusCode } catch {
        if ($_.Exception.Response) { return [int]$_.Exception.Response.StatusCode }
        Write-Output ("servidor fora do ar: " + $_.Exception.Message); exit 1
    }
}
$corpo = [Text.Encoding]::UTF8.GetBytes((@{ nome = $env:NINHO_LOGIN_NOME } | ConvertTo-Json -Compress))
try {
    $entrada = Invoke-WebRequest -UseBasicParsing -Method Post -ContentType "application/json; charset=utf-8" -Body $corpo "$base/api/entrar"
} catch {
    if ($_.Exception.Response) {
        $codigo = [int]$_.Exception.Response.StatusCode
        if ($codigo -eq 401) { Write-Output ("login 401: o nome de NINHO_LOGIN_NOME, em " + $env:NINHO_LOGIN_ARQUIVO + ", mudou nos Ajustes? O Lucas grava o arquivo de novo (docs/commands.md, Prod is busy)") }
        else { Write-Output "login $codigo" }
    } else { Write-Output ("servidor fora do ar: " + $_.Exception.Message) }
    exit 1
}
if ($entrada.Headers["Set-Cookie"] -notmatch "ninho_sessao=([^;]+)") { Write-Output "login sem cookie"; exit 1 }
$sessao = New-Object Microsoft.PowerShell.Commands.WebRequestSession
$sessao.Cookies.Add((New-Object System.Net.Cookie("ninho_sessao", $Matches[1], "/", "127.0.0.1")))
$falhou = $false
foreach ($rota in $env:NINHO_ROTAS -split " ") {
    $metodo = "GET"; $esperado = 200; $caminho = $rota
    if ($rota -match "^([A-Z]+)(?:=(\d{3}))?:(/.*)$") {
        $metodo = $Matches[1]; $caminho = $Matches[3]
        if ($Matches[2]) { $esperado = [int]$Matches[2] }
    }
    $extra = @{}
    if ($caminho -match "^([^#]*)#(.+)$") {
        $caminho = $Matches[1]; $campos = @{}
        foreach ($par in $Matches[2] -split "&") { $nome, $valor = $par -split "=", 2; $campos[$nome] = $valor }
        $extra = @{ ContentType = "application/json; charset=utf-8"; Body = [Text.Encoding]::UTF8.GetBytes(($campos | ConvertTo-Json -Compress)) }
    }
    $codigo = Status { Invoke-WebRequest -UseBasicParsing -Method $metodo -WebSession $sessao @extra "$base$caminho" }
    Write-Output "$rota $codigo"
    if ($codigo -ne $esperado) { $falhou = $true }
}
$null = Status { Invoke-WebRequest -UseBasicParsing -Method Post -WebSession $sessao "$base/api/sair" }
if ($falhou) { exit 1 }
' | tr -d '\r'
exit "${PIPESTATUS[0]}"
