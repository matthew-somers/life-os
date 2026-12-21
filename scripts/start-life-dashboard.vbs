' Silently boots Ubuntu WSL2 at Windows login, ensures the systemd
' life-dashboard.service is running, and prevents WSL2 idle shutdown.
Set sh = CreateObject("WScript.Shell")
sh.Run "wsl.exe -d Ubuntu -- bash -lc ""systemctl --user start life-dashboard.service && exec tail -f /dev/null""", 0, False
