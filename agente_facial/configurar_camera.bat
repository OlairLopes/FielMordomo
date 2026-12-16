@echo off
rem Abre a tela para trocar a camera do agente facial.
cd /d "%~dp0.."
python -m agente_facial --config agente_facial\config.json camera
if errorlevel 1 pause
