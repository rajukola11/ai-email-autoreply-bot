import os
import base64
from email.message import EmailMessage

from dotenv import load_dotenv
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build
from google.auth.transport.requests import Request
from google_auth_oauthlib.flow import InstalledAppFlow
from openai import OpenAI

# -----------------------------
# 1. ENV + OPENAI CLIENT SETUP
# -----------------------------

load_dotenv()

OPENAI_API_KEY = os.getenv("OPENAI_API_KEY")
if not OPENAI_API_KEY:
    raise RuntimeError("OPENAI_API_KEY is not set in .env")

# Your own Gmail + name (for safety + signature)
MY_EMAIL = os.getenv("MY_EMAIL")  # e.g. "yourgmail@gmail.com"
MY_NAME = os.getenv("MY_NAME")    # e.g. "Raju Kola"

client = OpenAI(api_key=OPENAI_API_KEY)

# Gmail API scope: read + send + mark as read
SCOPES = ["https://www.googleapis.com/auth/gmail.modify"]


# -----------------------------
# 2. GMAIL AUTH & SERVICE
# -----------------------------

def get_gmail_service():
    """
    Handles OAuth login for Gmail API.
    Requires a 'credentials.json' file from Google Cloud console.
    Creates/uses 'token.json' for caching login.
    """
    creds = None
    token_path = "token.json"

    if os.path.exists(token_path):
        creds = Credentials.from_authorized_user_file(token_path, SCOPES)

    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            creds.refresh(Request())
        else:
            # Make sure 'credentials.json' is in the same folder as this script
            flow = InstalledAppFlow.from_client_secrets_file("credentials.json", SCOPES)
            creds = flow.run_local_server(port=0)

        with open(token_path, "w") as token_file:
            token_file.write(creds.to_json())

    service = build("gmail", "v1", credentials=creds)
    return service


# -----------------------------
# 3. GMAIL HELPERS
# -----------------------------

def _get_header(headers, name, default=""):
    for h in headers:
        if h.get("name", "").lower() == name.lower():
            return h.get("value", default)
    return default


def _extract_body(payload):
    """
    Extracts plain text body from Gmail message payload.
    Handles multipart / text/plain.
    """
    if "parts" in payload:
        for part in payload["parts"]:
            mime_type = part.get("mimeType", "")
            if mime_type == "text/plain":
                data = part["body"].get("data")
                if data:
                    decoded = base64.urlsafe_b64decode(
                        data.encode("UTF-8")
                    ).decode("utf-8", errors="ignore")
                    return decoded
    # Fallback: single part
    body = payload.get("body", {}).get("data")
    if body:
        decoded = base64.urlsafe_b64decode(
            body.encode("UTF-8")
        ).decode("utf-8", errors="ignore")
        return decoded
    return ""


def get_latest_unread_email(service, user_id="me"):
    """
    Fetch latest unread email in INBOX.
    Returns dict with: id, subject, sender, body
    or None if nothing found.
    """
    results = service.users().messages().list(
        userId=user_id,
        labelIds=["INBOX"],
        q="is:unread",
        maxResults=1,
    ).execute()

    messages = results.get("messages", [])
    if not messages:
        return None

    msg_id = messages[0]["id"]
    msg = service.users().messages().get(
        userId=user_id,
        id=msg_id,
        format="full"
    ).execute()

    payload = msg.get("payload", {})
    headers = payload.get("headers", [])

    subject = _get_header(headers, "Subject")
    sender = _get_header(headers, "From")
    body = _extract_body(payload)

    return {
        "id": msg_id,
        "subject": subject,
        "sender": sender,
        "body": body,
    }


def mark_email_as_read(service, msg_id, user_id="me"):
    """
    Remove UNREAD label from message.
    """
    service.users().messages().modify(
        userId=user_id,
        id=msg_id,
        body={"removeLabelIds": ["UNREAD"]}
    ).execute()


# -----------------------------
# 4. NAME HELPERS
# -----------------------------

def extract_sender_name(sender: str) -> str:
    """
    Extracts a clean first name from the 'From' header.
    Examples:
        'John Doe <john123@gmail.com>' -> 'John'
        'rajukola754@gmail.com' -> 'Rajukola'
    """
    # If format: Name <email@example.com> -> keep only 'Name'
    if "<" in sender and ">" in sender:
        sender = sender.split("<")[0].strip()

    # If it's just an email, take part before @
    if "@" in sender:
        sender = sender.split("@")[0]

    # Remove numbers/special chars, keep letters and spaces
    cleaned = "".join(c if c.isalpha() or c == " " else " " for c in sender)
    cleaned = cleaned.strip()

    if not cleaned:
        return "there"

    # Take first word as name
    first = cleaned.split()[0].capitalize()
    return first or "there"


def get_my_display_name(service):
    """
    Get your display name.

    Priority:
    1. Use MY_NAME from environment if set
    2. Else, derive from MY_EMAIL or Gmail profile email
    """
    # 1) Highest priority: explicit name from .env
    if MY_NAME and MY_NAME.strip():
        return MY_NAME.strip()

    # 2) Fallback to email
    email = None

    if MY_EMAIL:
        email = MY_EMAIL
    else:
        profile = service.users().getProfile(userId="me").execute()
        email = profile.get("emailAddress", "")

    if not email:
        return "Your Name"

    local_part = email.split("@")[0]
    # Convert 'raju.kola_754' -> 'Raju Kola 754'
    username_clean = local_part.replace(".", " ").replace("_", " ").title()
    return username_clean


# -----------------------------
# 5. OPENAI: GENERATE REPLY BODY ONLY
# -----------------------------

