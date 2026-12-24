# Acceptance test of the windowed players on a real Windows desktop: window, input, pacing, audio, saves.
#
#   powershell -File window_test.ps1 -System sfc|gba|ps1|psp -Player top-sfc.exe -Rom <rom> -WorkDir <scratch> [-Only window,audio,save]
#
# Needs a desktop that shows windows (a signed-in user, or the sign-in screen: start it through tools/win_console.ps1 over SSH), Windows
# PowerShell 5.1 (System.Drawing, SendInput through Add-Type) and the player's ROM. The ROM is read, never copied;
# saves and pictures go to WorkDir. Only the started PIDs are signalled.
#   window  one real-time session: size, frame rate against the wall clock, CPU use, the audio device the player opened, the picture on screen (CopyFromScreen),
#           keyboard (SendInput scan codes) moving a menu cursor, resize, F11, close = exit 0, no panic
#   audio   the same script headless and in the window (--window --script --wav): identical sample streams; the audio
#           device the player opened is read from its log
#   save    a scripted window run saves, a second window run continues from the file (needs the "may save" poke on SFC); then the loaded game runs
#           30 s in real time: frame rate against the wall clock, CPU use, audio underruns
#           -BaseSave FILE: Continue from a save made by playing (GBA Japan and USA dumps: tools/gba-journey-jp.txt, -us.txt; the scripted save run is the EU dump's)
#           instead of the scripted save run, -ContinueScript NAME (default continue; continue-jp for the Japanese dump), -ContinueFrames N (default 10500; 11000 Japan)
# ps1 and psp (SDL windows of top_ps1 / top_psp, -Rom is the disc image) get the checks that make sense without scripts:
#   window, picture, real-time frame rate (a window run of 1200 frames on PSP, the interactive run on PS1), keyboard
#   changing the picture, F11, close = exit 0
# Prints PASS/FAIL per check, leaves screenshots and WAVs in WorkDir, exits 1 when a check failed.
param(
    [Parameter(Mandatory)][ValidateSet("sfc", "gba", "ps1", "psp")][string]$System,
    [Parameter(Mandatory)][string]$Player,
    [Parameter(Mandatory)][string]$Rom,
    [Parameter(Mandatory)][string]$WorkDir,
    [string[]]$Only = @("window", "audio", "save"),
    [string]$BaseSave = "",
    [string]$ContinueScript = "continue",
    [int]$ContinueFrames = 0
)
$ErrorActionPreference = "Stop"
$Only = @($Only | % { $_ -split "," })   # -File passes "window,audio" as one string
Add-Type -ReferencedAssemblies System.Drawing, System.Windows.Forms -TypeDefinition @"
using System; using System.Text; using System.Runtime.InteropServices; using System.Collections.Generic; using System.Drawing; using System.Drawing.Imaging;
public static class Wt {
  public delegate bool EnumProc(IntPtr h, IntPtr l);
  [StructLayout(LayoutKind.Sequential)] public struct RECT { public int L, T, R, B; }
  [StructLayout(LayoutKind.Sequential)] public struct POINT { public int X, Y; }
  [StructLayout(LayoutKind.Sequential)] struct KI { public ushort vk, sc; public uint fl, t; public IntPtr x; }
  [StructLayout(LayoutKind.Explicit, Size = 40)] struct IN { [FieldOffset(0)] public uint type; [FieldOffset(8)] public KI ki; }
  [DllImport("user32.dll")] static extern bool EnumWindows(EnumProc p, IntPtr l);
  [DllImport("user32.dll")] static extern uint GetWindowThreadProcessId(IntPtr h, out uint pid);
  [DllImport("user32.dll")] static extern bool IsWindowVisible(IntPtr h);
  [DllImport("user32.dll")] static extern int GetClassName(IntPtr h, StringBuilder s, int n);
  [DllImport("user32.dll")] static extern bool GetClientRect(IntPtr h, out RECT r);
  [DllImport("user32.dll")] static extern bool ClientToScreen(IntPtr h, ref POINT p);
  [DllImport("user32.dll")] static extern bool SetForegroundWindow(IntPtr h);
  [DllImport("user32.dll")] static extern bool SetWindowPos(IntPtr h, IntPtr after, int x, int y, int w, int ht, uint fl);
  [DllImport("user32.dll")] static extern bool PostMessage(IntPtr h, uint m, IntPtr w, IntPtr l);
  [DllImport("user32.dll")] static extern uint SendInput(uint n, IN[] i, int size);
  [DllImport("user32.dll")] static extern uint MapVirtualKey(uint c, uint t);
  [DllImport("user32.dll")] static extern int GetSystemMetrics(int i);
  public static IntPtr Find(int pid) {
    IntPtr found = IntPtr.Zero;
    EnumWindows((h, _) => { uint p; GetWindowThreadProcessId(h, out p); var c = new StringBuilder(128); GetClassName(h, c, 128);
      if (p == pid && IsWindowVisible(h) && c.ToString() != "ConsoleWindowClass" && found == IntPtr.Zero) found = h; return true; }, IntPtr.Zero);
    return found; }
  public static int[] Client(IntPtr h) { RECT r; GetClientRect(h, out r); var p = new POINT(); ClientToScreen(h, ref p); return new[] { p.X, p.Y, r.R - r.L, r.B - r.T }; }
  public static int[] Screen() { return new[] { GetSystemMetrics(0), GetSystemMetrics(1) }; }
  public static void Focus(IntPtr h) { SetForegroundWindow(h); }
  public static void Move(IntPtr h, int x, int y) { SetWindowPos(h, IntPtr.Zero, x, y, 0, 0, 0x15); }
  public static void Resize(IntPtr h, int w, int ht) { SetWindowPos(h, IntPtr.Zero, 0, 0, w, ht, 0x16); }
  public static void Close(IntPtr h) { PostMessage(h, 0x10, IntPtr.Zero, IntPtr.Zero); }
  public static void Key(ushort vk, int holdMs) {
    ushort sc = (ushort)MapVirtualKey(vk, 0);
    bool ext = vk == 0x25 || vk == 0x26 || vk == 0x27 || vk == 0x28;
    uint down = 0x8 | (ext ? 0x1u : 0), up = down | 0x2;
    var d = new IN[1]; d[0].type = 1; d[0].ki.vk = 0; d[0].ki.sc = sc; d[0].ki.fl = down;
    var u = new IN[1]; u[0].type = 1; u[0].ki.vk = 0; u[0].ki.sc = sc; u[0].ki.fl = up;
    SendInput(1, d, Marshal.SizeOf(typeof(IN))); System.Threading.Thread.Sleep(holdMs); SendInput(1, u, Marshal.SizeOf(typeof(IN))); }
  public static void Shot(int[] c, string path) {
    using (var bmp = new Bitmap(c[2], c[3])) { using (var g = Graphics.FromImage(bmp)) g.CopyFromScreen(c[0], c[1], 0, 0, bmp.Size); bmp.Save(path, ImageFormat.Png); } }
  static byte[] Pixels(string path, out int w, out int h) {
    using (var bmp = new Bitmap(path)) { w = bmp.Width; h = bmp.Height;
      var d = bmp.LockBits(new Rectangle(0, 0, w, h), ImageLockMode.ReadOnly, PixelFormat.Format24bppRgb);
      var b = new byte[d.Stride * h]; Marshal.Copy(d.Scan0, b, 0, b.Length); int s = d.Stride; bmp.UnlockBits(d);
      var o = new byte[w * h * 3]; for (int y = 0; y < h; y++) Array.Copy(b, y * s, o, y * w * 3, w * 3); return o; } }
  public static double Mean(string path) { int w, h; var p = Pixels(path, out w, out h); double s = 0; foreach (var v in p) s += v; return s / p.Length; }
  // vertical centre of the menu highlight and its pixel count: SFC title menu = green text, GBA language menu = grey band
  public static double[] Cursor(string path, string sys) {
    int w, h; var p = Pixels(path, out w, out h); double sy = 0; int n = 0;
    for (int y = 0; y < h; y++) for (int x = 0; x < w; x++) { int i = (y * w + x) * 3; int b = p[i], g = p[i + 1], r = p[i + 2];
      bool m = sys == "sfc" ? (g > 180 && r < 120 && b < 120) : (Math.Abs(r - g) < 4 && Math.Abs(g - b) < 4 && r > 40 && r < 90);
      if (m) { sy += y; n++; } }
    return new[] { n > 40 ? sy / n : -1, n }; }
  // the emulated picture sampled out of a window capture (integer scale, centred); returns factor, writes samples
  public static byte[] Content(string path, int nw, int nh, out int k) {
    int w, h; var p = Pixels(path, out w, out h); k = Math.Max(1, Math.Min(w / nw, h / nh));
    int ox = (w - nw * k) / 2, oy = (h - nh * k) / 2; var o = new byte[nw * nh * 3];
    for (int y = 0; y < nh; y++) for (int x = 0; x < nw; x++) Array.Copy(p, ((oy + y * k + k / 2) * w + ox + x * k + k / 2) * 3, o, (y * nw + x) * 3, 3); return o; }
  public static double Diff(byte[] a, byte[] b) { double s = 0; for (int i = 0; i < a.Length; i++) s += Math.Abs(a[i] - b[i]); return s / a.Length; }
}
"@

