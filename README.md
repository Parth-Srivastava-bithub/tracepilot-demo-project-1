# TracePilot Demo Project (`project_1`)

Generates realistic mixed logs (success, warnings, and intentional bugs/errors with stack traces) and sends them to Axiom (`tracepilot-development-logs` by default).

## Setup

Uses `AXIOM_API_KEY` from the root `../../.env` file and the `backend\.venv` virtual environment.

Optional env var:
- `AXIOM_DATASET` (default: `tracepilot-development-logs`)

## Run

Send a single batch of 15 mixed events:
```powershell
..\..\backend\.venv\Scripts\python.exe app.py
```

Send a custom number of events:
```powershell
..\..\backend\.venv\Scripts\python.exe app.py --count 30
```

Run continuously (every 5 seconds until `Ctrl+C`):
```powershell
..\..\backend\.venv\Scripts\python.exe app.py --loop --interval 5
```

## Scenarios Included

- **INFO:** normal user login, order creation
- **WARN:** Redis cache miss, slow database query
- **ERROR / Bugs:** `ZeroDivisionError` in discount logic, `KeyError` in webhook payload, payment gateway timeout (`504`), expired JWT (`401`), SMTP connection refused (`503`)
