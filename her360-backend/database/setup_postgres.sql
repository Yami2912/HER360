-- HER360: one PostgreSQL database for every module.
-- Run ONCE as the postgres superuser (pgAdmin Query Tool, or:  psql -U postgres -f database/setup_postgres.sql)
-- Replace CHANGE_ME with your own password (the same one goes into her360-backend/.env). Never commit the real password.

CREATE ROLE her360_app WITH LOGIN PASSWORD 'CHANGE_ME';

CREATE DATABASE her360      OWNER her360_app ENCODING 'UTF8';   -- the real (local) database
CREATE DATABASE her360_test OWNER her360_app ENCODING 'UTF8';   -- for automated tests only: they write test users

-- Tables are created by the backend itself the first time it starts:
--   her360_users                      accounts (one signup)        gateway/accounts.py
--   hc_*                              Menstrual + PCOS             healthcare/integration/storage/her360_db.py
--   mh_*, partner_*, consent_history,
--   shared_*, notification_jobs,
--   dual_sync_audit                   Fertility + Mental Health    healthcare/fertility/backend/app/models
-- Finance and Career tables will be added to the same database with their own prefixes.
