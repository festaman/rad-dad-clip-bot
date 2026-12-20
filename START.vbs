Set shell = CreateObject("WScript.Shell")
Set fs = CreateObject("Scripting.FileSystemObject")
root = fs.GetParentFolderName(WScript.ScriptFullName)
python = root & "\.bot_runtime\Scripts\pythonw.exe"
If Not fs.FileExists(python) Then
  MsgBox "Run SETUP_AND_START.bat once, or use the Windows installer edition.", 48, "Rad Dad Clip Bot"
  WScript.Quit 1
End If
shell.CurrentDirectory = root
shell.Run Chr(34) & python & Chr(34) & " " & Chr(34) & root & "\desktop.py" & Chr(34), 0, False
