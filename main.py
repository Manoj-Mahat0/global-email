# main.py
import streamlit as st
import pandas as pd
import io
import os
import time
import threading
import queue
import smtplib
import re
from html import unescape
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from typing import Dict, Any

# -----------------------
# DEFAULT SMTP CONFIG
# -----------------------
DEFAULT_SMTP = {
    "host": os.getenv("SMTP_HOST", "mail.edigitalindian.com"),
    "port": int(os.getenv("SMTP_PORT", 465)),
    "user": os.getenv("SMTP_USER", "noreply@edigitalindian.com"),
    "password": os.getenv("SMTP_PASSWORD", "o^75;}8s1Q.(&TYI"),
    "use_starttls": os.getenv("SMTP_USE_STARTTLS", "False").lower() in ("1", "true", "yes"),
    "from_email": os.getenv("CONTACT_TO_EMAIL", "noreply@edigitalindian.com")
}

# -----------------------
# Helpers
# -----------------------

def enrich_row(row: Dict[str, Any]) -> Dict[str, Any]:
    """Return a dict with safe values and convenience fields like 'name'."""
    out = {}
    for k, v in row.items():
        out[k] = "" if pd.isna(v) else v
    # add convenience combined name
    first = str(out.get("first_name", "") or "")
    last = str(out.get("last_name", "") or "")
    full = (first + " " + last).strip()
    out["name"] = full
    return out


def safe_format(template: str, row: Dict[str, Any]) -> str:
    """Safely replace placeholders like {first_name}, {company}, {name}."""
    if template is None:
        return ""
    try:
        data = enrich_row(row)
        return template.format(**data)
    except Exception:
        out = str(template)
        data = enrich_row(row)
        for k, v in data.items():
            out = out.replace("{" + str(k) + "}", "" if pd.isna(v) else str(v))
        return out


def html_to_plain(html: str) -> str:
    """Convert simple HTML to plain text as a fallback.

    This is intentionally simple (regex-based) to avoid extra dependencies.
    It will remove tags and unescape HTML entities.
    """
    if not html:
        return ""
    # remove script/style blocks
    html = re.sub(r"<script.*?>.*?</script>", "", html, flags=re.DOTALL | re.IGNORECASE)
    html = re.sub(r"<style.*?>.*?</style>", "", html, flags=re.DOTALL | re.IGNORECASE)
    # replace common block tags with newlines
    html = re.sub(r"</(?:p|div|h[1-6]|li|br|tr)>", "\n", html, flags=re.IGNORECASE)
    # remove all other tags
    text = re.sub(r"<[^>]+>", "", html)
    # unescape HTML entities and collapse whitespace
    text = unescape(text)
    text = re.sub(r"\n\s+", "\n", text)
    text = re.sub(r"[ \t]{2,}", " ", text)
    return text.strip()


def send_email_smtp(smtp_cfg, to_email, subject, plain_body=None, html_body=None, timeout=30):
    """Send an email via SMTP. HTML is used as the primary body when provided.

    If html_body is present we will attach both plain and html parts (multipart/alternative)
    where the HTML part is the *richer* version. If plain_body is not provided we
    automatically derive a simple plain-text fallback from the HTML.
    """
    # Build multipart/alternative message
    msg = MIMEMultipart("alternative")
    msg["From"] = smtp_cfg.get("from_email") or smtp_cfg.get("user")
    msg["To"] = to_email
    msg["Subject"] = subject or ""

    # If user provided only HTML, create a plain fallback
    if html_body and not plain_body:
        plain_body = html_to_plain(html_body)

    # Attach plain first, then HTML (email clients pick the last part they support)
    part1 = MIMEText(plain_body or "", "plain")
    msg.attach(part1)
    if html_body:
        part2 = MIMEText(html_body, "html")
        msg.attach(part2)

    host = smtp_cfg["host"]
    port = int(smtp_cfg["port"])
    user = smtp_cfg["user"]
    password = smtp_cfg["password"]
    use_starttls = smtp_cfg.get("use_starttls", False)

    if port == 465:
        server = smtplib.SMTP_SSL(host, port, timeout=timeout)
    else:
        server = smtplib.SMTP(host, port, timeout=timeout)
        if use_starttls:
            server.starttls()

    if user and password:
        server.login(user, password)
    server.sendmail(msg["From"], to_email, msg.as_string())
    server.quit()

# -----------------------
# Streamlit UI
# -----------------------
st.set_page_config(page_title="Bulk Email Sender", layout="wide")
st.title("📧 Bulk Email Sender (HTML-primary)")

