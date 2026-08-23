@echo off
rem ZuseRemote beenden (Windows)
rem
rem Warum ein eigenes Skript: Ein Filter auf "alles, dessen Kommandozeile
rem zuse_remote enthaelt" trifft auch die Konsole, in der man gerade danach
rem sucht - und beendet sich damit selbst. Deshalb wird hier auf den
rem Prozessnamen UND auf den Modulaufruf gefiltert, und der eigene Prozess
rem ausdruecklich ausgenommen.

powershell -NoProfile -Command ^
  "$eigen = $PID;" ^
  "$treffer = Get-CimInstance Win32_Process | Where-Object {" ^
  "    ($_.Name -eq 'python.exe' -or $_.Name -eq 'pythonw.exe' -or $_.Name -eq 'ZuseRemote.exe') -and" ^
  "    $_.CommandLine -like '*-m zuse_remote*' -and $_.ProcessId -ne $eigen };" ^
  "if (@($treffer).Count -eq 0) { 'Es laeuft keine ZuseRemote-Instanz.' } else {" ^
  "  $treffer | ForEach-Object { 'Beende PID ' + $_.ProcessId; Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue };" ^
  "  Start-Sleep -Seconds 2 };" ^
  "$l = Get-NetTCPConnection -LocalPort 5000 -State Listen -ErrorAction SilentlyContinue;" ^
  "if ($l) { 'ACHTUNG: Port 5000 ist weiterhin belegt von PID ' + $l.OwningProcess } else { 'Port 5000 ist frei.' }"
