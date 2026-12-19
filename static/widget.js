const chat = document.getElementById('chat');
const toggle = document.getElementById('chat-toggle');
const messages = document.getElementById('messages');
const askForm = document.getElementById('ask-form');
const leadForm = document.getElementById('lead-form');
const input = document.getElementById('question');
let lastQuestion = '';

function openChat(open) {
  chat.hidden = !open;
  toggle.setAttribute('aria-expanded', String(open));
  if (open) input.focus();
}

toggle.addEventListener('click', () => openChat(chat.hidden));
document.getElementById('chat-close').addEventListener('click', () => openChat(false));

function addMessage(text, who) {
  const div = document.createElement('div');
  div.className = `msg ${who}`;
  div.textContent = text;
  messages.appendChild(div);
  messages.scrollTop = messages.scrollHeight;
  return div;
}

async function post(url, body) {
  const res = await fetch(url, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(data.error || 'Something went wrong. Please try again.');
  return data;
}

askForm.addEventListener('submit', async (e) => {
  e.preventDefault();
  const text = input.value.trim();
  if (!text) return;
  lastQuestion = text;
  input.value = '';
  addMessage(text, 'user');
  const pending = addMessage('…', 'bot');
  try {
    const reply = await post('/api/chat', { message: text });
    pending.textContent = reply.answer;
    if (reply.wants_booking) {
      leadForm.hidden = false;
      messages.scrollTop = messages.scrollHeight;
    }
  } catch (err) {
    pending.textContent = err.message;
  }
});

leadForm.addEventListener('submit', async (e) => {
  e.preventDefault();
  const form = new FormData(leadForm);
  try {
    const res = await post('/api/lead', { ...Object.fromEntries(form), question: lastQuestion });
    addMessage(res.message, 'bot');
    leadForm.reset();
    leadForm.hidden = true;
  } catch (err) {
    addMessage(err.message, 'bot');
  }
});
