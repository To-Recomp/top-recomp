# Headless run of a PSP or PS1 player (top-game.exe) on scripted input that writes the per-frame picture hash log and the .wav, for the comparison of a
# Windows build against a Linux one (sha256 of both are printed; the files are derived from the game: never commit them).
#
#   powershell -File hashlog.ps1 -Player top-game.exe -Disc <image> -WorkDir <scratch> -Frames 21000 -Tag fve [-System psp|ps1] [-PressFile FILE (FRAME:BUTTONS:HOLD per line)] [-Interpret]
#
# PSP: the hash log is the player's stdout (`--hash-log`), PS1: `--hash-log PATH`. Presses at or after -Frames are left out (a shorter run of the same route).
# Writes <WorkDir>\<Tag>.hash, <Tag>.wav, <Tag>.err and prints their sha256 and the frame count.
param(
    [Parameter(Mandatory)][string]$Player,
    [Parameter(Mandatory)][string]$Disc,
    [Parameter(Mandatory)][string]$WorkDir,
    [Parameter(Mandatory)][int]$Frames,
    [Parameter(Mandatory)][string]$Tag,
    [ValidateSet("psp", "ps1")][string]$System = "psp",
    [string]$PressFile = "",
    [switch]$Interpret
)
$ErrorActionPreference = "Stop"
New-Item -ItemType Directory -Force $WorkDir | Out-Null
$hash = Join-Path $WorkDir "$Tag.hash"; $wav = Join-Path $WorkDir "$Tag.wav"; $err = Join-Path $WorkDir "$Tag.err"
$card = Join-Path $WorkDir "$Tag.card"
Remove-Item -Recurse -Force $card -ErrorAction SilentlyContinue
$a = @("--disc", "`"$Disc`"", "--frames", "$Frames", "--wav", "`"$wav`"")
if ($System -eq "psp") { New-Item -ItemType Directory -Force $card | Out-Null; $a += @("--ms-root", "`"$card`"", "--hash-log") }
else { $a += @("--memcard-a", "`"$card.mcd`"", "--no-window", "--hash-log", "`"$hash`"") }
if ($PressFile) { foreach ($l in (Get-Content $PressFile)) { $l = $l.Trim(); if ($l -and [int]($l.Split(":")[0]) -lt $Frames) { $a += @("--press", $l) } } }
if ($Interpret) { $a += "--interpret" }
$t0 = Get-Date
if ($System -eq "psp") { $p = Start-Process $Player -ArgumentList $a -PassThru -Wait -NoNewWindow -RedirectStandardOutput $hash -RedirectStandardError $err }
else { $p = Start-Process $Player -ArgumentList $a -PassThru -Wait -NoNewWindow -RedirectStandardOutput "$err.out" -RedirectStandardError $err }
"exit code $($p.ExitCode), wall {0:N1} s" -f ((Get-Date) - $t0).TotalSeconds
if ($p.ExitCode -ne 0) { exit $p.ExitCode }
$n = (Get-Content $hash | ? { $_ -match "^\d+ [0-9a-f]+" }).Count
"frames in log: $n"
"$Tag hash sha256 $((Get-FileHash $hash -Algorithm SHA256).Hash.ToLower())"
"$Tag wav sha256 $((Get-FileHash $wav -Algorithm SHA256).Hash.ToLower())"
