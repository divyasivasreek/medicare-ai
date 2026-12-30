"""Streamlit UI: patient registration/login, booking, My Appointments, and Admin Dashboard."""

import hmac
import re
from datetime import datetime, timedelta
from io import BytesIO

import pandas as pd
import streamlit as st
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from medicare import appointments_db as db
from medicare.emailer import is_valid_email

PHONE_RE = re.compile(r"^\+?\d{10,15}$")
NAME_RE = re.compile(r"^[A-Za-z][A-Za-z .'-]{1,79}$")
GENDERS = ["Female", "Male", "Other", "Prefer not to say"]
STATUSES = ["Booked", "Completed", "Cancelled"]


def _ts(s):
    return datetime.fromisoformat(s)


def _normalize_phone(raw):
    return re.sub(r"[\s\-()]", "", raw or "")


def _duration_label(m):
    return "60 minutes (maximum)" if m == 60 else f"{m} minutes"


def _validate_registration(name, phone, email, pin, confirm):
    errors = []
    if not NAME_RE.match(name.strip()):
        errors.append("Enter a valid full name (letters only).")
    if not PHONE_RE.match(phone):
        errors.append("Enter a valid phone number with 10 to 15 digits.")
    if not is_valid_email(email):
        errors.append("Enter a valid email address.")
    if not re.fullmatch(r"\d{4,6}", pin):
        errors.append("PIN must be 4 to 6 digits.")
    if pin != confirm:
        errors.append("PIN and confirmation do not match.")
    return errors


def _set_logged_in(row):
    st.session_state.appt_patient = {
        "id": row["id"], "full_name": row["full_name"],
        "phone": row["phone"], "email": row["email"],
    }


# ---------- entry point ----------
def render_appointments():
    st.session_state.setdefault("appt_patient", None)
    st.session_state.setdefault("appt_admin", False)
    st.session_state.setdefault("last_booking", None)

    st.markdown("### 📅 Patient Appointment Booking")
    st.caption("Clinic hours: Morning 9:00 AM – 1:00 PM · Evening 6:00 PM – 9:00 PM")
    try:
        section = st.radio(
            "Section",
            ["Book Appointment", "My Appointments", "Admin Dashboard"],
            horizontal=True, key="appt_section", label_visibility="collapsed",
        )
        if section == "Book Appointment":
            _booking_section()
        elif section == "My Appointments":
            _my_appointments_section()
        else:
            _admin_section()
    except db.AppointmentError as exc:
        st.error(str(exc))
    except KeyError:
        st.error("Appointment system is not configured. Add the Supabase settings in Streamlit Secrets.")


# ---------- registration & login ----------
def _register_or_login():
    tab_login, tab_register = st.tabs(["Log in", "New patient registration"])

    with tab_login:
        with st.form("login_form"):
            phone = st.text_input("Phone number")
            pin = st.text_input("PIN", type="password")
            ok = st.form_submit_button("Log in")
        if ok:
            phone_n = _normalize_phone(phone)
            row = db.find_patient_by_phone(phone_n) if PHONE_RE.match(phone_n) else None
            if row and db.verify_pin(pin, row["pin_hash"]):
                _set_logged_in(row)
                st.rerun()
            else:
                st.error("Phone number or PIN is incorrect.")

    with tab_register:
        with st.form("register_form"):
            name = st.text_input("Patient full name *")
            c1, c2 = st.columns(2)
            age = c1.number_input("Age *", min_value=1, max_value=120, value=30, step=1)
            gender = c2.selectbox("Gender *", GENDERS)
            phone = st.text_input("Phone number * (e.g. 9876543210 or +919876543210)")
            email = st.text_input("Email address *")
            c3, c4 = st.columns(2)
            pin = c3.text_input("Create a PIN (4 to 6 digits) *", type="password")
            confirm = c4.text_input("Confirm PIN *", type="password")
            submitted = st.form_submit_button("Register")
        if submitted:
            phone_n = _normalize_phone(phone)
            errors = _validate_registration(name, phone_n, email.strip(), pin, confirm)
            if errors:
                for e in errors:
                    st.error(e)
            else:
                row = db.register_patient(name.strip(), int(age), gender, phone_n, email.strip(), pin)
                _set_logged_in(row)
                st.success("Registration successful. You are now logged in.")
                st.rerun()


