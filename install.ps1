# TransportFanatic installer for Windows.
#
#   irm https://raw.githubusercontent.com/PastFumbler/TransportFanatic/main/install.ps1 | iex
#
# Puts the program in %LOCALAPPDATA%\TransportFanatic\app with its own private
# Python packages, opens the settings window, and starts the wallpaper.
# Nothing needs administrator rights. Run it again any time to update.

function Install-TransportFanatic {
    $ErrorActionPreference = 'Stop'
    $repo = 'PastFumbler/TransportFanatic'
    $raw = "https://raw.githubusercontent.com/$repo/main"
    $app = Join-Path $env:LOCALAPPDATA 'TransportFanatic\app'
    $script = Join-Path $app 'transport_fanatic.py'

    function Test-Python($exe) {
        try {
            $ok = & $exe -c "import sys; print(sys.version_info >= (3, 9))" 2>$null
            return ($ok -eq 'True')
        } catch { return $false }
    }

    function Find-Python {
        $found = @()
        foreach ($name in 'python', 'python3') {
            $command = Get-Command $name -ErrorAction SilentlyContinue
            # Python from the Microsoft Store is skipped: Windows hides the folders it
            # creates, so the private package folder below would not be found again.
            if ($command -and $command.Source -notlike '*\WindowsApps\*') { $found += $command.Source }
        }
        $found += Get-ChildItem "$env:LOCALAPPDATA\Programs\Python\Python3*\python.exe" -ErrorAction SilentlyContinue |
            Sort-Object FullName -Descending | ForEach-Object { $_.FullName }
        foreach ($exe in $found) { if (Test-Python $exe) { return $exe } }
        return $null
    }

    Write-Host ''
    Write-Host 'Installing TransportFanatic...' -ForegroundColor Cyan
    $python = Find-Python
    if (-not $python -and (Get-Command winget -ErrorAction SilentlyContinue)) {
        Write-Host 'Python is not installed yet. Installing it (about a minute)...'
        winget install -e --id Python.Python.3.12 --scope user --accept-source-agreements --accept-package-agreements | Out-Null
        $python = Find-Python
    }
    if (-not $python) {
        Write-Host 'Python 3 is needed. Install it from https://www.python.org/downloads/ and run this again.' -ForegroundColor Yellow
        return
    }

    New-Item -ItemType Directory -Force $app | Out-Null
    $local = $env:TRANSPORTFANATIC_SOURCE
    if (-not $local -and $PSScriptRoot -and (Test-Path (Join-Path $PSScriptRoot 'transport_fanatic.py'))) {
        $local = $PSScriptRoot
    }
    $venvPython = Join-Path $app 'venv\Scripts\python.exe'
    if (Test-Path $venvPython) {  # updating: stop the old copy before replacing it
        try { & $venvPython $script --stop | Out-Null } catch { }
    }
    if ($local) {
        Copy-Item (Join-Path $local 'transport_fanatic.py') $script -Force
    } else {
        [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
        Invoke-WebRequest "$raw/transport_fanatic.py" -OutFile $script -UseBasicParsing
    }

    if (-not (Test-Path $venvPython)) {
        & $python -m venv (Join-Path $app 'venv')
    }
    if (-not (Test-Path $venvPython)) {
        throw 'Python could not create its private folder. Install Python from https://www.python.org/downloads/ and run this again.'
    }
    & $venvPython -m pip install --quiet --disable-pip-version-check --upgrade pillow websockets
    if ($LASTEXITCODE -ne 0) { throw 'The Python packages could not be installed.' }

    # Two easy ways back to the settings: a Start Menu entry, and a short command.
    # Neither is needed for the wallpaper itself, so a failure here only warns.
    $ways = @()
    try {
        $windowless = Join-Path $app 'venv\Scripts\pythonw.exe'
        $entry = Join-Path ([Environment]::GetFolderPath('Programs')) 'TransportFanatic settings.lnk'
        $link = (New-Object -ComObject WScript.Shell).CreateShortcut($entry)
        $link.TargetPath = $windowless
        $link.Arguments = "`"$script`" --settings"
        $link.WorkingDirectory = $app
        $link.Description = 'Choose the place, radius and update rates of the TransportFanatic wallpaper'
        $link.Save()
        $ways += 'open the Start Menu and type TransportFanatic'
    } catch {
        Write-Host "(The Start Menu entry could not be created: $_)" -ForegroundColor Yellow
    }
    try {
        # The command file names the folder through %LOCALAPPDATA%, so it holds plain
        # letters only whatever the user's name is, and no brackets for cmd to trip on.
        $commands = Join-Path $env:LOCALAPPDATA 'Microsoft\WindowsApps'
        if (Test-Path $commands) {
            $lines = '@echo off',
                     'set "TF=%LOCALAPPDATA%\TransportFanatic\app"',
                     'if "%~1"=="" goto settings',
                     '"%TF%\venv\Scripts\python.exe" "%TF%\transport_fanatic.py" %*',
                     'exit /b %errorlevel%',
                     ':settings',
                     'start "" "%TF%\venv\Scripts\pythonw.exe" "%TF%\transport_fanatic.py" --settings'
            Set-Content (Join-Path $commands 'transportfanatic.cmd') $lines -Encoding ascii
            $ways += 'type  transportfanatic  in a new PowerShell window'
        }
    } catch {
        Write-Host "(The transportfanatic command could not be created: $_)" -ForegroundColor Yellow
    }
    if (-not $ways) { $ways = @("run:  & `"$venvPython`" `"$script`" --settings") }

    Write-Host 'Installed.' -ForegroundColor Green
    if ($env:TRANSPORTFANATIC_NO_SETUP) { return }

    Write-Host 'Opening the settings window: choose your place, then press "Save and start".'
    & $venvPython $script --autostart on | Out-Null
    & $venvPython $script --settings
    Write-Host ''
    Write-Host ('To change settings later: ' + ($ways -join ', or ') + '.') -ForegroundColor Cyan
}

Install-TransportFanatic
