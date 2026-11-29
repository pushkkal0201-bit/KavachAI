$ErrorActionPreference = 'Stop'
Push-Location (Join-Path $PSScriptRoot '../p0')
try {
    python -m venv .venv
    if ($LASTEXITCODE) { throw 'Could not create the virtual environment' }
    & .venv/Scripts/python.exe -m pip install -r requirements.txt
    if ($LASTEXITCODE) { throw 'Could not install dependencies' }
    & .venv/Scripts/python.exe -m alembic upgrade head
    if ($LASTEXITCODE) { throw 'Could not migrate the database' }
} finally {
    Pop-Location
}
