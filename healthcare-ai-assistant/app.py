import streamlit as st
from auth import login
from dashboard import show_dashboard

st.set_page_config(
    page_title="Healthcare AI Platform",
    page_icon="🏥",
    layout="wide"
)

if "logged_in" not in st.session_state:
    st.session_state.logged_in = False

if st.session_state.logged_in:
    show_dashboard()
else:
    login()