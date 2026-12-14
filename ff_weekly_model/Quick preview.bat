@echo off
rem QUICK PREVIEW: see how your calls change the projections (about a minute).
rem Copies the sheet's calls in, projects the main version only and updates the sheet.
rem Run "Rerun projections.bat" when your calls are final. See rerun.py.
cd /d "%~dp0"
"C:\Users\jbond\AppData\Local\Programs\Python\Python313\python.exe" rerun.py --quick
pause
