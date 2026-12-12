# One-line install for Windows, nothing needed in advance. In PowerShell:
#
#   irm https://raw.githubusercontent.com/roberto-delfiore/homebrain/main/scripts/get.ps1 | iex
#
# Downloads homebrain into %USERPROFILE%\homebrain, installs Python (winget, for your user only) and Claude Code
# when they are missing, then starts the guided setup (install.py), which also adds Git for Windows for your user.
# Run it again to update in place: .env, logs and your vault are kept.
#
#   $env:HOMEBRAIN_DIR = 'D:\homebrain'   install somewhere else
#   $env:HOMEBRAIN_REF = 'v1.0'           a branch or tag instead of main
#   $env:HOMEBRAIN_ZIP = 'C:\path\src.zip'  use a zip you already downloaded (e.g. a private fork)
#   $env:HOMEBRAIN_DRY_RUN = '1'          print what it would do and change nothing
#   $env:HOMEBRAIN_LANG = 'it'            language of the messages and of the setup (default: the Windows one)
#   $env:HOMEBRAIN_YES = '1'              unattended: no question at all, install.py runs with --yes
#
# Written for Windows PowerShell 5.1, the one every Windows has. Every path is quoted: user names can have spaces.

function Install-Homebrain {
    $ErrorActionPreference = 'Stop'
    $passed = @($args)
    $yes = ($env:HOMEBRAIN_YES -eq '1') -or ($passed -contains '--yes') -or ($passed -contains '-y')
    if ($yes -and -not (($passed -contains '--yes') -or ($passed -contains '-y'))) { $passed += '--yes' }
    [Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor [Net.SecurityProtocolType]::Tls12
    $repo = if ($env:HOMEBRAIN_REPO) { $env:HOMEBRAIN_REPO } else { 'https://github.com/roberto-delfiore/homebrain' }
    $ref = if ($env:HOMEBRAIN_REF) { $env:HOMEBRAIN_REF } else { 'main' }
    $dir = if ($env:HOMEBRAIN_DIR) { $env:HOMEBRAIN_DIR } else { Join-Path $env:USERPROFILE 'homebrain' }
    $dry = $env:HOMEBRAIN_DRY_RUN -eq '1'
    # Messages in the language of Windows (or HOMEBRAIN_LANG); install.py asks again as its first step. ASCII only
    # in this file: Windows PowerShell reads a saved script without BOM in the ANSI code page.
    $sys = (Get-UICulture).TwoLetterISOLanguageName
    $it = if ($env:HOMEBRAIN_LANG) { $env:HOMEBRAIN_LANG -like 'it*' } else { $sys -eq 'it' }
    function M([string]$en, [string]$itText) { if ($it) { $itText } else { $en } }

    function Invoke-Step([string]$what, [scriptblock]$action) {
        if ($dry) { Write-Host "   would run: $what" } else { & $action }
    }

    function Test-Python([string]$exe, [string[]]$pre) {
        # A real Python 3.9 or newer prints its own path. The Microsoft Store alias (python.exe of 0 bytes in
        # WindowsApps) prints "Python was not found" and fails, so it never counts.
        $ErrorActionPreference = 'Continue'
        try {
            # No double quotes inside: Windows PowerShell 5.1 strips them when it passes arguments to a program
            $out = & $exe @pre -c 'import sys; print(sys.executable if sys.version_info[:2] >= (3, 9) else str())' 2>$null
        } catch { return $null }
        $path = "$out".Trim()
        if ($LASTEXITCODE -eq 0 -and $path -and (Test-Path -LiteralPath $path)) { return $path }
        return $null
    }

    function Find-Python {
        # Where winget puts a user install first: found without opening a new window or trusting PATH
        $installed = Get-ChildItem "$env:LOCALAPPDATA\Programs\Python\Python3*\python.exe" -ErrorAction SilentlyContinue |
            Sort-Object FullName -Descending
        foreach ($f in $installed) {
            $found = Test-Python $f.FullName @()
            if ($found) { return $found }
        }
        if (Get-Command py -ErrorAction SilentlyContinue) {
            $found = Test-Python 'py' @('-3')
            if ($found) { return $found }
        }
        if (Get-Command python -ErrorAction SilentlyContinue) {
            $found = Test-Python 'python' @()
            if ($found) { return $found }
        }
        return $null
    }

    Write-Host '== Python'
    $py = Find-Python
    if (-not $py) {
        if (-not (Get-Command winget -ErrorAction SilentlyContinue)) {
            throw (M 'Python 3.9 or newer is needed. Install it from https://www.python.org/downloads/ and run this again.' 'Serve Python 3.9 o successivo. Installalo da https://www.python.org/downloads/ e rilancia questo comando.')
        }
        Write-Host ('   ' + (M 'not found, installing Python 3.12 for your user with winget' 'non trovato, installo Python 3.12 per il tuo utente con winget'))
        Invoke-Step 'winget install -e --id Python.Python.3.12 --scope user' {
            winget install -e --id Python.Python.3.12 --scope user --silent --accept-package-agreements --accept-source-agreements
        }
        $py = Find-Python
        if (-not $py -and -not $dry) { throw (M 'Python was installed but not found. Open a new PowerShell window and run this again.' 'Python installato ma non trovato. Apri una nuova finestra di PowerShell e rilancia questo comando.') }
    }
    Write-Host "   $py"

    Write-Host '== Claude Code'
    $local = Join-Path $env:USERPROFILE '.local\bin'
    $claude = (Get-Command claude -ErrorAction SilentlyContinue) -or (Test-Path (Join-Path $local 'claude.exe'))
    if (-not $claude) {
        Write-Host ('   ' + (M 'not found, installing it with the official installer' "non trovato, lo installo con l'installer ufficiale") + ' (https://claude.ai/install.ps1)')
        Invoke-Step 'irm https://claude.ai/install.ps1 | iex' { Invoke-RestMethod https://claude.ai/install.ps1 | Invoke-Expression }
        if ($dry) { return }
        # The installer updates PATH for new windows only: use it from here, so nothing has to be run twice
        $env:Path = "$local;$env:Path"
        if ($yes) {
            # Nobody to log in: the setup checks the login (or uses CLAUDE_CODE_OAUTH_TOKEN)
            Write-Host ('   ' + (M "unattended: log in later with 'claude', or set CLAUDE_CODE_OAUTH_TOKEN" "senza domande: accedi dopo con 'claude', o imposta CLAUDE_CODE_OAUTH_TOKEN"))
        } else {
        Write-Host ''
        Write-Host ('   ' + (M 'Claude Code opens now: log in with your Claude account in the browser,' 'Ora si apre Claude Code: accedi con il tuo account Claude nel browser,'))
        Write-Host ('   ' + (M 'then type /exit to come back here and finish the setup.' "poi scrivi /exit per tornare qui e finire l'installazione."))
        Read-Host ('   ' + (M 'Press Enter to open it' 'Premi Invio per aprirlo')) | Out-Null
        & (Join-Path $local 'claude.exe')
        Write-Host ''  # claude leaves the cursor at the end of its last line
        }
    }
    Write-Host ('   ' + (M 'found' 'trovato'))

    Write-Host '== Download'
    if (Test-Path (Join-Path $dir '.git')) {
        Write-Host ("   $dir " + (M "is a git clone: update it with 'git pull' there. Using it as it is." "contiene un clone git: aggiornalo con 'git pull'. Lo uso cosi' com'e'."))
    } else {
        Write-Host "   $repo ($ref) into $dir"
        $tmp = Join-Path ([IO.Path]::GetTempPath()) ('homebrain-' + [guid]::NewGuid())
        Invoke-Step "download $repo/archive/$ref.zip and copy it into $dir" {
            New-Item -ItemType Directory -Force -Path $tmp, $dir | Out-Null
            if ($env:HOMEBRAIN_ZIP) { Copy-Item $env:HOMEBRAIN_ZIP "$tmp\src.zip" }
            else { Invoke-WebRequest "$repo/archive/$ref.zip" -OutFile "$tmp\src.zip" -UseBasicParsing }
            Expand-Archive "$tmp\src.zip" "$tmp\src" -Force
            $top = Get-ChildItem "$tmp\src" | Select-Object -First 1
            # Copying over the old files keeps what is only yours there: .env, .env.<name>, logs
            Copy-Item "$($top.FullName)\*" $dir -Recurse -Force
            Remove-Item $tmp -Recurse -Force
        }
    }

    Write-Host ('== ' + (M 'Setup' 'Installazione'))
    $env:HOMEBRAIN_LANG_DEFAULT = $sys  # the default of the language question, as Windows says it
    Invoke-Step "cd $dir; $py install.py $passed" {
        Push-Location $dir
        try { & $py -X utf8 install.py @passed } finally { Pop-Location }
    }
}

Install-Homebrain @args
