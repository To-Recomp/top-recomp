# Soak run of a windowed PSP player (top_psp.exe) on Windows: scripted input, optional process stalls, then the player's own sound counters.
#
#   powershell -File psp_soak.ps1 -Player top_psp.exe -Disc <image> -WorkDir <scratch> -Frames 3600 [-MashFirst 1700 -MashLast 3500 -MashStep 90 -MashButton circle]
#              [-PressFile presses.txt (one FRAME:BUTTONS:HOLD per line, e.g. the --press arguments of a recorded session; "poke FRAME:0xADDR:HEXBYTES" lines are --poke arguments)]
#              [-Stalls "12:2,24:3"] [-Label text] [-Env "PSPRT_GE_THREADS=0,PSPRT_PROFILE=1" (set for the player only)]
#              [-ShotAt "30,60"] [-CloseAt 90] [-PlayerArgs "--shot-every,600:C:\scratch\pl"]
#
# -ShotAt SECONDS: a capture of the player's window (client area, from the screen: what is shown, not what the player thinks it draws) that many seconds
# after the start, saved as <WorkDir>\<Label>-win-<SECONDS>.png. -CloseAt SECONDS: closes the window (WM_CLOSE) then; the run ends there, the exit code must be 0.
# -PlayerArgs: more player arguments, comma separated (no commas inside one).
#
# Needs a desktop that draws windows: start it through win_console.ps1 over SSH. The player runs with --window --frames N (the SDL window and the
# default audio device, WASAPI); -Stalls AT:FOR suspends the process (NtSuspendProcess) for FOR seconds AT seconds after the start, what a busy
# host does to a player. Prints the summary the player writes on stderr ("ran ...", "sound: N underruns ...", "sound device: ...", "window: ...", "game thread: ...", the video frames of the first underruns and slow frames)
# and one JSON-like line. Only the started process is touched.
param(
    [Parameter(Mandatory)][string]$Player,
    [Parameter(Mandatory)][string]$Disc,
    [Parameter(Mandatory)][string]$WorkDir,
    [Parameter(Mandatory)][int]$Frames,
    [int]$MashFirst = 0, [int]$MashLast = 0, [int]$MashStep = 90, [string]$MashButton = "circle", [int]$MashHold = 4,
    [string]$PressFile = "",
    [string]$Stalls = "",
    [string]$Label = "soak",
    [string]$Env = "",
    [ValidateSet("psp", "ps1")][string]$System = "psp",   # ps1: top_ps1.exe, a window run with --memcard-a (no stall or sound counters of its own)
    [string]$ShotAt = "", [int]$CloseAt = 0, [string]$PlayerArgs = ""
)
$ErrorActionPreference = "Stop"
Add-Type -ReferencedAssemblies System.Drawing -TypeDefinition @"
using System; using System.Text; using System.Runtime.InteropServices; using System.Drawing; using System.Drawing.Imaging;
public static class Nt {
  [DllImport("ntdll.dll")] public static extern int NtSuspendProcess(IntPtr h);
  [DllImport("ntdll.dll")] public static extern int NtResumeProcess(IntPtr h);
}
public static class Win {
  public delegate bool EnumProc(IntPtr h, IntPtr l);
  [StructLayout(LayoutKind.Sequential)] struct RECT { public int L, T, R, B; }
  [StructLayout(LayoutKind.Sequential)] struct POINT { public int X, Y; }
  [DllImport("user32.dll")] static extern bool EnumWindows(EnumProc p, IntPtr l);
  [DllImport("user32.dll")] static extern uint GetWindowThreadProcessId(IntPtr h, out uint pid);
  [DllImport("user32.dll")] static extern bool IsWindowVisible(IntPtr h);
  [DllImport("user32.dll")] static extern int GetClassName(IntPtr h, StringBuilder s, int n);
  [DllImport("user32.dll")] static extern bool GetClientRect(IntPtr h, out RECT r);
  [DllImport("user32.dll")] static extern bool ClientToScreen(IntPtr h, ref POINT p);
  [DllImport("user32.dll")] static extern bool PostMessage(IntPtr h, uint m, IntPtr w, IntPtr l);
  public static IntPtr Find(int pid) {
    IntPtr found = IntPtr.Zero;
    EnumWindows((h, _) => { uint p; GetWindowThreadProcessId(h, out p); var c = new StringBuilder(128); GetClassName(h, c, 128);
      if (p == pid && IsWindowVisible(h) && c.ToString() != "ConsoleWindowClass" && found == IntPtr.Zero) found = h; return true; }, IntPtr.Zero);
    return found; }
  public static void Close(IntPtr h) { PostMessage(h, 0x10, IntPtr.Zero, IntPtr.Zero); }
  public static string Shot(IntPtr h, string path) {
    RECT r; GetClientRect(h, out r); var p = new POINT(); ClientToScreen(h, ref p);
    using (var bmp = new Bitmap(r.R - r.L, r.B - r.T)) { using (var g = Graphics.FromImage(bmp)) g.CopyFromScreen(p.X, p.Y, 0, 0, bmp.Size); bmp.Save(path, ImageFormat.Png); }
    return (r.R - r.L) + "x" + (r.B - r.T); }
}
"@
New-Item -ItemType Directory -Force $WorkDir | Out-Null
$ms = Join-Path $WorkDir "memstick"; New-Item -ItemType Directory -Force $ms | Out-Null
$log = Join-Path $WorkDir "$Label.err"
if ($System -eq "ps1") { $args1 = @("--disc", "`"$Disc`"", "--memcard-a", "`"$(Join-Path $WorkDir "card.mcd")`"", "--frames", "$Frames", "--title", "ps1-soak") }
else { $args1 = @("--disc", "`"$Disc`"", "--ms-root", "`"$ms`"", "--window", "--frames", "$Frames", "--title", "psp-soak") }
if ($MashLast -gt 0) { for ($f = $MashFirst; $f -le $MashLast; $f += $MashStep) { $args1 += @("--press", "${f}:${MashButton}:${MashHold}") } }
if ($PressFile) { foreach ($l in (Get-Content $PressFile)) { $l = $l.Trim(); if ($l -match '^poke\s+(\S+)$') { $args1 += @("--poke", $Matches[1]) } elseif ($l) { $args1 += @("--press", $l) } } }
foreach ($a in ($PlayerArgs -split "," | ? { $_ })) { $args1 += $a }
foreach ($kv in ($Env -split "," | ? { $_ })) { $k, $v = $kv -split "=", 2; Set-Item "Env:$k" $v }
$p = Start-Process $Player -ArgumentList $args1 -PassThru -RedirectStandardError $log -RedirectStandardOutput "$log.out"
$null = $p.Handle
$t0 = Get-Date
try {
    foreach ($s in ($Stalls -split "," | ? { $_ })) {
        $at, $for = $s -split ":"
        $wait = [double]$at - ((Get-Date) - $t0).TotalSeconds
        if ($wait -gt 0) { Start-Sleep -Milliseconds ([int]($wait * 1000)) }
        if ($p.HasExited) { break }
        $null = [Nt]::NtSuspendProcess($p.Handle)
        Start-Sleep -Milliseconds ([int]([double]$for * 1000))
        $null = [Nt]::NtResumeProcess($p.Handle)
    }
    $limit = [int]($Frames / 59.94 * 3 + 120)
    $shots = New-Object System.Collections.Generic.List[double]
    foreach ($s in ($ShotAt -split "," | ? { $_ })) { $shots.Add([double]$s) }
    $closed = $false
    # one sample of the CPU clock (MHz, Win32_Processor) per second while the player runs: what the power management does to the cores
    $mhz = New-Object System.Collections.Generic.List[double]
    while (-not $p.WaitForExit(1000)) {
        $mhz.Add([double](Get-CimInstance Win32_Processor | select -First 1).CurrentClockSpeed)
        $el = ((Get-Date) - $t0).TotalSeconds
        while ($shots.Count -and $el -ge $shots[0]) {
            $w = [Win]::Find($p.Id)
            if ($w -ne [IntPtr]::Zero) { $f = Join-Path $WorkDir ("{0}-win-{1}.png" -f $Label, $shots[0]); "window capture $f {0} at {1:N1} s" -f [Win]::Shot($w, $f), $el } else { "no window to capture at {0:N1} s" -f $el }
            $shots.RemoveAt(0)
        }
        if ($CloseAt -and -not $closed -and $el -ge $CloseAt) { $w = [Win]::Find($p.Id); if ($w -ne [IntPtr]::Zero) { [Win]::Close($w); $closed = $true; "window closed (WM_CLOSE) at {0:N1} s" -f $el } }
        if (((Get-Date) - $t0).TotalSeconds -gt $limit) { "FAIL: still running after $limit s"; Stop-Process -Id $p.Id -Force; exit 1 }
    }
}
finally { if (-not $p.HasExited) { Stop-Process -Id $p.Id -Force } }
$wall = ((Get-Date) - $t0).TotalSeconds
"exit code $($p.ExitCode), wall {0:N1} s" -f $wall
"cpu: {0:N0} % of one core ({1:N1} s of processor time; user {2:N1} s)" -f (100 * $p.TotalProcessorTime.TotalSeconds / $wall), $p.TotalProcessorTime.TotalSeconds, $p.UserProcessorTime.TotalSeconds
if ($mhz.Count) { $m = $mhz | sort; "cpu clock: median {0:N0} MHz, lowest {1:N0}, highest {2:N0}; {3} of {4} samples below 2000 MHz" -f $m[[int]($m.Count / 2)], $m[0], $m[-1], @($m | ? { $_ -lt 2000 }).Count, $m.Count }
Get-Content $log | ? { $_ -match "^(ran |sound|window:|game thread:|slow game thread|window closed|stopped after)" }
exit $p.ExitCode
