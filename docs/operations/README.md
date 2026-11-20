# Operations

Day-to-day publish steps are in [deploy.md](deploy.md).

Local preview:

```powershell
powershell -File scripts/run-local.ps1
```

Tests:

```powershell
.\.venv\Scripts\python.exe -m pytest backend\tests
```
