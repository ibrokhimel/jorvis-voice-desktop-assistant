# Smoke test for the island's input paths: injects a held hotkey and clicks on the pill,
# then prints which ptt events reached the backend (logs/session-*.jsonl) plus renderer errors.
param([string]$Key = 'F8', [int]$HoldMs = 1500)

Add-Type @'
using System; using System.Runtime.InteropServices;
public static class Inp {
  [DllImport("user32.dll")] public static extern void keybd_event(byte vk, byte scan, uint flags, UIntPtr extra);
  [DllImport("user32.dll")] public static extern bool SetCursorPos(int x, int y);
  [DllImport("user32.dll")] public static extern void mouse_event(uint f, uint dx, uint dy, uint d, UIntPtr e);
}
'@
$vk = @{ F8 = 0x77; F9 = 0x78; Space = 0x20; Ctrl = 0x11 }
$root = Split-Path $PSScriptRoot -Parent | Split-Path -Parent
$log = Get-ChildItem "$root\logs\session-*.jsonl" | Sort-Object LastWriteTime | Select-Object -Last 1
$before = (Get-Content $log.FullName).Count

function Press([byte]$k) { [Inp]::keybd_event($k, 0, 0, [UIntPtr]::Zero) }
function Release([byte]$k) { [Inp]::keybd_event($k, 0, 2, [UIntPtr]::Zero) }

Write-Host "1) hold $Key for $HoldMs ms"
if ($Key -eq 'CtrlSpace') { Press $vk.Ctrl; Press $vk.Space } else { Press $vk[$Key] }
Start-Sleep -Milliseconds $HoldMs
if ($Key -eq 'CtrlSpace') { Release $vk.Space; Release $vk.Ctrl } else { Release $vk[$Key] }
Start-Sleep -Milliseconds 800

Write-Host '2) click the pill twice (tap to talk, tap to send)'
Add-Type -AssemblyName System.Windows.Forms
$b = [System.Windows.Forms.Screen]::PrimaryScreen.Bounds
[Inp]::SetCursorPos([int]($b.Width / 2), 28) | Out-Null
Start-Sleep -Milliseconds 300
foreach ($i in 1..2) { [Inp]::mouse_event(2, 0, 0, 0, [UIntPtr]::Zero); [Inp]::mouse_event(4, 0, 0, 0, [UIntPtr]::Zero); Start-Sleep -Milliseconds 1200 }
[Inp]::SetCursorPos([int]($b.Width / 2), 400) | Out-Null
Start-Sleep -Milliseconds 800

Write-Host '--- backend received:'
Get-Content $log.FullName | Select-Object -Skip $before | Where-Object { $_ -match '"dir": "in"|"state"' } | ForEach-Object { ($_ | ConvertFrom-Json) | Select-Object dir, type, state | Format-Table -HideTableHeaders | Out-String -Stream | Where-Object { $_.Trim() } }
Write-Host '--- renderer errors:'
Get-Content "$root\logs\renderer.log" -ErrorAction SilentlyContinue | Select-String 'error' | Select-Object -Last 5
