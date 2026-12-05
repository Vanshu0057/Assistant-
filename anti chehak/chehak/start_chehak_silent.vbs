Set WshShell = CreateObject("WScript.Shell")
Set FSO = CreateObject("Scripting.FileSystemObject")
BaseDir = FSO.GetParentFolderName(WScript.ScriptFullName)
WshShell.CurrentDirectory = BaseDir
WshShell.Run """" & BaseDir & "\.venv\Scripts\pythonw.exe"" main.py", 0, False
