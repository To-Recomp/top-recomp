# One scripted run of the PlayStation player (top-game.exe) on Windows, in its window or headless, with the numbers a Windows check needs:
# wall time, frames per second, CPU time of the player process, the .wav of the sound it produced, the per-frame hash log (headless) and the memory card.
#
#   powershell -File ps1_window.ps1 -Player top-game.exe -Disc <image.cue> -Session <file> -WorkDir <scratch> -Tag <name> -Frames 22000
#                                   [-Card <scratch card to start from>] [-Headless] [-Interpret]
#
# -Session is a session file of tools/ps1_session.py (expanded by it into --press / --poke arguments; needs Python: the release archive's
# runtime\python, else python on PATH). The run goes in the window (real time, sound through the default audio device, the SDL window needs a
# desktop: start this through tools/win_console.ps1 over SSH) unless -Headless, which runs as fast as it can and writes <Tag>.hash.
# In the window the SDL thread feeds the pad from the keyboard and overwrites what --press sets (the runner's own comment: "a window feeds the
# pad itself"), so scripted presses are lost at random there. -Keyboard therefore leaves --press out and sends each press of the session as a real
# key press (SendInput, scan codes; Z cross, X circle, A square, S triangle, Q/W L1/R1, E/R L2/R2, Enter start, arrows) at its frame's time
# on the wall clock counted from the window's appearance (60 frames per second): good to a few tens of frames, which the menus' waits tolerate.
# --poke and --shot-at stay arguments of the player (they run in the frame loop). Keys go to the foreground window: start it through win_console.ps1.
# -Card is copied to <WorkDir>\<Tag>.mcd first (a scratch card; the player writes it). Writes <Tag>.wav, <Tag>.out/.err, <Tag>.mcd and prints
# wall seconds, frames per second, CPU seconds, CPU as a share of one core, and sha256 of the .wav, the hash log and the card.
# Everything it writes is derived from the game: never commit it. Only the started player is waited for or signalled.
param(
    [Parameter(Mandatory)][string]$Player,
    [Parameter(Mandatory)][string]$Disc,
    [Parameter(Mandatory)][string]$Session,
    [Parameter(Mandatory)][string]$WorkDir,
    [Parameter(Mandatory)][string]$Tag,
    [Parameter(Mandatory)][int]$Frames,
    [string]$Card = "",
    [switch]$Headless,
    [switch]$Keyboard,
    [switch]$Interpret
)
$ErrorActionPreference = "Stop"
New-Item -ItemType Directory -Force $WorkDir | Out-Null
$WorkDir = (Resolve-Path $WorkDir).Path
$tools = Split-Path -Parent $MyInvocation.MyCommand.Path
$py = Join-Path (Split-Path $tools) "runtime\python\python.exe"
if (-not (Test-Path $py)) { $py = (Get-Command python).Source }
$expanded = (& $py (Join-Path $tools "ps1_session.py") args $Session) -join " "
if ($LASTEXITCODE -ne 0) { throw "ps1_session.py args failed: $expanded" }
$sessionArgs = ($expanded -replace [regex]::Escape("{out}"), ($WorkDir -replace "\\", "/")) -split " " | ? { $_ }
$wav = Join-Path $WorkDir "$Tag.wav"; $hash = Join-Path $WorkDir "$Tag.hash"; $mcd = Join-Path $WorkDir "$Tag.mcd"
$out = Join-Path $WorkDir "$Tag.out"; $err = Join-Path $WorkDir "$Tag.err"
if ($Card) { Copy-Item -Force $Card $mcd } else { Remove-Item -Force $mcd -ErrorAction SilentlyContinue }
$a = @("--disc", "`"$Disc`"", "--frames", "$Frames", "--wav", "`"$wav`"", "--memcard-a", "`"$mcd`"")
if ($Headless) { $a += @("--no-window", "--hash-log", "`"$hash`"") }
if ($Interpret) { $a += "--interpret" }
$presses = @()
if ($Keyboard -and -not $Headless) {
    for ($i = 0; $i -lt $sessionArgs.Count; $i++) { if ($sessionArgs[$i] -eq "--press") { $f, $b, $h = $sessionArgs[$i + 1] -split ":"; $presses += [pscustomobject]@{ Frame = [int]$f; Buttons = $b -split "\+"; Hold = [int]$h }; $i++ } else { $a += $sessionArgs[$i] } }
    $presses = $presses | Sort-Object Frame
} else { $a += $sessionArgs }
$t0 = Get-Date
$p = Start-Process $Player -ArgumentList $a -PassThru -NoNewWindow -RedirectStandardOutput $out -RedirectStandardError $err
$null = $p.Handle   # keeps the handle so that ExitCode and TotalProcessorTime can be read after the exit
if ($presses) {
    Add-Type -TypeDefinition @"
using System; using System.Text; using System.Runtime.InteropServices;
public static class Pk {
  public delegate bool EnumProc(IntPtr h, IntPtr l);
  [StructLayout(LayoutKind.Sequential)] struct KI { public ushort vk, sc; public uint fl, t; public IntPtr x; }
  [StructLayout(LayoutKind.Explicit, Size = 40)] struct IN { [FieldOffset(0)] public uint type; [FieldOffset(8)] public KI ki; }
  [DllImport("user32.dll")] static extern bool EnumWindows(EnumProc p, IntPtr l);
  [DllImport("user32.dll")] static extern uint GetWindowThreadProcessId(IntPtr h, out uint pid);
  [DllImport("user32.dll")] static extern bool IsWindowVisible(IntPtr h);
  [DllImport("user32.dll")] static extern bool SetForegroundWindow(IntPtr h);
  [DllImport("user32.dll")] static extern IntPtr GetForegroundWindow();
  [DllImport("user32.dll")] static extern uint SendInput(uint n, IN[] i, int size);
  [DllImport("user32.dll")] static extern uint MapVirtualKey(uint c, uint t);
  public static IntPtr Find(int pid) { IntPtr found = IntPtr.Zero;
    EnumWindows((h, _) => { uint q; GetWindowThreadProcessId(h, out q); if (q == pid && IsWindowVisible(h) && found == IntPtr.Zero) found = h; return true; }, IntPtr.Zero);
    return found; }
  public static void Focus(IntPtr h) { SetForegroundWindow(h); }
  public static bool Front(IntPtr h) { return GetForegroundWindow() == h; }
  public static void Key(ushort vk, bool down) {
    ushort sc = (ushort)MapVirtualKey(vk, 0); bool ext = vk >= 0x25 && vk <= 0x28;
    uint fl = 0x8 | (ext ? 0x1u : 0) | (down ? 0u : 0x2u);
    var i = new IN[1]; i[0].type = 1; i[0].ki.sc = sc; i[0].ki.fl = fl; SendInput(1, i, Marshal.SizeOf(typeof(IN))); }
}
"@
    $vk = @{ up = 0x26; down = 0x28; left = 0x25; right = 0x27; cross = 0x5A; circle = 0x58; square = 0x41; triangle = 0x53; l1 = 0x51; r1 = 0x57; l2 = 0x45; r2 = 0x52; start = 0x0D; select = 0xA1 }
    $win = [IntPtr]::Zero
    while ($win -eq [IntPtr]::Zero -and -not $p.HasExited) { Start-Sleep -Milliseconds 100; $win = [Pk]::Find($p.Id) }
    [Pk]::Focus($win); Start-Sleep -Seconds 1
    $unfocused = 0
    $clock = [Diagnostics.Stopwatch]::StartNew()
    foreach ($e in $presses) {
        while ($clock.Elapsed.TotalSeconds -lt $e.Frame / 60.0 -and -not $p.HasExited) { Start-Sleep -Milliseconds 5 }
        if ($p.HasExited) { break }
        if (-not [Pk]::Front($win)) { $unfocused++; [Pk]::Focus($win) }
        foreach ($b in $e.Buttons) { [Pk]::Key([uint16]$vk[$b], $true) }
        Start-Sleep -Milliseconds ([Math]::Max(30, [int]($e.Hold * 1000 / 60)))
        foreach ($b in $e.Buttons) { [Pk]::Key([uint16]$vk[$b], $false) }
    }
}
$p.WaitForExit()
if ($presses) { "key presses sent: $($presses.Count), sent while the window was not in front: $unfocused" }
$wall = ((Get-Date) - $t0).TotalSeconds
$cpu = $p.TotalProcessorTime.TotalSeconds
"exit code {0}, wall {1:N1} s, {2:N2} frames per second, CPU {3:N1} s ({4:N0} % of one core)" -f $p.ExitCode, $wall, ($Frames / $wall), $cpu, (100 * $cpu / $wall)
if ($p.ExitCode -ne 0) { exit $p.ExitCode }
"$Tag wav sha256 $((Get-FileHash $wav -Algorithm SHA256).Hash.ToLower()) ($((Get-Item $wav).Length) bytes)"
if ($Headless) { "$Tag hash sha256 $((Get-FileHash $hash -Algorithm SHA256).Hash.ToLower()) ($((Get-Content $hash).Count) frames)" }
"$Tag card sha256 $((Get-FileHash $mcd -Algorithm SHA256).Hash.ToLower())"
