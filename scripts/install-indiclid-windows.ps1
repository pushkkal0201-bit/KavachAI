param(
    [Parameter(Mandatory = $true)]
    [string]$Python,
    [string]$CacheDirectory = $env:TEMP
)

$ErrorActionPreference = 'Stop'
$repo = Split-Path $PSScriptRoot -Parent
$cache = [System.IO.Path]::GetFullPath($CacheDirectory)
[System.IO.Directory]::CreateDirectory($cache) | Out-Null
$header = Join-Path $cache ("fasttext-msvc-" + [Guid]::NewGuid().ToString("N") + ".h")
$previousCl = $env:CL
$previousCache = $env:PIP_CACHE_DIR
$previousTemp = $env:TEMP
$previousTmp = $env:TMP

try {
    @'
#pragma once
#include <Python.h>
using ssize_t = Py_ssize_t;
'@ | Set-Content -LiteralPath $header -Encoding ascii
    $env:CL = "$previousCl /std:c++17 /utf-8 /FI`"$header`""
    $env:PIP_CACHE_DIR = Join-Path $cache "pip"
    $env:TEMP = $cache
    $env:TMP = $cache
    & $Python -m pip install -r (Join-Path $repo "p0/requirements-indiclid.txt")
    if ($LASTEXITCODE -ne 0) { throw "The optional fastText build failed." }
}
finally {
    $env:CL = $previousCl
    $env:PIP_CACHE_DIR = $previousCache
    $env:TEMP = $previousTemp
    $env:TMP = $previousTmp
    Remove-Item -LiteralPath $header -ErrorAction SilentlyContinue
}
