from parser_prescription import parse_prescription
from parser_patient_details import parse_patient_details

def extract(file_path: str, file_format: str):
    if file_format == "prescription":
        return parse_prescription(file_path)
    elif file_format == "patient_details":
        return parse_patient_details(file_path)
    else:
        raise ValueError(f"Unsupported file_format: {file_format}")
