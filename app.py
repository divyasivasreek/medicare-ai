"""MediCare AI - Intelligent Thyroid Medical Assistant (Streamlit app)."""

import streamlit as st

from medicare.analyzer import analyze, possible_conditions
from medicare.chatbot import MediCareChatbot, SAFETY_NOTE
from medicare.emailer import is_valid_email, send_report_email
from medicare.knowledge import KnowledgeBase
from datetime import datetime
from medicare.appointments_ui import render_appointments
from medicare.pdf_report import build_report
from medicare.report_parser import (
    SUPPORTED_TYPES,
    extract_text,
    find_patient_hints,
    parse_lab_values,
)

st.set_page_config(page_title="MediCare AI", page_icon="🩺", layout="wide")

DISCLAIMER = (
    "MediCare AI provides general educational information only. It does not provide a medical "
    "diagnosis, does not prescribe medicines or doses, and is not a substitute for a qualified "
    "doctor. Treatment decisions must be made by a qualified healthcare professional. In an "
    "emergency, contact local emergency services immediately."
)

# ---------- styling ----------
st.markdown(
    """
    <style>
    .brand {font-size: 2.2rem; font-weight: 800; color: #5EC8D0; margin-bottom: 0;}
    .tagline {color: #9fb3ba; margin-top: 0; font-size: 1.05rem;}

    /* Welcome and result cards */
    .card {background: #F3FAFB; border: 1px solid #d5ecee; border-radius: 14px;
           padding: 1rem 1.2rem; margin-bottom: 0.8rem; box-shadow: 0 2px 8px rgba(0,0,0,0.12);}
    .card, .card * {color: #1F2D33 !important;}

    /* Chat bubbles */
    [data-testid="stChatMessage"] {
        background: #1E2A30; border-radius: 16px; padding: 0.8rem 1rem;
        margin-bottom: 0.6rem; border: 1px solid #2c3d45;
    }
    [data-testid="stChatMessage"]:has([data-testid="chatAvatarIcon-user"]) {
        background: #0E4F55; border-color: #14707a;
    }
    [data-testid="stChatMessage"] p {font-size: 1rem; line-height: 1.6;}

    /* Chat input */
    [data-testid="stChatInput"] {border-radius: 14px;}

    /* Buttons */
    .stButton > button, .stDownloadButton > button {
        border-radius: 10px; font-weight: 600; padding: 0.5rem 1.2rem;
    }
    </style>
    """,
    unsafe_allow_html=True,
)

# ---------- session state ----------
defaults = {
    "messages": [],
    "chat_state": {"name": None, "awaiting_name": False},
    "patient": {},
    "report_text": None,
    "report_name": None,
    "analysed": None,
    "pdf_bytes": None,
    "started": False,
    "report_history": [],
}
for k, v in defaults.items():
    st.session_state.setdefault(k, v)


@st.cache_resource(show_spinner="Loading medical knowledge base...")
def get_knowledge_base():
    return KnowledgeBase()


def read_secret(key):
    """Read a Streamlit secret without crashing when no secrets file exists locally."""
    try:
        return st.secrets[key]
    except Exception:
        return None


kb = get_knowledge_base()
bot = MediCareChatbot(kb, openai_api_key=read_secret("OPENAI_API_KEY"))

# ---------- header ----------
st.markdown('<p class="brand">🩺 MediCare AI</p>', unsafe_allow_html=True)
st.markdown('<p class="tagline">Your intelligent thyroid health assistant</p>', unsafe_allow_html=True)

# ---------- welcome screen ----------
if not st.session_state.started:
    st.markdown(
        """
        <div class="card">
        <h3>Welcome to MediCare AI</h3>
        <p>Ask questions about the thyroid gland, hypothyroidism, hyperthyroidism, TSH, T3 and T4.
        Upload a thyroid report to get a simple explanation of your results and a downloadable PDF summary.</p>
        </div>
        """,
        unsafe_allow_html=True,
    )
    st.caption("Created by K Divyasivasree")
    if st.button("Start consultation", type="primary"):
        st.session_state.started = True
        st.rerun()
    st.caption(SAFETY_NOTE)
    st.stop()

tab_chat, tab_report, tab_patient, tab_appt = st.tabs(
    ["💬 Chat", "📄 Upload & Analyze Report", "🧾 Patient Details & Report", "📅 Book Appointment"]
)

