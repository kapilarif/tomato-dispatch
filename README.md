# Tomato Dispatch

Food delivery dispatch backend. Work in progress: auth, roles, error format and test-actor hook.

## Run
    pip install -r requirements.txt
    set -a; source .env; set +a      # copy .env.example to .env first
    uvicorn app.main:app --reload

API docs: http://localhost:8000/docs
