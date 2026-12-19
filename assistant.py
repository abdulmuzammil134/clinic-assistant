"""Answer patient questions from the clinic's FAQ file.

Retrieval is a small BM25 over the FAQ sections. If Claude is configured the top
sections go to the model, which writes a short answer using only that text.
Without it, the best matching section is returned as-is.
"""
import json
import math
import os
import re
from dataclasses import dataclass
from pathlib import Path

KNOWLEDGE_FILE = Path(__file__).parent / "knowledge" / "faq.md"
DEFAULT_MODEL = "claude-opus-5-5"

STOPWORDS = set("""
a about an and any are as at be by can could do does for from get have how i if in is it
like me much my need of on or our please take that the there this to want we what when
where which who will with would you your
""".split())

BOOKING_WORDS = {"book", "booking", "appointment", "appointments", "slot", "visit", "callback", "schedule"}
EMERGENCY_WORDS = {"bleeding", "swelling", "swollen", "knocked", "unbearable", "severe", "breathing"}

HANDOFF = ("I'm not sure about that one. Leave your number and someone from the front desk "
           "will call you back.")

SYSTEM_PROMPT = """You answer questions for a dental clinic's website chat.

Use only the clinic information you are given. If it doesn't cover the question, say you
don't know and offer a callback from the front desk; set confident to false. Keep answers
to two or three short sentences, friendly and plain.

Never diagnose or suggest treatment for a specific person. For pain, swelling, bleeding or
injury, tell them to call the clinic now, and to go to a hospital emergency department if
it is serious and the clinic is closed.

Set wants_booking to true when the person wants an appointment or a callback."""

REPLY_SCHEMA = {
    "type": "object",
    "properties": {
        "answer": {"type": "string"},
        "confident": {"type": "boolean"},
        "wants_booking": {"type": "boolean"},
    },
    "required": ["answer", "confident", "wants_booking"],
    "additionalProperties": False,
}


@dataclass
class Section:
    title: str
    body: str

    @property
    def text(self):
        return f"{self.title}. {self.body}"


def tokenize(text):
    words = re.findall(r"[a-z0-9]+", text.lower())
    return [w[:-1] if len(w) > 3 and w.endswith("s") else w for w in words if w not in STOPWORDS]


def load_sections(path=KNOWLEDGE_FILE):
    sections, title, lines = [], None, []
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        if line.startswith("## "):
            if title:
                sections.append(Section(title, " ".join(lines).strip()))
            title, lines = line[3:].strip(), []
        elif title and line.strip():
            lines.append(line.strip())
    if title:
        sections.append(Section(title, " ".join(lines).strip()))
    return sections


class Index:
    def __init__(self, sections, k1=1.4, b=0.75):
        self.sections = sections
        self.k1, self.b = k1, b
        # titles count twice; they are the best short description of a section
        self.docs = [tokenize(s.title) * 2 + tokenize(s.body) for s in sections]
        self.avg_len = sum(map(len, self.docs)) / max(len(self.docs), 1)
        df = {}
        for doc in self.docs:
            for term in set(doc):
                df[term] = df.get(term, 0) + 1
        n = len(self.docs)
        self.idf = {t: math.log(1 + (n - f + 0.5) / (f + 0.5)) for t, f in df.items()}

    def search(self, query, limit=3):
        terms = tokenize(query)
        scored = []
        for section, doc in zip(self.sections, self.docs):
            score = 0.0
            for term in terms:
                tf = doc.count(term)
                if tf:
                    norm = tf + self.k1 * (1 - self.b + self.b * len(doc) / self.avg_len)
                    score += self.idf.get(term, 0) * tf * (self.k1 + 1) / norm
            if score > 0:
                scored.append((score, section))
        scored.sort(key=lambda pair: pair[0], reverse=True)
        return scored[:limit]


def claude_enabled():
    mode = os.environ.get("ASSISTANT_MODE", "").lower()
    if mode in ("offline", "claude"):
        return mode == "claude"
    return bool(os.environ.get("ANTHROPIC_API_KEY"))


def ask_claude(question, sections):
    import anthropic

    context = "\n\n".join(f'<section title="{s.title}">\n{s.body}\n</section>' for s in sections)
    client = anthropic.Anthropic()
    response = client.beta.messages.create(
        model=os.environ.get("CLAUDE_MODEL", DEFAULT_MODEL),
        max_tokens=4000,
        betas=["server-side-fallback-2026-07-01"],
        fallbacks="default",
        output_config={"effort": "low", "format": {"type": "json_schema", "schema": REPLY_SCHEMA}},
        system=SYSTEM_PROMPT,
        messages=[{
            "role": "user",
            "content": f"<clinic_info>\n{context}\n</clinic_info>\n\nQuestion: {question}",
        }],
    )
    if response.stop_reason in ("refusal", "max_tokens"):
        return None
    text = next((b.text for b in response.content if b.type == "text"), None)
    return json.loads(text) if text else None


class Assistant:
    def __init__(self, path=KNOWLEDGE_FILE, use_claude=None):
        self.index = Index(load_sections(path))
        self.use_claude = claude_enabled() if use_claude is None else use_claude

    def reply(self, question):
        question = question.strip()[:500]
        words = set(tokenize(question))
        wants_booking = bool(words & BOOKING_WORDS)
        hits = self.index.search(question)

        if words & EMERGENCY_WORDS:
            emergency = next(s for s in self.index.sections if s.title == "Dental emergencies")
            return {"answer": emergency.body, "confident": True, "wants_booking": False,
                    "sources": [emergency.title]}

        if self.use_claude and hits:
            try:
                result = ask_claude(question, [s for _, s in hits])
            except Exception as exc:  # network, auth, rate limit: fall back rather than break the chat
                print(f"Claude call failed, using FAQ text instead: {exc!r}")
                result = None
            if result:
                result["sources"] = [s.title for _, s in hits]
                return result

        if not hits or hits[0][0] < 1.0:
            return {"answer": HANDOFF, "confident": False, "wants_booking": True, "sources": []}

        best = hits[0][1]
        return {"answer": best.body, "confident": True,
                "wants_booking": wants_booking or best.title == "Booking an appointment",
                "sources": [best.title]}
