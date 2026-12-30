"""Appointment data layer: Supabase PostgreSQL access and booking rules."""

import hashlib
import hmac
import logging
import secrets as pysecrets
from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo

import streamlit as st
from supabase import create_client

IST = ZoneInfo("Asia/Kolkata")
DAILY_LIMIT = 30
DURATIONS = [15, 30, 45, 60]
DEFAULT_DURATION = 15  # every appointment uses this length; change it here if needed
SLOT_STEP_MIN = 15
SESSIONS = {
    "Morning": (time(9, 0), time(13, 0)),
    "Evening": (time(18, 0), time(21, 0)),
}
ERROR_MESSAGES = {
    "DAILY_LIMIT": "Sorry! All appointments are booked for this date. Please select another date.",
    "SLOT_UNAVAILABLE": "This time slot is no longer available. Please choose another time.",
    "OUTSIDE_HOURS": "Appointments are only available 9:00 AM to 1:00 PM and 6:00 PM to 9:00 PM.",
    "PAST_SLOT": "This time has already passed. Please choose a later time.",
    "DUPLICATE": "You already have an appointment at this time on this date.",
    "INVALID_DURATION": "Please choose a duration between 15 and 60 minutes.",
}


class AppointmentError(Exception):
    """User-facing error. Its message is safe to display."""


def now_ist():
    return datetime.now(IST).replace(tzinfo=None)


@st.cache_resource
def _client():
    cfg = st.secrets["supabase"]
    return create_client(cfg["url"], cfg["service_key"])


def _db_error(exc, fallback):
    text = str(exc)
    for code, msg in ERROR_MESSAGES.items():
        if code in text:
            return AppointmentError(msg)
    if "no_overlap" in text:
        return AppointmentError(ERROR_MESSAGES["SLOT_UNAVAILABLE"])
    logging.exception("Database error")  # full details go to the server log only
    return AppointmentError(fallback)


# ---------- PIN hashing (PBKDF2, standard library) ----------
def hash_pin(pin):
    salt = pysecrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac("sha256", pin.encode(), salt.encode(), 200_000).hex()
    return f"{salt}${digest}"


def verify_pin(pin, stored):
    salt, _ = stored.split("$", 1)
    return hmac.compare_digest(hash_pin_with_salt(pin, salt), stored)


def hash_pin_with_salt(pin, salt):
    digest = hashlib.pbkdf2_hmac("sha256", pin.encode(), salt.encode(), 200_000).hex()
    return f"{salt}${digest}"


# ---------- patients ----------
def register_patient(full_name, age, gender, phone, email, pin):
    try:
        res = _client().table("patients").insert({
            "full_name": full_name, "age": age, "gender": gender,
            "phone": phone, "email": email, "pin_hash": hash_pin(pin),
        }).execute()
        return res.data[0]
    except Exception as exc:
        if "duplicate" in str(exc).lower() or "unique" in str(exc).lower():
            raise AppointmentError("This phone number is already registered. Please log in instead.")
        raise _db_error(exc, "Registration could not be completed. Please try again.")


def find_patient_by_phone(phone):
    try:
        res = _client().table("patients").select("*").eq("phone", phone).limit(1).execute()
        return res.data[0] if res.data else None
    except Exception as exc:
        raise _db_error(exc, "Login is unavailable right now. Please try again.")


def all_patients():
    res = (_client().table("patients")
           .select("id,full_name,age,gender,phone,email,created_at")
           .order("created_at", desc=True).execute())
    return res.data


# ---------- availability ----------
def fetch_active_intervals(day):
    res = (_client().table("appointments").select("start_ts,end_ts")
           .eq("appt_date", day.isoformat()).eq("status", "Booked").execute())
    return [(datetime.fromisoformat(r["start_ts"]), datetime.fromisoformat(r["end_ts"])) for r in res.data]


def count_active(day):
    res = (_client().table("appointments").select("id", count="exact")
           .eq("appt_date", day.isoformat()).eq("status", "Booked").execute())
    return res.count or 0


def available_slots(day, session, duration, intervals, now):
    open_t, close_t = SESSIONS[session]
    cursor = datetime.combine(day, open_t)
    close_dt = datetime.combine(day, close_t)
    slots = []
    while cursor + timedelta(minutes=duration) <= close_dt:
        end = cursor + timedelta(minutes=duration)
        clash = any(cursor < b_end and b_start < end for b_start, b_end in intervals)
        if cursor > now and not clash:
            slots.append(cursor)
        cursor += timedelta(minutes=SLOT_STEP_MIN)
    return slots


# ---------- booking ----------
def book_appointment(patient_id, day, start, duration):
    try:
        res = _client().rpc("book_appointment", {
            "p_patient_id": patient_id,
            "p_date": day.isoformat(),
            "p_start": start.strftime("%H:%M:%S"),
            "p_duration": duration,
        }).execute()
    except Exception as exc:
        raise _db_error(exc, "The appointment could not be booked. Please try again.")
    row = res.data[0]
    return {
        "appointment_id": row["out_appointment_id"],
        "token": row["out_token"],
        "start": datetime.fromisoformat(row["out_start"]),
        "end": datetime.fromisoformat(row["out_end"]),
    }


def patient_appointments(patient_id):
    res = (_client().table("appointments").select("*")
           .eq("patient_id", patient_id).order("start_ts", desc=True).execute())
    return res.data


def cancel_appointment(appt_id, patient_id):
    """Patients can cancel only their own, active, future appointments."""
    try:
        res = (_client().table("appointments").update({"status": "Cancelled"})
               .eq("id", appt_id).eq("patient_id", patient_id)
               .eq("status", "Booked").gt("start_ts", now_ist().isoformat()).execute())
    except Exception as exc:
        raise _db_error(exc, "The appointment could not be cancelled. Please try again.")
    if not res.data:
        raise AppointmentError("This appointment cannot be cancelled. It may have already started or been cancelled.")


# ---------- admin ----------
def admin_appointments(day=None, status=None):
    q = _client().table("appointments").select("*, patients(full_name, phone, email)").order("start_ts")
    if day is not None:
        q = q.eq("appt_date", day.isoformat())
    if status:
        q = q.eq("status", status)
    return q.execute().data


def admin_set_status(appt_id, status):
    try:
        _client().table("appointments").update({"status": status}).eq("id", appt_id).execute()
    except Exception as exc:
        raise _db_error(exc, "The status could not be updated. Please try again.")
