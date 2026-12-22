# Runs a PowerShell script on the physical console of this Windows machine, whoever is (or is not) signed in.
#
#   powershell -File win_console.ps1 -Script tools\window_test.ps1 [-ScriptArgs ...] [-TimeoutS 900] [-Desktop default|winlogon]
#
# Window tests need a desktop that draws windows. Over SSH there is only session 0, which shows nothing, and a scheduled
# task "run only when the user is logged on" needs someone signed in. This wrapper (needs an administrator) registers a
# one-shot task as SYSTEM, which starts the script in the console session with winlogon.exe's token (what `psexec -s -i`
# does); on the default desktop with a user signed in, or on the Winlogon desktop (the sign-in screen is then covered by
# the test windows) when nobody is. The task is removed at the end; output goes back to this console and the exit status
# is the script's. Nothing else on the machine is changed.
param(
    [Parameter(Mandatory)][string]$Script,
    [string[]]$ScriptArgs = @(),
    [int]$TimeoutS = 900,
    [ValidateSet("default", "winlogon")][string]$Desktop = "",
    [string]$InnerLog, [string]$InnerDone, [string]$InnerArgs   # internal: set when running as SYSTEM (InnerArgs: the script arguments, base64 of the command line)
)
$ErrorActionPreference = "Stop"

if ($InnerLog) {
    Add-Type -TypeDefinition @"
using System; using System.Runtime.InteropServices;
public static class SR {
  [StructLayout(LayoutKind.Sequential, CharSet=CharSet.Unicode)] public struct SI { public int cb; public string r, d, t; public int x,y,xs,ys,xc,yc,fa,fl; public short sw, cbr; public IntPtr rr, si, so, se; }
  [StructLayout(LayoutKind.Sequential)] public struct PI { public IntPtr hp, ht; public int pid, tid; }
  [DllImport("advapi32.dll", SetLastError=true)] static extern bool OpenProcessToken(IntPtr p, uint a, out IntPtr t);
  [DllImport("advapi32.dll", SetLastError=true)] static extern bool DuplicateTokenEx(IntPtr t, uint a, IntPtr sa, int il, int tt, out IntPtr n);
  [DllImport("advapi32.dll", SetLastError=true, CharSet=CharSet.Unicode)] static extern bool CreateProcessAsUser(IntPtr t, string app, string cmd, IntPtr pa, IntPtr ta, bool inh, uint fl, IntPtr env, string cwd, ref SI si, out PI pi);
  [DllImport("kernel32.dll")] static extern IntPtr OpenProcess(uint a, bool i, int pid);
  [DllImport("kernel32.dll")] static extern uint WaitForSingleObject(IntPtr h, uint ms);
  [DllImport("kernel32.dll")] static extern bool GetExitCodeProcess(IntPtr h, out uint c);
  public static int Run(int winlogonPid, string cmd, string desktop) {
    IntPtr tok, dup; IntPtr p = OpenProcess(0x1000 | 0x0400, false, winlogonPid);
    if (!OpenProcessToken(p, 0x2 | 0x8 | 0x1 | 0x20 | 0x80 | 0x100, out tok)) throw new Exception("OpenProcessToken " + Marshal.GetLastWin32Error());
    if (!DuplicateTokenEx(tok, 0x2000000, IntPtr.Zero, 2, 1, out dup)) throw new Exception("DuplicateTokenEx " + Marshal.GetLastWin32Error());
    var si = new SI(); si.cb = Marshal.SizeOf(si); si.d = "winsta0\\" + desktop; PI pi;
    if (!CreateProcessAsUser(dup, null, cmd, IntPtr.Zero, IntPtr.Zero, false, 0x10, IntPtr.Zero, null, ref si, out pi)) throw new Exception("CreateProcessAsUser " + Marshal.GetLastWin32Error());
    WaitForSingleObject(pi.hp, 0xFFFFFFFF); uint c; GetExitCodeProcess(pi.hp, out c); return (int)c; }
}
"@
    $wl = (Get-Process winlogon | ? { $_.SessionId -ne 0 } | select -First 1)
    if (-not $wl) { Set-Content $InnerDone "exit=97 no console session"; exit 97 }
    $ps = "$env:SystemRoot\System32\WindowsPowerShell\v1.0\powershell.exe"
    $args1 = if ($InnerArgs) { [Text.Encoding]::UTF8.GetString([Convert]::FromBase64String($InnerArgs)) } else { "" }
    $inner = "$env:SystemRoot\System32\cmd.exe /c `"`"$ps`" -NoProfile -ExecutionPolicy Bypass -File `"$Script`" $args1 > `"$InnerLog`" 2>&1`""
    $rc = [SR]::Run($wl.Id, $inner, $Desktop)
    Set-Content $InnerDone "exit=$rc"
    exit 0
}

if (-not $Desktop) {
    $signedIn = @(Get-Process -Name explorer -ErrorAction SilentlyContinue | ? { $_.SessionId -ne 0 }).Count -gt 0
    $Desktop = if ($signedIn) { "default" } else { "winlogon" }
}
$Script = (Resolve-Path $Script).Path
$id = [guid]::NewGuid().ToString("N").Substring(0, 8)
$log = Join-Path $env:TEMP "win_console-$id.log"; $done = Join-Path $env:TEMP "win_console-$id.done"
$name = "TopWinConsole-$id"
$self = $MyInvocation.MyCommand.Path
$argLine = "-NoProfile -ExecutionPolicy Bypass -File `"$self`" -Script `"$Script`" -InnerLog `"$log`" -InnerDone `"$done`" -Desktop $Desktop"
$line = ($ScriptArgs | % { if ($_ -match "^-") { $_ } else { '"' + $_ + '"' } }) -join " "
if ($line) { $argLine += " -InnerArgs " + [Convert]::ToBase64String([Text.Encoding]::UTF8.GetBytes($line)) }
$action = New-ScheduledTaskAction -Execute "powershell.exe" -Argument $argLine
$principal = New-ScheduledTaskPrincipal -UserId "SYSTEM" -LogonType ServiceAccount -RunLevel Highest
Register-ScheduledTask -TaskName $name -Action $action -Principal $principal | Out-Null
$shown = 0; $rc = 1
try {
    Start-ScheduledTask -TaskName $name
    $t = [Diagnostics.Stopwatch]::StartNew()
    while ($true) {
        if (Test-Path $log) {
            $lines = @(Get-Content $log -ErrorAction SilentlyContinue)
            if ($lines.Count -gt $shown) { $lines[$shown..($lines.Count - 1)]; $shown = $lines.Count }
        }
        if (Test-Path $done) { break }
        if ($t.Elapsed.TotalSeconds -gt $TimeoutS) { "win_console: timeout after $TimeoutS s"; break }
        Start-Sleep -Milliseconds 500
    }
    if (Test-Path $done) {
        Start-Sleep -Milliseconds 300
        $lines = @(Get-Content $log -ErrorAction SilentlyContinue); if ($lines.Count -gt $shown) { $lines[$shown..($lines.Count - 1)] }
        $rc = [int]((Get-Content $done) -replace "exit=(-?\d+).*", '$1')
    }
}
finally {
    Stop-ScheduledTask -TaskName $name -ErrorAction SilentlyContinue
    Unregister-ScheduledTask -TaskName $name -Confirm:$false
    Remove-Item $log, $done -ErrorAction SilentlyContinue
}
exit $rc
