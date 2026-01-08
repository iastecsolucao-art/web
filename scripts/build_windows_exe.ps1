# Gere o executavel no Windows usando PyInstaller.
# Execute este script em um terminal PowerShell.

python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
pip install pyinstaller

pyinstaller --onefile --name flight-deals --paths src --collect-all requests src/flight_deals/main.py

Write-Host "Executavel gerado em dist/flight-deals.exe"
