
from app import app
from extensions import db
from sqlalchemy import text

with app.app_context():
    db.session.execute(text("""
        ALTER TABLE eligibility_rules
        ALTER COLUMN source_note TYPE TEXT;
    """))

    db.session.commit()

    print("source_note column successfully changed to TEXT.")