# Sidebar SMTP Config
st.sidebar.header("SMTP Configuration")
smtp_host = st.sidebar.text_input("SMTP Host", value=DEFAULT_SMTP["host"])
smtp_port = st.sidebar.number_input("SMTP Port", value=DEFAULT_SMTP["port"])
smtp_user = st.sidebar.text_input("SMTP User", value=DEFAULT_SMTP["user"])
smtp_password = st.sidebar.text_input("SMTP Password", value=DEFAULT_SMTP["password"], type="password")
smtp_use_starttls = st.sidebar.checkbox("Use STARTTLS (for ports like 587)", value=DEFAULT_SMTP["use_starttls"])
smtp_from_email = st.sidebar.text_input("From Email", value=DEFAULT_SMTP["from_email"])

smtp_cfg = {
    "host": smtp_host,
    "port": int(smtp_port),
    "user": smtp_user,
    "password": smtp_password,
    "use_starttls": smtp_use_starttls,
    "from_email": smtp_from_email
}

# CSV Upload
uploaded = st.file_uploader("Upload CSV", type=["csv", "txt"])

if uploaded is not None:
    try:
        df = pd.read_csv(uploaded)
    except Exception:
        uploaded.seek(0)
        df = pd.read_csv(io.StringIO(uploaded.getvalue().decode("utf-8", errors="ignore")))
    st.write("### Preview (first 20 rows)")
    st.dataframe(df.head(20))
else:
    df = pd.DataFrame()

email_subject = st.text_input("Subject template", value="Hello {first_name}, update from {company}")
# Keep plain text field optional but not required. If user says they will use HTML only they can leave this blank.
email_plain = st.text_area("Plain text template (optional)", height=120,
                          value="")
email_html = st.text_area("HTML template (preferred)", height=260,
                          value="<p>Hi <b>{first_name} {last_name}</b>,</p><p>This is an update for <i>{company}</i>.</p>")


if not df.empty:
    preview = df.iloc[0].to_dict()
    st.write("**To:**", preview.get("email", ""))
    st.write("**Subject preview:**", safe_format(email_subject, preview))
    st.markdown("**Plain preview:**")
    # show plain preview: if user left it empty, generate from html
    plain_preview = safe_format(email_plain, preview) if email_plain.strip() else html_to_plain(safe_format(email_html, preview))
    st.code(plain_preview)
    st.markdown("**HTML preview:**")
    st.code(safe_format(email_html, preview))
else:
    st.write("Upload CSV to preview personalized messages.")

# Buttons & UI placeholders
st.markdown("---")
col1, col2 = st.columns([1, 3])
with col1:
    start_button = st.button("🚀 Start Sending Emails")


log_box = st.empty()
progress_bar = st.progress(0)

if "last_results" not in st.session_state:
    st.session_state["last_results"] = []


# Sending logic (queue + background worker)
if start_button:
    if df.empty or "email" not in df.columns:
        st.error("Please upload a CSV with at least the 'email' column.")
    else:
        total = len(df)
        st.info(f"Starting to send {total} emails...")

        q = queue.Queue()

        def worker_send_emails(dataframe):
            for idx, row in dataframe.iterrows():
                r = dict(row)
                log_entry = {
                    "index": int(idx),
                    "email": r.get("email", ""),
                    "first_name": r.get("first_name", ""),
                    "last_name": r.get("last_name", ""),
                    "company": r.get("company", "")
                }
                try:
                    to_email = r.get("email")
                    if not to_email or str(to_email).strip() == "":
                        raise ValueError("Missing email address.")
                    subject = safe_format(email_subject, r)
                    # prefer html_body; derive plain_body if empty
                    html_body = safe_format(email_html, r)
                    plain_body = safe_format(email_plain, r) if email_plain.strip() else html_to_plain(html_body)
                    send_email_smtp(smtp_cfg, to_email, subject, plain_body, html_body)
                    log_entry["status"] = "sent"
                except Exception as e:
                    log_entry["status"] = "error"
                    log_entry["error"] = str(e)
                q.put(log_entry)
                time.sleep(0.1)
            q.put(None)

        worker_thread = threading.Thread(target=worker_send_emails, args=(df.copy(),), daemon=True)
        worker_thread.start()

        results = []
        progress_bar.progress(0)
        while True:
            try:
                item = q.get(timeout=0.5)
            except queue.Empty:
                if not worker_thread.is_alive():
                    break
                else:
                    continue

            if item is None:
                break

            results.append(item)
            progress = int(len(results) * 100 / total) if total else 100
            progress_bar.progress(progress)
            # show latest 20 rows
            try:
                log_box.dataframe(pd.DataFrame(results).tail(20))
            except Exception:
                log_box.write(pd.DataFrame(results).tail(20))

        progress_bar.progress(100)
        sent = sum(1 for r in results if r.get("status") == "sent")
        failed = len(results) - sent
        st.success(f"Finished: {sent} sent, {failed} failed.")
        log_box.dataframe(pd.DataFrame(results))
        st.session_state["last_results"] = results

        if results:
            df_logs = pd.DataFrame(results)
            csv_bytes = df_logs.to_csv(index=False).encode("utf-8")

