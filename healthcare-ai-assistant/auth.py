import streamlit as st

USERS = {

    # ==========================
    # ADMIN
    # ==========================

    "admin": {
        "password": "Admin@123",
        "role": "Admin",
        "doctor_id": None,
        "patient_id": None
    },

    # ==========================
    # DOCTORS
    # ==========================

    "d001": {
        "password": "Doctor@123",
        "role": "Doctor",
        "doctor_id": "D001",
        "patient_id": None
    },

    "d002": {
        "password": "Doctor@123",
        "role": "Doctor",
        "doctor_id": "D002",
        "patient_id": None
    },

    "d003": {
        "password": "Doctor@123",
        "role": "Doctor",
        "doctor_id": "D003",
        "patient_id": None
    },

    # ==========================
    # PHARMACIST
    # ==========================

    "pharmacist": {
        "password": "Pharm@123",
        "role": "Pharmacist",
        "doctor_id": None,
        "patient_id": None
    },

    # ==========================
    # LAB TECHNICIAN
    # ==========================

    "labtech": {
        "password": "Lab@123",
        "role": "LabTechnician",
        "doctor_id": None,
        "patient_id": None
    },

    # ==========================
    # PUBLIC HEALTH OFFICER
    # ==========================

    "publichealth": {
        "password": "Public@123",
        "role": "PublicHealthOfficer",
        "doctor_id": None,
        "patient_id": None
    },

    # ==========================
    # RESEARCH ANALYST
    # ==========================

    "research": {
        "password": "Research@123",
        "role": "ResearchAnalyst",
        "doctor_id": None,
        "patient_id": None
    },

    # ==========================
    # PATIENTS
    # ==========================

    "patient050001": {
        "password": "Patient50001@123",
        "role": "Patient",
        "doctor_id": "D162",
        "patient_id": "P000001"
    },

    "patient050002": {
        "password": "Patient50002@123",
        "role": "Patient",
        "doctor_id": "D179",
        "patient_id": "P000002"
    },

    "patient050003": {
        "password": "Patient50003@123",
        "role": "Patient",
        "doctor_id": "D342",
        "patient_id": "P000003"
    }

}
def login():

    st.title("🏥 Healthcare AI Platform")

    username = st.text_input("Username")
    password = st.text_input("Password", type="password")

    if st.button("Login"):

        if username not in USERS:
            st.error("Invalid username")
            return

        if USERS[username]["password"] != password:
            st.error("Invalid password")
            return

        st.session_state.logged_in = True
        st.session_state.user = USERS[username]
        st.session_state.username = username

        st.rerun()