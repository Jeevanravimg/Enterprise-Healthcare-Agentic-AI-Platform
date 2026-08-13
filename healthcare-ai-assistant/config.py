# ==============================
# Databricks Configuration
# ==============================

WORKSPACE_URL = "https://*******.cloud.databricks.com"

SERVING_ENDPOINT = "******endpoint"

CATALOG = "aienterprise"
SCHEMA = "default"

USERS_TABLE = f"{CATALOG}.{SCHEMA}.user"

PATIENTS_TABLE = f"{CATALOG}.{SCHEMA}.patient"

DOCTORS_TABLE = f"{CATALOG}.{SCHEMA}.doctor"

MEDICATIONS_TABLE = f"{CATALOG}.{SCHEMA}.medication"

LABS_TABLE = f"{CATALOG}.{SCHEMA}.lab_results"

APP_TITLE = "🏥 Healthcare AI Platform"