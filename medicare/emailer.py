"""Send the generated PDF report through Gmail over SMTP (SSL, port 465).

Credentials are read only from Streamlit Secrets (never hard-coded):
    [gmail]
    sender_address = "your.account@gmail.com"
    app_password   = "xxxx xxxx xxxx xxxx"   # Google App Password, not your login password

Gmail requires 2-Step Verification to be enabled before an App Password can be created.
"""

import re
import smtplib
from email.message import EmailMessage

EMAIL_REGEX = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def is_valid_email(address):
    return bool(address and EMAIL_REGEX.match(address.strip()))


def send_report_email(recipient, patient_name, pdf_bytes, secrets):
    """Return (success: bool, message: str). Never raises for expected errors."""
    if not is_valid_email(recipient):
        return False, "The email address format looks invalid."

    try:
        sender = secrets["gmail"]["sender_address"]
        app_password = secrets["gmail"]["app_password"]
    except (KeyError, FileNotFoundError):
        return False, (
            "Email is not configured on the server. The administrator must add Gmail "
            "credentials to Streamlit Secrets."
        )

    msg = EmailMessage()
    msg["Subject"] = "Your MediCare AI Thyroid Medical Summary Report"
    msg["From"] = f"MediCare AI <{sender}>"
    msg["To"] = recipient
    msg.set_content(
        f"Dear {patient_name or 'Patient'},\n\n"
        "Thank you for using MediCare AI. Your thyroid medical summary report is attached as a PDF.\n\n"
        "This report is for general information only. It is not a diagnosis and does not "
        "prescribe any medicine. Please share it with a qualified doctor for medical advice.\n\n"
        "Kind regards,\nMediCare AI"
    )
    msg.add_attachment(
        pdf_bytes,
        maintype="application",
        subtype="pdf",
        filename="MediCare_AI_Thyroid_Report.pdf",
    )

    try:
        with smtplib.SMTP_SSL("smtp.gmail.com", 465, timeout=30) as server:
            server.login(sender, app_password)
            server.send_message(msg)
        return True, f"The report was sent successfully to {recipient}."
    except smtplib.SMTPAuthenticationError:
        return False, "Gmail rejected the login. Check the sender address and App Password in Secrets."
    except Exception as exc:  # network or SMTP errors
        return False, f"The email could not be sent: {exc.__class__.__name__}. Please try again."
