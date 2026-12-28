# 🩺 MediCare AI – Intelligent Thyroid Medical Assistant

MediCare AI is a Streamlit chatbot that:

- Greets users, asks their name, and keeps the conversation personal and in context
- Answers thyroid and general medical questions using RAG over a trusted knowledge base
- Accepts thyroid reports as PDF, JPG/JPEG, PNG, DOCX or TXT (OCR for scans and images)
- Extracts TSH, T3, T4 and antibody values, compares them with reference ranges, and explains them in plain English
- Collects patient details and generates a downloadable PDF summary report
- Emails the PDF through Gmail using a secure App Password stored in Streamlit Secrets

> **Medical disclaimer:** MediCare AI gives educational information only. It does not diagnose,
> prescribe medicines, or replace a qualified doctor.

## Project structure

```
medicare-ai/
├── app.py                      # Streamlit UI
├── medicare/
│   ├── chatbot.py              # Greetings, name capture, RAG answers, optional OpenAI
│   ├── knowledge.py            # RAG retrieval (FAISS if installed, keyword fallback)
│   ├── report_parser.py        # PDF / image (OCR) / DOCX text extraction and lab parsing
│   ├── analyzer.py             # Reference-range comparison and safe explanations
│   ├── pdf_report.py           # ReportLab PDF generation
│   └── emailer.py              # Gmail SMTP delivery
├── data/thyroid_knowledge.md   # Trusted knowledge base (edit or extend freely)
├── .streamlit/secrets.toml.example
├── requirements.txt
├── packages.txt                # System package: tesseract-ocr (for Streamlit Cloud)
└── README.md
```

## 1. Run locally

Requirements: Python 3.10+ and Tesseract OCR installed on your machine
(Windows: UB Mannheim installer; macOS: `brew install tesseract`; Ubuntu: `sudo apt install tesseract-ocr`).

```bash
git clone https://github.com/<your-username>/medicare-ai.git
cd medicare-ai
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .streamlit/secrets.toml.example .streamlit/secrets.toml   # then fill in your values
streamlit run app.py
```

## 2. Set up Gmail App Password

1. Turn on **2-Step Verification** for your Google account.
2. Go to <https://myaccount.google.com/apppasswords>, create an App Password named "MediCare AI".
3. Copy the 16-character password. Use it in Secrets as `app_password`. Never use your normal Gmail password.

## 3. Push to GitHub

```bash
git init
git add .
git commit -m "Initial commit: MediCare AI"
git branch -M main
git remote add origin https://github.com/<your-username>/medicare-ai.git
git push -u origin main
```

Confirm that `.streamlit/secrets.toml` does **not** appear in GitHub. The `.gitignore` already excludes it.

## 4. Deploy on Streamlit Community Cloud

1. Go to <https://share.streamlit.io> and sign in with GitHub.
2. Click **Create app** → **Deploy a public app from GitHub**.
3. Choose your repository, branch `main`, and main file path `app.py`.
4. Click **Advanced settings** → **Secrets** and paste:

   ```toml
   OPENAI_API_KEY = "sk-your-openai-key"   # optional

   [gmail]
   sender_address = "your.account@gmail.com"
   app_password = "xxxx xxxx xxxx xxxx"
   ```

5. Click **Deploy**. Streamlit installs `requirements.txt` and `packages.txt` (Tesseract) automatically.
6. Future `git push` commits redeploy the app automatically.

## Notes

- **Email:** The report is sent from the configured Gmail sender to the address the user enters.
- **Semantic search:** To enable FAISS and Sentence Transformers, uncomment those lines in `requirements.txt`. They need more memory, so the keyword fallback is used by default.
- **OCR quality:** Clear, high-resolution scans give the best extraction. Always check extracted values against the original report.
- **Reference ranges:** When a report does not state reference ranges, typical adult ranges are used and labelled as such. Laboratory ranges always take priority.
- **Clinical stage:** Not inferred from a standard thyroid panel. It is reported as "not determined" unless a doctor assesses it.
- **Privacy:** Nothing is stored on the server between sessions. Uploaded files and generated PDFs stay in the browser session.

## Extending the knowledge base

Add new `# Heading` sections to `data/thyroid_knowledge.md`. Each section becomes a retrievable chunk.
Restart the app after editing.