$cfg = @{
    sfc = @{ w = 256; h = 224; scale = 3; fps = 60.0988; ext = ".srm" }
    gba = @{ w = 240; h = 160; scale = 4; fps = 59.7275; ext = ".sav" }
}[$System]
$tools = $PSScriptRoot
New-Item -ItemType Directory -Force $WorkDir | Out-Null
$WorkDir = (Resolve-Path $WorkDir).Path
$script:failed = @()
function Check($name, [bool]$ok, $detail = "") {
    $line = "{0}  {1}{2}" -f ($(if ($ok) { "PASS" } else { "FAIL" })), $name, $(if ($detail) { ": $detail" } else { "" })
    $line
    Add-Content (Join-Path $WorkDir "result.txt") $line
    if (-not $ok) { $script:failed += $name }
}
function Sleep-Until($sec, [scriptblock]$cond) { $t = [Diagnostics.Stopwatch]::StartNew(); while ($t.Elapsed.TotalSeconds -lt $sec) { if (& $cond) { return $true }; Start-Sleep -Milliseconds 300 }; return $false }
function Start-Player($arguments, $log) {
    $a = @("`"$Rom`"") + $arguments
    $p = Start-Process $Player -ArgumentList $a -PassThru -RedirectStandardError $log -RedirectStandardOutput "$log.out"
    $null = $p.Handle  # keeps the handle, so ExitCode is known after the exit (Windows PowerShell 5.1)
    $p
}
function Stats($log) { [regex]::Matches("$(Get-Content $log -Raw)", "([\d.]+) fps, longest frame interval ([\d.]+) ms") | % { , @([double]$_.Groups[1].Value, [double]$_.Groups[2].Value) } }
function Last-Frame($log) { $m = [regex]::Matches("$(Get-Content $log -Raw)", ", frame (\d+)"); if ($m.Count) { [int]$m[$m.Count - 1].Groups[1].Value } else { 0 } }
function Hashes($out) { [regex]::Match("$out", "frames=\d+ fb_hash=\w+ audio_hash=\w+").Value }
function Sha($f) { (Get-FileHash $f -Algorithm SHA256).Hash.Substring(0, 16).ToLower() }
function Headless($arguments, $wav) {
    $old = $ErrorActionPreference; $ErrorActionPreference = "Continue"   # the players write their banner on stderr
    try { & $Player $Rom --headless --no-audio @arguments --wav $wav 2>$null | Out-String } finally { $ErrorActionPreference = $old }
}
function Cur($win, $f) { [Wt]::Focus($win); [Wt]::Shot([Wt]::Client($win), $f); [Wt]::Cursor($f, $System) }


function Test-Sdl {
    "--- window ($System, SDL)"
    $exp = @{ ps1 = @(960, 720); psp = @(960, 544) }[$System]
    $log = Join-Path $WorkDir "window.log"
    $extra = if ($System -eq "psp") { $ms = Join-Path $WorkDir "memstick"; New-Item -ItemType Directory -Force $ms | Out-Null; @("--ms-root", "`"$ms`"") } else { @("--memcard-a", "`"$(Join-Path $WorkDir 'card.mcd')`"") }
    # real time (PSP; the PS1 runner has no --window, its rate is read from the interactive run below): a window run of 1200 frames (the logos and the start of the movie) must take 1200 / 59.94 s
    if ($System -eq "psp") {
        $rt = Join-Path $WorkDir "realtime.log"
        $q = Start-Process $Player -ArgumentList (@("--disc", "`"$Rom`"") + $extra + @("--window", "--frames", "1200")) -PassThru -RedirectStandardError $rt -RedirectStandardOutput "$rt.out"
        $null = $q.Handle
        if (-not $q.WaitForExit(120000)) { Stop-Process -Id $q.Id -Force }
        $m = [regex]::Match("$(Get-Content $rt -Raw)$(Get-Content "$rt.out" -Raw)", "([\d.]+) frames per second")
        Check "frame rate is real time over 1200 frames of a window run" ($m.Success -and [double]$m.Groups[1].Value -gt 58 -and [double]$m.Groups[1].Value -lt 61) "$($m.Groups[1].Value) frames per second"
    }
    $p = Start-Process $Player -ArgumentList (@("--disc", "`"$Rom`"") + $extra) -PassThru -RedirectStandardError $log -RedirectStandardOutput "$log.out"
    $null = $p.Handle
    try {
        $win = [IntPtr]::Zero
        Sleep-Until 60 { $script:win = [Wt]::Find($p.Id); $script:win -ne [IntPtr]::Zero } | Out-Null
        $win = $script:win
        Check "the player opens a window" ($win -ne [IntPtr]::Zero)
        Start-Sleep 2
        $c = [Wt]::Client($win); $scr = [Wt]::Screen()
        Check "window opens at the default size" ($c[2] -eq $exp[0] -and $c[3] -eq $exp[1]) "$($c[2])x$($c[3]), expected $($exp[0])x$($exp[1]) (screen $($scr[0])x$($scr[1]))"
        [Wt]::Move($win, 20, 10); Start-Sleep 1; [Wt]::Focus($win)
        $cpu0 = $p.TotalProcessorTime.TotalSeconds; $t0 = Get-Date
        Start-Sleep 20
        $p.Refresh(); $cpu = ($p.TotalProcessorTime.TotalSeconds - $cpu0) / ((Get-Date) - $t0).TotalSeconds
        [Wt]::Shot([Wt]::Client($win), "$WorkDir\shot-a.png")
        Check "the window shows a picture" (([Wt]::Mean("$WorkDir\shot-a.png")) -gt 1) ("mean level {0:N1}" -f [Wt]::Mean("$WorkDir\shot-a.png"))
        Check "uses less than one core" ($cpu -lt 1.0) ("{0:N0} % of one core" -f ($cpu * 100))
        # keyboard: Enter skips the movies and logos; the picture must change, then Down moves on in the menu
        $changed = $false
        for ($i = 0; $i -lt 30 -and -not $changed; $i++) {
            [Wt]::Focus($win); [Wt]::Key(0x0D, 150); Start-Sleep -Milliseconds 700
            [Wt]::Shot([Wt]::Client($win), "$WorkDir\shot-b.png")
            $k = 0; $ka = [Wt]::Content("$WorkDir\shot-a.png", $exp[0] / 2, $exp[1] / 2, [ref]$k); $kb = [Wt]::Content("$WorkDir\shot-b.png", $exp[0] / 2, $exp[1] / 2, [ref]$k)
            if ([Wt]::Diff($ka, $kb) -gt 15) { $changed = $true }
        }
        Check "keyboard (Enter) changes the picture" $changed "after $($i) presses"
        Start-Sleep 5
        [Wt]::Key(0x28, 120); Start-Sleep -Milliseconds 500; [Wt]::Shot([Wt]::Client($win), "$WorkDir\shot-c.png")
        [Wt]::Key(0x7A, 100); Start-Sleep 2
        $win = [Wt]::Find($p.Id); $c3 = [Wt]::Client($win)
        [Wt]::Shot($c3, "$WorkDir\fullscreen.png")
        Check "F11: fullscreen" ($c3[2] -ge $scr[0] - 8 -and $c3[3] -ge $scr[1] - 8) "$($c3[2])x$($c3[3]), screen $($scr[0])x$($scr[1])"
        [Wt]::Key(0x7A, 100); Start-Sleep 2
        $win = [Wt]::Find($p.Id); $c4 = [Wt]::Client($win)
        Check "F11 again: back to the window" ($c4[2] -lt $scr[0] - 8) "$($c4[2])x$($c4[3])"
        Start-Sleep 3
        $t = Get-Date
        [Wt]::Close($win)
        $p.WaitForExit(30000) | Out-Null
        Check "closing the window exits cleanly" ($p.HasExited -and $p.ExitCode -eq 0) ("exit code {0}, {1:N1} s" -f $(if ($p.HasExited) { $p.ExitCode } else { "still running" }), ((Get-Date) - $t).TotalSeconds)
        $all = (Get-Content $log -Raw) + (Get-Content "$log.out" -Raw)
        $m = [regex]::Match($all, "window closed after (\d+) frames \(([\d.]+) s")
        if (-not $m.Success) { $m = [regex]::Match($all, "ran ([\d.]+) s, (\d+) frames"); if ($m.Success) { $fr = [double]$m.Groups[2].Value; $sec = [double]$m.Groups[1].Value } } else { $fr = [double]$m.Groups[1].Value; $sec = [double]$m.Groups[2].Value }
        if ($sec -and $System -eq "ps1") { Check "frame rate is real time over the run" (($fr / $sec) -gt 58 -and ($fr / $sec) -lt 61) ("{0:N2} frames per second over {1:N1} s (key presses, screenshots and F11 included)" -f ($fr / $sec), $sec) }
        elseif ($sec) { "info  frames per second over the interactive run (screenshots, F11 and key presses included): {0:N2} over {1:N1} s" -f ($fr / $sec), $sec }
        Check "no crash in the log" ($all -notmatch "panicked|fatal|exception|Assertion")
    }
    finally { if (-not $p.HasExited) { Stop-Process -Id $p.Id -Force } }
}
if ($System -in "ps1", "psp") {
    New-Item -ItemType Directory -Force $WorkDir | Out-Null
    $WorkDir = (Resolve-Path $WorkDir).Path
    $script:failed = @()
    Test-Sdl
    if ($script:failed.Count) { "FAILED: " + ($script:failed -join "; "); exit 1 }
    "ALL PASS"; exit 0
}

# Scripts are written by sfc_scripts.py / gba_scripts.py; the archive's Python runs them.
$py = Join-Path (Split-Path $tools) "runtime\python\python.exe"
if (-not (Test-Path $py)) { $py = (Get-Command python -ErrorAction SilentlyContinue).Source }
$scripts = Join-Path $WorkDir "scripts"
if ($py) { & $py (Join-Path $tools "${System}_scripts.py") $scripts | Out-Null }
elseif (-not (Test-Path (Join-Path $scripts "field.txt")) -and -not (Test-Path (Join-Path $scripts "newgame.txt"))) { throw "no Python here: generate the input scripts elsewhere (tools/${System}_scripts.py DIR) and put them in $scripts" }

if ($Only -contains "window") {
    "--- window"
    $log = Join-Path $WorkDir "window.log"; $sav = Join-Path $WorkDir "window$($cfg.ext)"; Remove-Item $sav -ea 0
    $p = Start-Player @("--stats", "--save", "`"$sav`"") $log
    try {
        $win = [IntPtr]::Zero
        Sleep-Until 30 { $script:win = [Wt]::Find($p.Id); $script:win -ne [IntPtr]::Zero } | Out-Null
        $win = $script:win
        Check "the player opens a window" ($win -ne [IntPtr]::Zero)
        Start-Sleep 2
        $c = [Wt]::Client($win)
        $scr = [Wt]::Screen()
        Check "window opens at native size x scale" ($c[2] -eq $cfg.w * $cfg.scale -and $c[3] -eq $cfg.h * $cfg.scale) "$($c[2])x$($c[3]) client, expected $($cfg.w * $cfg.scale)x$($cfg.h * $cfg.scale) (screen $($scr[0])x$($scr[1]))"
        [Wt]::Move($win, 40, 20); Start-Sleep 1
        [Wt]::Focus($win)
        $cpu0 = $p.TotalProcessorTime.TotalSeconds; $t0 = Get-Date
        # real time, measured against this machine's clock: the frame counter in the log at the moments its lines appear
        $sw = [Diagnostics.Stopwatch]::StartNew(); $pts = @(); $lastf = -1
        while ($sw.Elapsed.TotalSeconds -lt 30) { $f = Last-Frame $log; if ($f -ne $lastf) { $pts += , @($sw.Elapsed.TotalSeconds, $f); $lastf = $f }; Start-Sleep -Milliseconds 40 }
        $p.Refresh(); $cpu = ($p.TotalProcessorTime.TotalSeconds - $cpu0) / ((Get-Date) - $t0).TotalSeconds
        [Wt]::Shot([Wt]::Client($win), "$WorkDir\window-intro.png")
        $mean = [Wt]::Mean("$WorkDir\window-intro.png")
        $first = $pts[1]; $lastp = $pts[$pts.Count - 1]
        $rate = ($lastp[1] - $first[1]) / ($lastp[0] - $first[0])
        $st = @(Stats $log | select -Skip 2)
        $fps = $st | % { $_[0] }; $mean_fps = ($fps | Measure-Object -Average).Average
        Check "frame rate is real time ($($cfg.fps) Hz) by the wall clock" ([math]::Abs($rate / $cfg.fps - 1) -lt 0.006) ("{0:N3} frames per second over {1:N0} s (frame counter against the clock); the player's own --stats reads mean {2:N3}, min {3:N2}, max {4:N2} over {5} x 2 s, longest frame interval {6:N1} ms (nominal {7:N1})" -f $rate, ($lastp[0] - $first[0]), $mean_fps, ($fps | Measure-Object -Minimum).Minimum, ($fps | Measure-Object -Maximum).Maximum, $st.Count, (($st | % { $_[1] }) | Measure-Object -Maximum).Maximum, (1000 / $cfg.fps))
        Check "no busy loop" ($cpu -lt 0.9) ("{0:N0} % of one core over 30 s" -f ($cpu * 100))
        $text = Get-Content $log -Raw
        $dev = [regex]::Match($text, "audio: ([^\r\n]+)").Groups[1].Value
        $last = (Get-Content $log | ? { $_ -match "underrun" } | select -Last 1)
        Check "an audio device is open" ($dev -ne "") $dev
        Check "audio queue: no underrun, no dropped audio" ($last -match "underrun 0 frames, dropped 0") $last
        # a menu with a cursor: GBA language menu at once, SFC title menu after Enter through the intro
        $ok = $false
        for ($i = 0; $i -lt 40 -and -not $ok; $i++) {
            $r = Cur $win "$WorkDir\menu.png"
            if ($r[0] -ge 0 -and $r[1] -gt $(if ($System -eq "sfc") { 300 } else { 3000 })) { $ok = $true; break }
            if ($System -eq "sfc") { [Wt]::Key(0x0D, 120) }
            Start-Sleep 1
        }
        Check "a menu with a cursor is reachable by key presses" $ok
        $menuMean = [Wt]::Mean("$WorkDir\menu.png")
        Check "the window shows a picture" ($mean -gt 3 -or $menuMean -gt 3) ("mean level {0:N1} in the intro, {1:N1} at the menu" -f $mean, $menuMean)
        if ($ok) {
            $y0 = (Cur $win "$WorkDir\cursor0.png")[0]
            [Wt]::Key(0x28, 120); Start-Sleep -Milliseconds 400; $y1 = (Cur $win "$WorkDir\cursor1.png")[0]
            Check "keyboard Down moves the cursor down" ($y1 -gt $y0 + 5) "$y0 -> $y1"
            [Wt]::Key(0x26, 120); Start-Sleep -Milliseconds 400; $y2 = (Cur $win "$WorkDir\cursor2.png")[0]
            Check "keyboard Up moves the cursor back" ([math]::Abs($y2 - $y0) -lt 3) "$y1 -> $y2"
            [Wt]::Shot([Wt]::Client($win), "$WorkDir\size-a.png")
            $ka = 0; $ca = [Wt]::Content("$WorkDir\size-a.png", $cfg.w, $cfg.h, [ref]$ka)
            # resize to two native sizes (client area), picture rescaled to the integer factor, centred
            [Wt]::Resize($win, $cfg.w * 2 + 40 + 16, $cfg.h * 2 + 30 + 39); Start-Sleep 1
            [Wt]::Shot([Wt]::Client($win), "$WorkDir\size-b.png"); $c2 = [Wt]::Client($win)
            $kb = 0; $cb = [Wt]::Content("$WorkDir\size-b.png", $cfg.w, $cfg.h, [ref]$kb)
            $d = [Wt]::Diff($ca, $cb)
            Check "resize: picture rescaled to the largest integer factor, centred" ($kb -eq 2 -and $ka -eq $cfg.scale -and $d -lt 2) ("{0}x{1} -> factor {2}, mean diff {3:N2}" -f $c2[2], $c2[3], $kb, $d)
            [Wt]::Key(0x7A, 100); Start-Sleep 2
            $win = [Wt]::Find($p.Id); [Wt]::Shot([Wt]::Client($win), "$WorkDir\fullscreen.png"); $c3 = [Wt]::Client($win)
            $kc = 0; $cc = [Wt]::Content("$WorkDir\fullscreen.png", $cfg.w, $cfg.h, [ref]$kc); $d3 = [Wt]::Diff($ca, $cc)
            Check "F11: fullscreen, picture scaled to the screen" ($c3[2] -ge $scr[0] - 8 -and $c3[3] -ge $scr[1] - 8 -and $kc -eq [math]::Min([math]::Floor($scr[0] / $cfg.w), [math]::Floor($scr[1] / $cfg.h)) -and $d3 -lt 2) ("{0}x{1}, screen {2}x{3}, factor {4}, mean diff {5:N2}" -f $c3[2], $c3[3], $scr[0], $scr[1], $kc, $d3)
            [Wt]::Key(0x7A, 100); Start-Sleep 2
            $win = [Wt]::Find($p.Id); $c4 = [Wt]::Client($win)
            Check "F11 again: back to the window" ($c4[2] -lt $scr[0] - 8) "$($c4[2])x$($c4[3])"
        }
        $t = Get-Date
        [Wt]::Close($win)
        $p.WaitForExit(15000) | Out-Null
        Check "closing the window exits cleanly" ($p.HasExited -and $p.ExitCode -eq 0) ("exit code {0}, {1:N1} s" -f $(if ($p.HasExited) { $p.ExitCode } else { "still running" }), ((Get-Date) - $t).TotalSeconds)
        $all = (Get-Content $log -Raw) + (Get-Content "$log.out" -Raw)
        Check "no panic in the log" ($all -notmatch "panicked|RUST_BACKTRACE")
    }
    finally { if (-not $p.HasExited) { Stop-Process -Id $p.Id -Force } }
}

$frames = @{ sfc = 2900; gba = 2400 }[$System]
$script = @{ sfc = "sound"; gba = "newgame" }[$System]
if ($Only -contains "audio") {
    "--- audio"
    $h = Headless @("--frames", $frames, "--script", "$scripts\$script.txt") "$WorkDir\audio-headless.wav"
    $i = Headless @("--frames", $frames, "--script", "$scripts\$script.txt", "--interp") "$WorkDir\audio-interp.wav"
    Check "headless and --interp give the same samples" ((Sha "$WorkDir\audio-headless.wav") -eq (Sha "$WorkDir\audio-interp.wav") -and (Hashes $h) -eq (Hashes $i)) (Hashes $h)
    $log = "$WorkDir\audio-window.log"
    $p = Start-Player @("--window", "--script", "`"$scripts\$script.txt`"", "--frames", $frames, "--wav", "`"$WorkDir\audio-window.wav`"", "--stats") $log
    $p.WaitForExit(120000) | Out-Null
    if (-not $p.HasExited) { Stop-Process -Id $p.Id -Force }
    Check "the scripted window run exits 0" ($p.ExitCode -eq 0) "exit code $($p.ExitCode)"
    Check "the window's samples equal the headless samples" ((Sha "$WorkDir\audio-window.wav") -eq (Sha "$WorkDir\audio-headless.wav")) "window $(Sha "$WorkDir\audio-window.wav"), headless $(Sha "$WorkDir\audio-headless.wav")"
}

if ($Only -contains "save") {
    "--- save"
    $sav = "$WorkDir\save$($cfg.ext)"; Remove-Item $sav -ea 0
    if ($BaseSave) { Copy-Item $BaseSave $sav }
    else {
        if ($System -eq "sfc") { $saveArgs = @("--poke", "14990:137e:1"); $nsave = 15600 } else { $saveArgs = @(); $nsave = 35100 }
        $p = Start-Player (@("--window", "--script", "`"$scripts\save.txt`"", "--frames", $nsave, "--speed", "0", "--save", "`"$sav`"") + $saveArgs) "$WorkDir\save-window.log"
        $p.WaitForExit(600000) | Out-Null
        if (-not $p.HasExited) { Stop-Process -Id $p.Id -Force }
        Check "the scripted save run exits 0" ($p.ExitCode -eq 0) "exit code $($p.ExitCode)"
    }
    $f = Get-Item $sav -ea 0
    Check "the save file is written ($($cfg.ext), 8 KiB)" ($f -and $f.Length -eq 8192) $(if ($f) { "$($f.Length) bytes" } else { "missing" })
    $before = Sha $sav
    $ncont = if ($ContinueFrames) { $ContinueFrames } else { @{ sfc = 2000; gba = 10500 }[$System] }
    # real time: the Continue screen is on the display when the player reaches frame $ncont; a headless dump of that frame is the reference
    $ref = "$WorkDir\continue-ref"; Remove-Item $ref -Recurse -Force -ea 0
    $hc = Headless @("--frames", $ncont, "--script", "$scripts\$ContinueScript.txt", "--save", "`"$sav`"", "--dump-dir", "`"$ref`"", "--dump-every", $ncont) "$WorkDir\continue-ref.wav"
    "info  save file sha256 (first 16) $before; headless Continue run of $ncont frames: $(Hashes $hc), samples $(Sha "$WorkDir\continue-ref.wav")"
    $log = "$WorkDir\continue-window.log"
    $p = Start-Player @("--window", "--script", "`"$scripts\$ContinueScript.txt`"", "--save", "`"$sav`"", "--stats") $log
    try {
        $reached = Sleep-Until 400 { (Last-Frame $log) -ge $ncont + 20 }
        $win = [Wt]::Find($p.Id)
        [Wt]::Shot([Wt]::Client($win), "$WorkDir\continue-window.png")
        $kk = 0; $a = [Wt]::Content("$WorkDir\continue-window.png", $cfg.w, $cfg.h, [ref]$kk)
        $rp = (Get-ChildItem $ref -Filter *.png | select -First 1).FullName; $k1 = 0; $b = [Wt]::Content($rp, $cfg.w, $cfg.h, [ref]$k1)
        $d = [Wt]::Diff($a, $b)
        Check "the window shows the loaded game (picture equals the headless Continue)" ($reached -and $d -lt 1) ("mean diff {0:N2} against {1}" -f $d, (Split-Path $rp -Leaf))
        if ($reached) {
            # the loaded game (world map, then nobody presses a key) in real time: frame counter against the clock, CPU, audio queue
            $cpu0 = $p.TotalProcessorTime.TotalSeconds; $t0 = Get-Date
            $sw = [Diagnostics.Stopwatch]::StartNew(); $pts = @(); $lastf = -1
            while ($sw.Elapsed.TotalSeconds -lt 30) { $f = Last-Frame $log; if ($f -ne $lastf) { $pts += , @($sw.Elapsed.TotalSeconds, $f); $lastf = $f }; Start-Sleep -Milliseconds 40 }
            $p.Refresh(); $cpu = ($p.TotalProcessorTime.TotalSeconds - $cpu0) / ((Get-Date) - $t0).TotalSeconds
            $rate = ($pts[$pts.Count - 1][1] - $pts[1][1]) / ($pts[$pts.Count - 1][0] - $pts[1][0])
            $fps = @(Stats $log | select -Skip 2 | % { $_[0] })
            $last = (Get-Content $log | ? { $_ -match "underrun" } | select -Last 1)
            Check "loaded game: frame rate is real time by the wall clock" ([math]::Abs($rate / $cfg.fps - 1) -lt 0.006) ("{0:N3} frames per second over 30 s from frame {1} ({2:N0} % of one core); the player's --stats mean {3:N3}, min {4:N2}, max {5:N2}" -f $rate, $pts[1][1], ($cpu * 100), ($fps | Measure-Object -Average).Average, ($fps | Measure-Object -Minimum).Minimum, ($fps | Measure-Object -Maximum).Maximum)
            Check "loaded game: audio queue without underrun or dropped audio" ($last -match "underrun 0 frames, dropped 0") $last
        }
        [Wt]::Close($win); $p.WaitForExit(15000) | Out-Null
        Check "the Continue run exits 0" ($p.HasExited -and $p.ExitCode -eq 0)
    }
    finally { if (-not $p.HasExited) { Stop-Process -Id $p.Id -Force } }
    Check "loading leaves the save file untouched" ((Sha $sav) -eq $before)
}

if ($script:failed.Count) { "FAILED: " + ($script:failed -join "; "); exit 1 }
"ALL PASS"
