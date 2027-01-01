Option Explicit
Dim fs, sh, folder, mode, q, cmd
Set fs = CreateObject("Scripting.FileSystemObject")
Set sh = CreateObject("WScript.Shell")
folder = fs.GetParentFolderName(WScript.ScriptFullName)
mode = "adaptive"
If WScript.Arguments.Count > 0 Then mode = WScript.Arguments(0)
If mode <> "adaptive" And mode <> "legacy" And mode <> "no-widget" Then WScript.Quit 1
q = Chr(34)
cmd = "powershell.exe -NoProfile -ExecutionPolicy Bypass -File " & q & folder & "\AFC-Start.ps1" & q & " -Mode " & mode
sh.CurrentDirectory = folder
sh.Run cmd, 0, False
