'''
cd d:\Appinstall\task\offer_line
docker compose up -d

cd backend
uv run uvicorn offerpilot.main:app --reload --host 127.0.0.1 --port 8011

cd ..\frontend
npm run dev -- --host 127.0.0.1 --port 5173
'''