# =====================================================================
# CHAT
# =====================================================================
with tab_chat:
    st.markdown(
        "<div class='card' style='padding:0.7rem 1rem;'>"
        "<b>💬 Ask MediCare AI</b> &nbsp;·&nbsp; thyroid questions, report explanations, and general health information"
        "</div>",
        unsafe_allow_html=True,
    )
    col_title, col_clear = st.columns([5, 1])
    with col_clear:
        if st.button("🗑️ Clear chat", use_container_width=True):
            st.session_state.messages = []
            st.rerun()
    st.caption(f"Knowledge retrieval: {kb.mode}")
    if not st.session_state.messages:
        if st.session_state.chat_state.get("name"):
            greeting = f"Welcome back, {st.session_state.chat_state['name']}! How can I help you today?"
            st.session_state.chat_state["awaiting_name"] = False
        else:
            greeting = "Hi! Welcome to MediCare AI. May I know your name?"
            st.session_state.chat_state["awaiting_name"] = True
        st.session_state.messages.append({"role": "assistant", "content": greeting})
    for m in st.session_state.messages:
        avatar = "🩺" if m["role"] == "assistant" else "🙂"
        with st.chat_message(m["role"], avatar=avatar):
            st.markdown(m["content"])

    if prompt := st.chat_input("Type your question or greeting here..."):
        st.session_state.messages.append({"role": "user", "content": prompt})
        history = [
            {"role": m["role"], "content": m["content"]}
            for m in st.session_state.messages[:-1]
        ]
        reply = bot.respond(prompt, st.session_state.chat_state, history)
        st.session_state.messages.append({"role": "assistant", "content": reply})
        if st.session_state.chat_state.get("name"):
            st.session_state.patient.setdefault("name", st.session_state.chat_state["name"])
        st.rerun()

    if st.button("Clear chat history"):
        st.session_state.messages = []
        st.session_state.chat_state = {"name": st.session_state.chat_state.get("name"), "awaiting_name": False}
        st.rerun()

# =====================================================================
# REPORT UPLOAD & ANALYSIS
# =====================================================================
with tab_report:
    st.subheader("Upload your thyroid report")
    st.write("Supported formats: " + ", ".join(f".{t}" for t in SUPPORTED_TYPES))
    uploaded = st.file_uploader("Choose a report file", type=SUPPORTED_TYPES)

    if uploaded is not None:
        if st.button("Analyze report", type="primary"):
            with st.spinner("Reading the report and running OCR where needed..."):
                try:
                    text = extract_text(uploaded.name, uploaded.getvalue())
                except Exception as exc:
                    st.error(f"The file could not be read: {exc}")
                    text = ""
            if text.strip():
                results = parse_lab_values(text)
                st.session_state.report_text = text
                st.session_state.report_name = uploaded.name
                                analysed_now = analyze(results)
                st.session_state.analysed = analysed_now
                st.session_state.report_history.append({
                    "time": datetime.now().strftime("%d %b %Y, %H:%M"),
                    "file": uploaded.name,
                    "values": len(analysed_now),
                    "abnormal": sum(
                        1 for a in analysed_now
                        if a["status"] in ("Below range", "Above range")
                    ),
                })
                st.session_state.pdf_bytes = None
                hints = find_patient_hints(text)
                if hints.get("name") and not st.session_state.patient.get("name"):
                    st.session_state.patient["name"] = hints["name"]
            else:
                st.warning("No readable text was found in this file. Try a clearer scan.")

    if st.session_state.analysed is not None:
        analysed = st.session_state.analysed
        st.markdown("### Results")
        if not analysed:
            st.info(
                "No thyroid values (TSH, T3, T4) could be identified automatically. "
                "Please check the file or consult your doctor. You can still generate a report."
            )
        else:
            for a in analysed:
                icon = {"Within range": "🟢", "Below range": "🟠", "Above range": "🔴"}.get(a["status"], "⚪")
                ref = f"{a['ref_low']} - {a['ref_high']} {a['unit']}" if a["ref_low"] is not None else "not available"
                st.markdown(
                    f"<div class='card'><b>{a['name']}</b>: {a['value']} {a['unit']} "
                    f"{icon} <b>{a['status']}</b><br>"
                    f"Reference range: {ref} <i>({a['range_source']})</i><br>"
                    f"{a['explanation']}</div>",
                    unsafe_allow_html=True,
                )
        st.markdown("### Possible conditions (for discussion with a doctor)")
        for c in possible_conditions(analysed):
            st.markdown(f"- {c}")
        st.info(SAFETY_NOTE)