# ---------- booking ----------
def _booking_section():
    patient = st.session_state.appt_patient
    if patient is None:
        _register_or_login()
        return

    top1, top2 = st.columns([4, 1])
    top1.success(f"Logged in as **{patient['full_name']}**")
    if top2.button("Log out"):
        st.session_state.appt_patient = None
        st.rerun()

    if st.session_state.last_booking:
        _show_confirmation(st.session_state.last_booking)
        return
    
    now = db.now_ist()
    today = now.date()
    day = st.date_input("Appointment date", value=today, min_value=today, max_value=today + timedelta(days=60))
    session = st.radio("Session", list(db.SESSIONS), horizontal=True)
    sess_open, sess_close = db.SESSIONS[session]
    st.info(
        f"{session} session: {sess_open:%I:%M %p} – {sess_close:%I:%M %p}. "
        f"Each appointment takes {db.DEFAULT_DURATION} minutes."
    )
    st.caption("Start times are shown only when the full duration fits before the session closes and does not overlap another booking.")
    duration = db.DEFAULT_DURATION
    st.caption(f"Debug: now = {now:%d %b %I:%M %p}, booked = {[(s.strftime('%H:%M'), e.strftime('%H:%M')) for s, e in db.fetch_active_intervals(day)]}")

    count = db.count_active(day)
    if count >= db.DAILY_LIMIT:
        st.error(db.ERROR_MESSAGES["DAILY_LIMIT"])
        return
    st.caption(f"Remaining capacity on this date: {db.DAILY_LIMIT - count} of {db.DAILY_LIMIT}")

    intervals = db.fetch_active_intervals(day)
    slots = db.available_slots(day, session, duration, intervals, now)
    if not slots:
        st.info("No free slots in this session for the selected duration. Try another duration, session, or date.")
        return
    labels = {
        f"{s:%I:%M %p} – {s + timedelta(minutes=duration):%I:%M %p}": s
        for s in slots
    }
    choice = st.selectbox("Available start time", list(labels))
    start = labels[choice]
    end = start + timedelta(minutes=duration)
    st.write(f"Your appointment: **{start:%I:%M %p} – {end:%I:%M %p}** ({duration} minutes)")

    if st.button("Confirm appointment", type="primary"):
        try:
            booking = db.book_appointment(patient["id"], day, start.time(), duration)
        except db.AppointmentError as exc:
            st.error(str(exc))
            return
        st.session_state.last_booking = {
            **booking, "name": patient["full_name"], "date": day, "duration": duration,
        }
        st.rerun()


def _show_confirmation(b):
    st.success("Appointment booked successfully!")
    st.table(pd.DataFrame({
        "Detail": ["Patient Name", "Appointment ID", "Token Number", "Appointment Date",
                   "Start Time", "End Time", "Duration", "Booking Status"],
        "Value": [b["name"], str(b["appointment_id"]), b["token"], b["date"].strftime("%d %B %Y"),
                  b["start"].strftime("%I:%M %p"), b["end"].strftime("%I:%M %p"),
                  f"{b['duration']} minutes", "Booked"],
    }).set_index("Detail"))
    st.download_button(
        "⬇️ Download appointment confirmation (PDF)",
        data=build_confirmation_pdf(b),
        file_name=f"Appointment_{b['token']}.pdf",
        mime="application/pdf",
    )
    if st.button("Book another appointment"):
        st.session_state.last_booking = None
        st.rerun()


def build_confirmation_pdf(b):
    buf = BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=20 * mm, rightMargin=20 * mm,
                            topMargin=20 * mm, bottomMargin=20 * mm, title="Appointment Confirmation")
    styles = getSampleStyleSheet()
    rows = [
        ["Patient Name", b["name"]],
        ["Appointment ID", str(b["appointment_id"])],
        ["Token Number", b["token"]],
        ["Appointment Date", b["date"].strftime("%d %B %Y")],
        ["Start Time", b["start"].strftime("%I:%M %p")],
        ["End Time", b["end"].strftime("%I:%M %p")],
        ["Duration", f"{b['duration']} minutes"],
        ["Booking Status", "Booked"],
    ]
    table = Table(rows, colWidths=[55 * mm, 100 * mm])
    table.setStyle(TableStyle([
        ("GRID", (0, 0), (-1, -1), 0.4, colors.lightgrey),
        ("BACKGROUND", (0, 0), (0, -1), colors.HexColor("#E8F4F5")),
        ("FONTSIZE", (0, 0), (-1, -1), 10),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
    ]))
    story = [
        Paragraph("MediCare AI", styles["Title"]),
        Paragraph("Appointment Confirmation", styles["Heading2"]),
        Spacer(1, 10),
        table,
        Spacer(1, 14),
        Paragraph("Please arrive a few minutes early and bring your token number. "
                  "This confirmation is not a medical report.", styles["Normal"]),
    ]
    doc.build(story)
    return buf.getvalue()


