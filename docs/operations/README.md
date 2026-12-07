# Operations

Day-to-day publish steps are in [deploy.md](deploy.md). Restoring a picture, a table item, or an admin authenticator is in [recovery.md](recovery.md).

Local preview:

```powershell
powershell -File scripts/run-local.ps1
```

Tests:

```powershell
.\.venv\Scripts\python.exe -m pytest backend\tests
```
