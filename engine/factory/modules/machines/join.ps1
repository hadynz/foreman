& {
    $ErrorActionPreference = 'Stop'
    $report = @{ token = '{token}' }
    $endpoint = '{origin}/join/report'
    $problem = 'setup'
    try {
        # Keep the original identity, even if UAC asks for another account's credentials.
        $user = $env:USERNAME
        if ($user -cnotmatch '^[a-zA-Z_][a-zA-Z0-9._-]{0,63}$') {
            $problem = 'account'
            throw 'Use a local Windows account with a simple sign-in name, or use manual setup.'
        }
        # whoami includes the Administrators SID even in a filtered (unelevated) token.
        $admin = [bool](& "$env:SystemRoot\System32\whoami.exe" /groups /fo csv /nh |
            Select-String -SimpleMatch '"S-1-5-32-544"')
        $addKey = {
            param($file)
            $line = '{line}'
            New-Item -ItemType Directory -Force -Path (Split-Path $file) | Out-Null
            if (!(Test-Path -LiteralPath $file) -or
                !(Select-String -LiteralPath $file -SimpleMatch -CaseSensitive -Pattern $line -Quiet)) {
                Add-Content -LiteralPath $file -Value ("`r`n" + $line) -Encoding ascii
            }
        }
        # Only system files are touched with elevated privileges. Never run a user-writable temp file.
        $setup = {
            $ErrorActionPreference = 'Stop'
            if (!(Get-Service sshd -ErrorAction SilentlyContinue)) {
                try {
                    $result = Add-WindowsCapability -Online -Name OpenSSH.Server~~~~0.0.1.0
                    if ($result.RestartNeeded) { exit 12 }
                    Get-Service sshd | Out-Null
                } catch { exit 11 }
            }
            Set-Service -Name sshd -StartupType Automatic
            Start-Service sshd
            $rule = 'OpenSSH-Server-In-TCP'
            if (Get-NetFirewallRule -Name $rule -ErrorAction SilentlyContinue) {
                Enable-NetFirewallRule -Name $rule
            } else {
                New-NetFirewallRule -Name $rule -DisplayName 'OpenSSH Server (sshd)' -Enabled True `
                    -Direction Inbound -Protocol TCP -Action Allow -LocalPort 22 | Out-Null
            }
            if ($admin) {
                $file = Join-Path $env:ProgramData 'ssh\administrators_authorized_keys'
                & $addKey $file
                & "$env:SystemRoot\System32\icacls.exe" $file /inheritance:r /grant:r '*S-1-5-32-544:F' '*S-1-5-18:F' | Out-Null
                if ($LASTEXITCODE) { exit 13 }
            }
            exit 0
        }
        $source = '$admin = $' + $admin.ToString() + '; $addKey = {' + $addKey.ToString() + "}`n" + $setup.ToString()
        $data = [Convert]::ToBase64String([Text.Encoding]::Unicode.GetBytes($source))
        Write-Host 'Approve the administrator prompt to set up OpenSSH Server.'
        $ps = "$env:SystemRoot\System32\WindowsPowerShell\v1.0\powershell.exe"
        $process = Start-Process -FilePath $ps -Verb RunAs -Wait -PassThru -ArgumentList "-NoProfile -EncodedCommand $data"
        if ($process.ExitCode -eq 11) {
            $problem = 'install'
            throw 'Install OpenSSH Server via Windows Update or approved offline Features on Demand media, then retry.'
        }
        if ($process.ExitCode -eq 12) {
            $problem = 'restart'
            throw 'Restart Windows to finish installing OpenSSH Server, then get a new command.'
        }
        if ($process.ExitCode -ne 0) { throw 'Check the SSH service, firewall and administrator rights.' }
        if (!$admin) { & $addKey (Join-Path $env:USERPROFILE '.ssh\authorized_keys') }
        $key = Get-Content -LiteralPath "$env:ProgramData\ssh\ssh_host_ed25519_key.pub" -First 1
        $report.host_key = ($key -split '\s+')[0..1] -join ' '
        $report.name = $env:COMPUTERNAME
        $report.user = $user
        $ips = @(Get-NetIPAddress -AddressState Preferred | Where-Object {
            !$_.SkipAsSource -and $_.IPAddress -notmatch '^(127\.|169\.254\.|fe80:|::1$)'
        } | Select-Object -ExpandProperty IPAddress)
        # Prefer the interface used to reach the Console. A proxy may see a different address.
        try {
            $uri = [uri]$endpoint
            $socket = New-Object Net.Sockets.UdpClient
            try {
                $socket.Connect($uri.Host, $uri.Port)
                $ips = @($socket.Client.LocalEndPoint.Address.IPAddressToString) + $ips
            } finally { $socket.Dispose() }
        } catch { }
        $report.addresses = @($ips | Select-Object -Unique | Select-Object -First 16)
    } catch {
        Write-Warning $_.Exception.Message
        $report = @{ token = $report.token; error = $problem }
    }
    try {
        $json = [Text.Encoding]::UTF8.GetBytes(($report | ConvertTo-Json -Compress))
        Invoke-RestMethod $endpoint -Method Post -ContentType 'application/json' -Body $json -MaximumRedirection 0 | Out-Null
        Write-Host 'See Machines in the Console for the result.'
    } catch {
        Write-Warning 'Could not report to Foreman. Get a fresh command or choose manual setup in Machines.'
    }
}
