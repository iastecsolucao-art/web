@echo off
set TEQUILA_API_KEY=COLOQUE_SUA_CHAVE_AQUI
"%~dp0..\dist\flight-deals.exe" --config "%~dp0..\config.json"
