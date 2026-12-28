"""Conversational logic for MediCare AI.

Answers are grounded in the trusted knowledge base (RAG). If an OpenAI API key
is configured in Streamlit Secrets, the retrieved context is passed to the LLM
for a more natural answer; otherwise the best matching section is returned.
"""

import re

from medicare.knowledge import KnowledgeBase

SAFETY_NOTE = (
    "This is general information only and not a substitute for medical advice. "
    "Please talk with a qualified doctor about your health."
)

SYSTEM_PROMPT = (
    "You are MediCare AI, a friendly thyroid and general health information assistant. "
    "Use simple, grammatically correct English. Use only the provided context for medical facts. "
    "Never give a definitive diagnosis and never prescribe medicines or doses. "
    "Encourage the user to consult a qualified doctor for personal medical decisions. "
    "Keep answers short and clear."
)


class MediCareChatbot:
    def __init__(self, kb: KnowledgeBase, openai_api_key: str | None = None):
        self.kb = kb
        self.openai_api_key = openai_api_key

    # ---------- helpers ----------
    @staticmethod
    def is_greeting(text):
        return bool(re.match(r"^\s*(hi|hello|hey|good (morning|afternoon|evening)|namaste)\b", text.lower()))

    @staticmethod
    def extract_name(text):
        m = re.search(r"(?:my name is|i am|i'm|this is|call me)\s+([A-Za-z][A-Za-z\-']{1,30})", text, re.I)
        if m:
            return m.group(1).strip().title()
        stripped = text.strip()
        if re.fullmatch(r"[A-Za-z][A-Za-z\-']{1,30}", stripped):
            return stripped.title()
        return None

    @staticmethod
    def is_thanks(text):
        return bool(re.search(r"\b(thanks|thank you|thx)\b", text.lower()))

    def _llm_answer(self, question, context_chunks, history, name):
        from openai import OpenAI

        client = OpenAI(api_key=self.openai_api_key)
        context = "\n\n".join(f"[{c['title']}]\n{c['text']}" for c in context_chunks)
        messages = [{"role": "system", "content": SYSTEM_PROMPT}]
        if name:
            messages.append({"role": "system", "content": f"The user's name is {name}."})
        messages.append({"role": "system", "content": f"Context:\n{context}"})
        messages.extend(history[-6:])
        messages.append({"role": "user", "content": question})
        response = client.chat.completions.create(
            model="gpt-4o-mini", messages=messages, temperature=0.3
        )
        return response.choices[0].message.content.strip()

    # ---------- main entry ----------
    def respond(self, user_text, state, history):
        """state: dict with keys 'name' (str or None) and 'awaiting_name' (bool)."""
        text = user_text.strip()
        name = state.get("name")

        if state.get("awaiting_name"):
            captured = self.extract_name(text)
            if captured:
                state["name"] = captured
                state["awaiting_name"] = False
                return (
                    f"Nice to meet you, {captured}! I am MediCare AI. I can explain thyroid "
                    "conditions, blood test terms such as TSH, T3 and T4, and analyze your thyroid "
                    "report. What would you like to know today?"
                )
            state["awaiting_name"] = False  # user did not give a name; move on

        if self.is_greeting(text):
            if name:
                return f"Hello again, {name}! How can I help you with your thyroid health today?"
            state["awaiting_name"] = True
            return (
                "Hi there, welcome to MediCare AI! I can help with thyroid information and "
                "explain your thyroid test reports. May I know your name?"
            )

        if self.is_thanks(text):
            who = f", {name}" if name else ""
            return f"You are welcome{who}! Feel free to ask anything else about thyroid health."

        if re.search(r"\b(my name|who am i)\b", text.lower()):
            return f"Your name is {name}." if name else "I do not know your name yet. You can tell me."

        chunks = self.kb.search(text, k=3)
        if not chunks:
            return (
                "I am sorry, I do not have reliable information about that in my thyroid "
                "knowledge base. I can help with thyroid glands, hypothyroidism, hyperthyroidism, "
                "TSH, T3, T4, thyroid symptoms, or thyroid blood tests. " + SAFETY_NOTE
            )

        if self.openai_api_key:
            try:
                return self._llm_answer(text, chunks, history, name) + "\n\n" + SAFETY_NOTE
            except Exception:
                pass  # fall back to retrieved text below

        best = chunks[0]
        prefix = f"{name}, " if name else ""
        body = best["text"]
        if len(chunks) > 1:
            body += f"\n\nYou may also find this helpful: **{chunks[1]['title']}** — {chunks[1]['text'].split('. ')[0]}."
        return f"{prefix}here is some information about **{best['title']}**:\n\n{body}\n\n{SAFETY_NOTE}"