# ---------- My Appointments ----------
def _my_appointments_section():
    patient = st.session_state.appt_patient
    if patient is None:
        st.info("Please log in first to see your appointments.")
        _register_or_login()
        return

    now = db.now_ist()
    items = db.patient_appointments(patient["id"])
    upcoming = [a for a in items if a["status"] == "Booked" and _ts(a["start_ts"]) > now]
    history = [a for a in items if a not in upcoming]

    st.markdown("#### Upcoming appointments")
    if not upcoming:
        st.info("You have no upcoming appointments.")
    for a in sorted(upcoming, key=lambda x: x["start_ts"]):
        start, end = _ts(a["start_ts"]), _ts(a["end_ts"])
        c1, c2 = st.columns([5, 1])
        c1.markdown(
            f"**Token {a['token_number']}** · {start:%d %b %Y} · "
            f"{start:%I:%M %p} – {end:%I:%M %p} · {a['duration_minutes']} min · Status: {a['status']}"
        )
        if c2.button("Cancel", key=f"cancel_{a['id']}"):
            try:
                db.cancel_appointment(a["id"], patient["id"])
            except db.AppointmentError as exc:
                st.error(str(exc))
            else:
                st.success("Appointment cancelled. The time slot is now free.")
                st.rerun()

    st.markdown("#### Appointment history")
    if not history:
        st.caption("No past appointments yet.")
    else:
        st.dataframe(pd.DataFrame([{
            "Token": a["token_number"],
            "Date": a["appt_date"],
            "Start": _ts(a["start_ts"]).strftime("%I:%M %p"),
            "End": _ts(a["end_ts"]).strftime("%I:%M %p"),
            "Duration (min)": a["duration_minutes"],
            "Status": a["status"],
        } for a in history]), hide_index=True, use_container_width=True)


# ---------- Admin Dashboard ----------
def _admin_section():
    if not st.session_state.appt_admin:
        try:
            expected = str(st.secrets["admin"]["password"])
        except Exception:
            st.error("Admin password is not configured in Streamlit Secrets.")
            return
        with st.form("admin_login"):
            pwd = st.text_input("Admin password", type="password")
            ok = st.form_submit_button("Log in as admin")
        if ok:
            if hmac.compare_digest(pwd, expected):
                st.session_state.appt_admin = True
                st.rerun()
            else:
                st.error("Incorrect password.")
        return

    if st.button("Log out of admin"):
        st.session_state.appt_admin = False
        st.rerun()

    c1, c2, c3, c4 = st.columns(4)
    day = c1.date_input("Date", value=db.now_ist().date(), key="admin_date")
    use_date = c2.checkbox("Filter by date", value=True)
    status = c3.selectbox("Booking status", ["All"] + STATUSES, key="admin_status")
    search = c4.text_input("Search name or token", key="admin_search")

    # Daily statistics for the selected date
    day_rows = db.admin_appointments(day)
    booked = [r for r in day_rows if r["status"] == "Booked"]
    morning = sum(1 for r in booked if r["session"] == "Morning")
    evening = sum(1 for r in booked if r["session"] == "Evening")
    cancelled = sum(1 for r in day_rows if r["status"] == "Cancelled")

    st.markdown(f"#### Daily statistics for {day:%d %B %Y}")
    m1, m2, m3, m4, m5 = st.columns(5)
    m1.metric("Total booked", len(booked))
    m2.metric("Available capacity", max(db.DAILY_LIMIT - len(booked), 0), help="Maximum is 30 per day")
    m3.metric("Cancelled", cancelled)
    m4.metric("Morning bookings", morning)
    m5.metric("Evening bookings", evening)
    st.bar_chart(pd.DataFrame({"Booked": [morning, evening]}, index=["Morning", "Evening"]))

    free_15 = {}
    intervals = db.fetch_active_intervals(day)
    for sess in db.SESSIONS:
        free_15[sess] = len(db.available_slots(day, sess, 15, intervals, datetime.min))
    st.caption(
        f"Free 15-minute slots: Morning {free_15['Morning']}, Evening {free_15['Evening']}. "
        "Note: the time-based slot count is only meaningful for today's future times."
    )

    # Appointment list
    rows = db.admin_appointments(day if use_date else None, None if status == "All" else status)
    if search.strip():
        q = search.strip().lower()
        rows = [r for r in rows if q in r["token_number"].lower()
                or q in (r.get("patients") or {}).get("full_name", "").lower()]

    st.markdown("#### Appointments")
    if not rows:
        st.info("No appointments match these filters.")
    else:
        st.dataframe(pd.DataFrame([{
            "ID": r["id"],
            "Token": r["token_number"],
            "Patient": (r.get("patients") or {}).get("full_name"),
            "Phone": (r.get("patients") or {}).get("phone"),
            "Date": r["appt_date"],
            "Session": r["session"],
            "Start": _ts(r["start_ts"]).strftime("%I:%M %p"),
            "End": _ts(r["end_ts"]).strftime("%I:%M %p"),
            "Duration (min)": r["duration_minutes"],
            "Status": r["status"],
        } for r in rows]), hide_index=True, use_container_width=True)

        st.markdown("##### Update an appointment")
        options = {
            f"{r['token_number']} · {(r.get('patients') or {}).get('full_name')} · "
            f"{_ts(r['start_ts']):%d %b %I:%M %p}": r["id"]
            for r in rows
        }
        choice = st.selectbox("Appointment", list(options))
        new_status = st.selectbox("New status", STATUSES, key="admin_new_status")
        if st.button("Update status"):
            db.admin_set_status(options[choice], new_status)
            st.success("Status updated.")
            st.rerun()

    with st.expander("All registered patients"):
        patients = db.all_patients()
        if patients:
            st.dataframe(pd.DataFrame(patients), hide_index=True, use_container_width=True)
        else:
            st.caption("No patients registered yet.")
