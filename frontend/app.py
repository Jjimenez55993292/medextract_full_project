# frontend/app.py
import streamlit as st
st.set_page_config(page_title="🏥 Medical Portal", page_icon="🩺", layout="wide")
try:
    st.switch_page("pages/0_🏠_Home.py")
except Exception:
    st.title("🏥 Medical Portal")
    st.page_link("pages/0_🏠_Home.py", label="➡️ Go to Home", icon="🏠")
    st.page_link("pages/1_🧾_Medical_Data_Extractor.py", label="🧾 Medical Data Extractor")
    st.page_link("pages/2_👥_View_Patient_Information.py", label="👥 View Patient Information")
    st.page_link("pages/3_🧠_RAG_Chatbot.py", label="🧠 RAG Chatbot")
