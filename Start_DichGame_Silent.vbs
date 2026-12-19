Set fso = CreateObject("Scripting.FileSystemObject")
Set shell = CreateObject("WScript.Shell")
dir = fso.GetParentFolderName(WScript.ScriptFullName)
pythonw = dir & "\.venv\Scripts\pythonw.exe"
script = dir & "\run.py"
shell.CurrentDirectory = dir
shell.Run """" & pythonw & """ -X utf8 """ & script & """", 0, False
