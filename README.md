# clinic-assistant

A website chat assistant for a small clinic. It answers common questions (timings, fees,
treatments, parking) from the clinic's own FAQ, and when someone wants an appointment it
collects their name and number for the front desk to call back.

The clinic in the demo, Maple Dental Studio, is made up. Swap `knowledge/faq.md` for a real
clinic's information and the rest works the same.

![chat](docs/chat.jpg)

## What it does

- Answers from `knowledge/faq.md` only. Each `## heading` in that file is one topic.
- Finds the right topic with a small BM25 search, no vector database needed for an FAQ this size.
- If an Anthropic API key is set, Claude rewrites the matching topics into a short answer. It is
  told to stick to the clinic's text, not to diagnose, and to say when it doesn't know.
- Without a key it still works: it returns the best matching FAQ entry.
- Messages about pain, swelling or bleeding always get the emergency instructions and never go
  to the model.
- Callback requests are saved to SQLite. `/admin` (password protected) lists them, lets the front
  desk mark them called / booked / no answer, and exports a CSV that opens cleanly in Excel.

## Run it

```bash
python -m venv .venv
.venv\Scripts\activate        # source .venv/bin/activate on macOS/Linux
pip install -r requirements.txt
copy .env.example .env        # then edit it
python app.py
```

Open http://localhost:5000 and click **Ask us**. The admin page is http://localhost:5000/admin
(any username, the password from `ADMIN_PASSWORD`).

To use Claude for answers, set `ANTHROPIC_API_KEY`. `CLAUDE_MODEL` picks the model and
`ASSISTANT_MODE=offline` forces FAQ-only answers even when a key is present.

## Tests

```bash
python -m unittest discover -s tests
```

The tests mock the Claude call, so they run offline and cost nothing.

## Before using this for a real clinic

- Put it behind HTTPS and change the admin password; basic auth is fine for a front desk of
  two or three people, not for more.
- Phone numbers are personal data. Agree with the clinic how long leads are kept and add a short
  privacy note under the form.
- Have the clinic read the FAQ answers once. The assistant is only as good as that file.
- WhatsApp would use the same `Assistant.reply()`; only the transport changes.
