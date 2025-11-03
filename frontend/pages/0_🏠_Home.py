# frontend/pages/0_🏠_Home.py
import streamlit as st

st.set_page_config(page_title="🏠 Home", page_icon="🏠", layout="wide")

st.title("🏥 Medical Portal — Home")

st.markdown(
    '''
Pick what you want to do:
- **Medical Data Extractor** – upload a PDF (prescription or patient form), auto-extract, and save to DB
- **View Patient Information** – browse patients and prescriptions from SQLite
- **RAG Chatbot (Local LLM)** – ask questions grounded in a patient’s records (+ your uploads)
'''
)

c1, c2, c3 = st.columns(3)

with c1:
    st.subheader("🧾 Medical Data Extractor")
    st.write("Upload PDFs → extract → review → save to database.")
    if st.button("Open Extractor", type="primary", use_container_width=True):
        st.switch_page("pages/1_🧾_Medical_Data_Extractor.py")

with c2:
    st.subheader("👥 View Patient Information")
    st.write("Browse the saved Patients and Prescriptions.")
    if st.button("Open Patients", type="primary", use_container_width=True, key="open_patients"):
        st.switch_page("pages/2_👥_View_Patient_Information.py")

with c3:
    st.subheader("🧠 RAG Chatbot (Local LLM)")
    st.write("Ask questions grounded in a patient’s data + your uploads.")
    if st.button("Open Chatbot", type="primary", use_container_width=True, key="open_chat"):
        st.switch_page("pages/3_🧠_RAG_Chatbot.py")