def generate_ai_reply(email_text: str, subject: str = "", sender: str = "") -> str:
    """
    Uses OpenAI to generate ONLY the body of a short, professional reply.
    - No greeting
    - No sign-off
    - No name
    """
    sender_name = extract_sender_name(sender)

    prompt = f"""
The following email is from {sender_name}. Write a short, clear, and professional reply BODY only.

Do NOT include:
- Any greeting like "Hi", "Hello", "Dear"
- Any sign-off or signature like "Thanks", "Regards", names, titles, phone numbers, etc.
- Any repetition of the sender's name at the end.

Focus rules:
- Respond directly to the request in 2–6 sentences.
- If the request is unclear, briefly ask for clarification.
- Do NOT repeat the original email verbatim.

SUBJECT: {subject}
EMAIL CONTENT:
{email_text}
"""

    response = client.chat.completions.create(
        model="gpt-4o-mini",
        messages=[
            {"role": "system", "content": "You write concise, professional email replies."},
            {"role": "user", "content": prompt},
        ],
        max_tokens=220,
        temperature=0.3,
    )

    reply_text = response.choices[0].message.content.strip()
    return reply_text


# -----------------------------
# 6. SENDING REPLY VIA GMAIL
# -----------------------------

def create_email_message(to_email: str, subject: str, body_text: str) -> str:
    """
    Create raw email base64-encoded for Gmail API.
    """
    msg = EmailMessage()
    msg["To"] = to_email
    msg["Subject"] = f"Re: {subject}" if not subject.lower().startswith("re:") else subject
    msg.set_content(body_text)

    raw_bytes = base64.urlsafe_b64encode(msg.as_bytes())
    raw_str = raw_bytes.decode("utf-8")
    return raw_str


def send_email(service, raw_message: str, user_id: str = "me"):
    """
    Sends email using Gmail API.
    """
    message_body = {"raw": raw_message}
    sent_message = service.users().messages().send(
        userId=user_id,
        body=message_body
    ).execute()
    return sent_message


# -----------------------------
# 7. UTILS / TEST / FILTERS
# -----------------------------

def run_test_mode():
    """
    Simple local test: no Gmail, just test AI reply.
    """
    test_email = (
        "Hi, can you send me the updated project report by tomorrow? "
        "Also, let me know if there were any major issues."
    )
    print("=== TEST EMAIL ===")
    print(test_email)
    print("\n=== AI GENERATED BODY ===")
    reply = generate_ai_reply(test_email, subject="Project report", sender="client@example.com")
    print(reply)


def should_skip_sender(sender: str) -> bool:
    """
    Basic safety checks to avoid dumb replies.
    """
    sender_lower = sender.lower()

    # Skip no-reply style senders
    if "no-reply" in sender_lower or "noreply" in sender_lower:
        print("[INFO] Skipping no-reply sender:", sender)
        return True

    # Skip replying to yourself (if MY_EMAIL set)
    if MY_EMAIL:
        pure_sender = sender
        if "<" in sender and ">" in sender:
            pure_sender = sender.split("<")[1].split(">")[0].strip()

        if pure_sender.lower() == MY_EMAIL.lower():
            print("[INFO] Skipping email from self:", sender)
            return True

    return False


# -----------------------------
# 8. MAIN FLOW (LIVE MODE)
# -----------------------------

def run_live_mode(send_actual_reply: bool = False):
    """
    Live mode:
    - Read latest unread email from Gmail
    - Generate AI reply BODY only
    - Add greeting + your signature in Python
    - (Optionally) send reply using Gmail API
    """
    service = get_gmail_service()

    email_data = get_latest_unread_email(service)
    if not email_data:
        print("No unread emails found in INBOX.")
        return

    print("=== LATEST UNREAD EMAIL ===")
    print(f"From   : {email_data['sender']}")
    print(f"Subject: {email_data['subject']}")
    print("\n--- BODY START ---")
    print(email_data["body"][:2000])  # truncate long emails
    print("--- BODY END ---\n")

    if should_skip_sender(email_data["sender"]):
        # Still mark it as read so we don't keep hitting it
        mark_email_as_read(service, email_data["id"])
        return

    # Clean sender name for greeting
    sender_name = extract_sender_name(email_data["sender"])

    # 1) Generate reply BODY only (no greeting / signature)
    reply_body = generate_ai_reply(
        email_text=email_data["body"],
        subject=email_data["subject"],
        sender=email_data["sender"],
    )

    # 2) Build greeting + signature from your env/email (auto)
    greeting = f"Hi {sender_name},\n\n"
    my_display_name = get_my_display_name(service)
    signature = f"\n\nBest regards,\n{my_display_name}"

    # 3) Final reply = greeting + body + signature
    final_reply = greeting + reply_body.strip() + signature

    print("=== AI GENERATED REPLY (PREVIEW) ===")
    print(final_reply)
    print("====================================")

    if not send_actual_reply:
        print("\n[DRY RUN] Not sending email. Set send_actual_reply=True to actually send.")
        return

    # Extract email address from "Name <email@domain>"
    sender_field = email_data["sender"]
    to_email = sender_field
    if "<" in sender_field and ">" in sender_field:
        to_email = sender_field.split("<")[1].split(">")[0].strip()

    raw_msg = create_email_message(
        to_email=to_email,
        subject=email_data["subject"],
        body_text=final_reply,
    )

    sent = send_email(service, raw_msg)
    print("\nEmail sent. Gmail message ID:", sent.get("id"))

    # Mark original as read so we don't reply again
    mark_email_as_read(service, email_data["id"])
    print("Original email marked as read.")


if __name__ == "__main__":
    # 1) Local test (no Gmail)
    # run_test_mode()

    # 2) Live test without sending (safe)
    # run_live_mode(send_actual_reply=False)

    # 3) Actually send reply (be careful)
    run_live_mode(send_actual_reply=True)
