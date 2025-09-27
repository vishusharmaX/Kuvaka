@echo off
cd %~dp0
"C:/Users/Vishu/AppData/Local/Programs/Python/Python312/python.exe" -m uvicorn main:app --reload --port 8000
