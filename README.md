# AI Email Autoreply Bot ✉️🤖

A Python automation that connects to your Gmail inbox, detects new unread emails, generates a smart LLM-based reply, and sends it back automatically. Built using Gmail API + OpenAI.

Perfect for handling support emails, daily inbox tasks, or building advanced AI-driven productivity workflows.

---

## 🚀 Features

- Automatically checks Gmail for unread messages
- AI-generated reply using OpenAI (GPT-4o-mini)
- Uses context from email subject & body
- Greets sender by clean name (no numbers/emails)
- Replies once → marks original as read
- Safe checks (ignore no-reply and self emails)
- Supports 24/7 cloud deployment

---

## 🛠️ Tech Stack

| Service / Tool | Purpose |
|----------------|---------|
| Python 3.10+    | Main logic |
| Gmail API       | Read + send emails |
| OpenAI API      | Generate response |
| Cron (Linux)    | Automation scheduling |

---

## 📌 Prerequisites

Before running this project:

1. Python 3.10+ installed
2. Google Cloud Project with Gmail API enabled  
3. OpenAI API key

---

## 🔐 Environment Variables

Create a `.env` file:

```env
OPENAI_API_KEY=your_openai_api_key
MY_EMAIL=your_gmail_address
MY_NAME=Your Name
