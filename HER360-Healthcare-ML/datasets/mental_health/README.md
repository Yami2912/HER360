# HER360 Mental Health Module — Connected Synthetic Prototyping Datasets

IMPORTANT DISCLAIMER:
All records, scores, and support-priority labels in these files are 100% synthetic and illustrative.
They are built for ML pipeline development, rule-engine verification, and software testing only.
They do NOT represent real patient data, validated clinical diagnoses, or medical advice.

## Files Included (Connected via `synthetic_user_id`, `session_id`, and `intervention_id`)
1. `01_emotion_concern_texts.csv` (250 rows): Women's text inputs with multi-label emotions, concern categories, triggers, and intensity.
2. `02_severity_wellbeing_assessments.csv` (160 rows): Linked severity, duration, sleep, functional impact, separate self-harm/safety flags, optional missing values, and illustrative support tiers.
3. `03_intervention_catalogue.csv` (45 rows): Curated concern-specific interventions with instructions, contraindications, precautions, and clinical review status.
4. `04_mood_stress_checkins.csv` (300 rows): Multi-day longitudinal check-ins (60 users x 5 days) across improving, worsening, fluctuating, and high-stress/steady-mood trajectories.
5. `05_intervention_feedback_followup.csv` (160 rows): Linked intervention selection, completion/rejection states, helpfulness ratings, and follow-up outcomes.