# =====================================================================
# PATIENT DETAILS, PDF & EMAIL
# =====================================================================
with tab_patient:
    st.subheader("Patient information")
    if st.session_state.analysed is None:
        st.info("Upload and analyze a report first so your summary includes your results.")

    p = st.session_state.patient
    with st.form("patient_form"):
        name = st.text_input("Patient name *", value=p.get("name", ""))
        age = st.number_input("Age *", min_value=1, max_value=120, value=int(p.get("age", 30)))
        weight = st.number_input("Weight (kg) *", min_value=1.0, max_value=400.0, value=float(p.get("weight", 60.0)), step=0.5)
        gender = st.selectbox("Gender (optional)", ["", "Female", "Male", "Other", "Prefer not to say"],
                              index=0 if not p.get("gender") else ["", "Female", "Male", "Other", "Prefer not to say"].index(p["gender"]))
        email = st.text_input("Email address *", value=p.get("email", ""))
        submitted = st.form_submit_button("Save details and generate report", type="primary")

    if submitted:
        if not name.strip():
            st.error("Please enter the patient name.")
        elif not is_valid_email(email):
            st.error("Please enter a valid email address.")
        elif st.session_state.analysed is None:
            st.error("Please upload and analyze a report first.")
        else:
            st.session_state.patient = {
                "name": name.strip(), "age": int(age), "weight": weight,
                "gender": gender, "email": email.strip(),
            }
            summary = (
                f"File **{st.session_state.report_name}** was analyzed. "
                f"{len(st.session_state.analysed)} thyroid value(s) were identified."
            )
            with st.spinner("Generating your PDF report..."):
                st.session_state.pdf_bytes = build_report(
                    st.session_state.patient, summary, st.session_state.analysed, DISCLAIMER
                )
            st.success("Your report is ready.")

    if st.session_state.pdf_bytes:
        st.download_button(
            "⬇️ Download PDF report",
            data=st.session_state.pdf_bytes,
            file_name="MediCare_AI_Thyroid_Report.pdf",
            mime="application/pdf",
        )

        st.markdown("### Send the report by Gmail")
        gmail_addr = st.text_input(
            "Your Gmail address",
            value=st.session_state.patient.get("email", ""),
            help="The report will be sent to this address.",
        )
        if st.button("Send report via Gmail"):
            with st.spinner("Sending email..."):
                ok, msg = send_report_email(
                    gmail_addr,
                    st.session_state.patient.get("name"),
                    st.session_state.pdf_bytes,
                    {"gmail": dict(st.secrets["gmail"])} if read_secret("gmail") else {},
                )
            (st.success if ok else st.error)(msg)
with st.sidebar:
    st.markdown("## MediCare-AI Dashboard")

    chat_msgs = st.session_state.messages
    user_questions = sum(1 for m in chat_msgs if m["role"] == "user")
    reports = st.session_state.report_history

    st.metric("Questions asked", user_questions)
    st.metric("Reports analyzed", len(reports))
    st.metric("Abnormal values found", sum(r["abnormal"] for r in reports))

    with st.expander("📄 Reports analyzed", expanded=True):
        if not reports:
            st.caption("No reports analyzed yet.")
        for r in reversed(reports):
            st.markdown(
                f"**{r['file']}**  \n"
                f"{r['time']} · {r['values']} values · {r['abnormal']} outside range"
            )
            st.divider()

    with st.expander("💬 Chat history", expanded=False):
        if not chat_msgs:
            st.caption("No chat history yet.")
        for m in chat_msgs:
            who = "🙂 You" if m["role"] == "user" else "🩺 MediCare AI"
            st.markdown(f"**{who}:** {m['content']}")
            st.divider()

    if st.button("Clear all session history", use_container_width=True):
        st.session_state.messages = []
        st.session_state.report_history = []
        st.session_state.chat_state = {"name": None, "awaiting_name": False}
        st.rerun()
with tab_appt:
    render_appointments()
st.markdown("---")
st.caption(DISCLAIMER)
st.caption("Created by **K Divyasivasree**")
