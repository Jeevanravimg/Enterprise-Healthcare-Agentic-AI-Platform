import re
# from pyspark.sql import SparkSession

# spark = SparkSession.builder.getOrCreate()

PATIENT_TABLE = "aienterprise.default.patient"


# =====================================================
# Extract Patient ID
# =====================================================

def extract_patient_id(question):

    match = re.search(r"P\d{6}", question.upper())

    if match:
        return match.group()

    return None


# =====================================================
# Doctor Authorization
# =====================================================

# def doctor_can_access(doctor_id, patient_id):

#     query = f"""
#     SELECT assigned_doctor_id
#     FROM {PATIENT_TABLE}
#     WHERE patient_id = '{patient_id}'
#     LIMIT 1
#     """

#     rows = spark.sql(query).collect()

#     if len(rows) == 0:
#         return False

#     return rows[0]["assigned_doctor_id"] == doctor_id


# =====================================================
# Authorization
# =====================================================

def authorize(user, question):

    role = user["role"]

    requested_patient = extract_patient_id(question)

    # -------------------------------------------------
    # Generic Questions
    # -------------------------------------------------

    if requested_patient is None:
        return True, None


    # =====================================================
    # ADMIN
    # =====================================================

    if role == "Admin":
        return True, None


    # =====================================================
    # PATIENT
    # =====================================================

    if role == "Patient":

        if requested_patient != user["patient_id"]:

            return (
                False,
                "🔒 Access Denied.\n\nPatients can only access their own healthcare records."
            )

        return True, None


    # =====================================================
    # DOCTOR
    # =====================================================

    if role == "Doctor":

        # if not doctor_can_access(
        #     user["doctor_id"],
        #     requested_patient
        # ):

        #     return (
        #         False,
        #         "🔒 Access Denied.\n\nDoctors can only access patients assigned to them."
        #     )

        return True, None


    # =====================================================
    # PHARMACIST
    # =====================================================

    if role == "Pharmacist":

        medication_keywords = [
            "medicine",
            "medication",
            "drug",
            "tablet",
            "capsule",
            "dosage",
            "prescription",
            "frequency"
        ]

        if not any(word in question.lower() for word in medication_keywords):

            return (
                False,
                "🔒 Access Denied.\n\nPharmacists can only access medication information."
            )

        return True, None


    # =====================================================
    # LAB TECHNICIAN
    # =====================================================

    if role == "LabTechnician":

        lab_keywords = [
            "lab",
            "laboratory",
            "blood",
            "test",
            "report",
            "cbc",
            "hb",
            "hba1c",
            "glucose"
        ]

        if not any(word in question.lower() for word in lab_keywords):

            return (
                False,
                "🔒 Access Denied.\n\nLab Technicians can only access laboratory reports."
            )

        return True, None


    # =====================================================
    # PUBLIC HEALTH OFFICER
    # =====================================================

    if role == "PublicHealthOfficer":
        return True, None


    # =====================================================
    # RESEARCH ANALYST
    # =====================================================

    if role == "ResearchAnalyst":
        return True, None


    # =====================================================
    # Unknown Role
    # =====================================================

    return (
        False,
        "🔒 Access Denied."
    )