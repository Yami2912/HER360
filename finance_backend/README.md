# HER360 Finance Backend Starter

Target folder: `C:\Users\Palak\Desktop\HER360\finance_backend`

## A. Create PostgreSQL database
In pgAdmin Query Tool or psql:
```sql
CREATE DATABASE her360_finance;
```

## B. PowerShell setup
```powershell
cd C:\Users\Palak\Desktop\HER360
# Extract this ZIP here; it contains the finance_backend folder.
cd .\finance_backend
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
Copy-Item .env.example .env
notepad .env
```
Set DATABASE_URL to your local PostgreSQL username/password. Keep `.env` private.

If activation is blocked:
```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
.\.venv\Scripts\Activate.ps1
```

## C. Initialize, train, run
```powershell
python init_db.py
python train_model.py
python app.py
```
Health endpoint: `http://127.0.0.1:5000/health`

## D. Test in a second PowerShell terminal
Create a profile:
```powershell
$body = @{
  profile_name = "Synthetic test profile A"
  age = 23
  state = "Maharashtra"
  employment_status = "student"
  monthly_income_range = "no_personal_income"
  financial_goals = @("financial_support", "save_money", "learn_investing")
  preferences = @{ income_fit=$true; employment_match=$true; risk_match=$true; liquidity_match=$true; knowledge_match=$true }
} | ConvertTo-Json -Depth 5
Invoke-RestMethod -Method Post -Uri http://127.0.0.1:5000/api/profiles -ContentType "application/json" -Body $body
```
Then:
```powershell
Invoke-RestMethod http://127.0.0.1:5000/api/opportunities
Invoke-RestMethod http://127.0.0.1:5000/api/recommendations/1
```
Replace `1` with the returned `profile_id`.

## E. What is implemented
- Separate Flask API.
- PostgreSQL models: profiles, opportunities, eligibility rules, source records.
- Deterministic mandatory eligibility with `eligible`, `ineligible`, `needs_verification`.
- Random Forest relevance model; it only ranks eligible opportunities and never overrides eligibility.
- Training script creates 6,000 synthetic examples, a CSV, model file, and holdout metrics.

Important: synthetic labels are illustrative and not real user choices, expert judgements, or proof of model validity. We must later replace/validate labels using an independently defined benchmark and expert review if possible. For ages 16–17, encode provider-specific age restrictions before marking any financial product eligible. Investment content is education only, not buy/sell advice.

Not included yet: authentication, consent/guardian workflow, migrations, admin data-entry, source verification jobs, and production security.
