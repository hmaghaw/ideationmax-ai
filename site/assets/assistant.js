// "Ask our AI assistant": a PolyDial agent visitors can call, ask to call them back, or chat with by text.
// Settings come from window.IDEATIONMAX_ASSISTANT (assets/config.js, generated from .env in the container):
//   phone     PolyDial agent number to call (shows "Call the assistant")
//   callback  true when the server proxies /assistant/callback to PolyDial (shows "Have it call you")
//   chat      true when the server proxies /assistant/chat to PolyDial (shows the text chat)
// With none of them set, nothing is shown.
(() => {
  const cfg = window.IDEATIONMAX_ASSISTANT || {};
  const phone = (cfg.phone || '').trim();
  const hasCallback = cfg.callback === true;
  const hasChat = cfg.chat === true;
  if (!phone && !hasCallback && !hasChat) return;

  const tel = phone.replace(/[^\d+]/g, '');
  const el = (tag, attrs = {}, ...kids) => {
    const n = document.createElement(tag);
    Object.entries(attrs).forEach(([k, v]) => {
      if (k === 'class') n.className = v;
      else if (k === 'text') n.textContent = v;
      else n.setAttribute(k, v);
    });
    kids.flat().forEach((k) => k && n.append(k));
    return n;
  };

  // ----- Launcher button -----
  const launcher = el('button', { class: 'ai-launcher', type: 'button', 'aria-expanded': 'false', 'aria-controls': 'ai-panel' },
    el('span', { class: 'ai-launcher-dot', 'aria-hidden': 'true' }),
    el('span', { text: 'Ask our AI assistant' }));

  // ----- Panel -----
  const panel = el('section', { class: 'ai-panel', id: 'ai-panel', role: 'dialog', 'aria-label': 'IdeationMax AI assistant', hidden: '' });
  const close = el('button', { class: 'ai-close', type: 'button', 'aria-label': 'Close' }, '×');
  panel.append(el('header', { class: 'ai-head' },
    el('div', {},
      el('p', { class: 'ai-title', text: 'IdeationMax AI assistant' }),
      el('p', { class: 'ai-sub', text: 'Powered by PolyDial · speaks 52+ languages' })),
    close));

  const body = el('div', { class: 'ai-body' });
  panel.append(body);
  body.append(el('p', { class: 'ai-intro', text: 'Ask about a demo, our AI proof of concept offer, or your project, by voice or by text.' }));

  // Voice: call the agent
  if (tel) {
    body.append(el('div', { class: 'ai-block' },
      el('p', { class: 'ai-label', text: 'Talk to it now' }),
      el('a', { class: 'btn btn-brass ai-wide', href: `tel:${tel}` }, `Call the assistant: ${phone}`),
      el('p', { class: 'ai-note', text: 'Answers any time, in your language.' })));
  }

  // Text chat
  if (hasChat) {
    const log = el('div', { class: 'ai-log', 'aria-live': 'polite' });
    const input = el('input', { name: 'message', autocomplete: 'off', maxlength: '1000', placeholder: 'Type your question…', 'aria-label': 'Your message' });
    const send = el('button', { class: 'btn btn-primary', type: 'submit' }, 'Send');
    const form = el('form', { class: 'ai-chat-form' }, input, send);
    const messages = [];
    const add = (role, text) => {
      log.append(el('p', { class: `ai-msg ai-${role}`, text }));
      log.scrollTop = log.scrollHeight;
    };
    add('assistant', 'Hi! I can tell you about our services, a demo, or the AI proof of concept offer. What would you like to know?');
    form.addEventListener('submit', async (e) => {
      e.preventDefault();
      const text = input.value.trim();
      if (!text) return;
      input.value = '';
      add('user', text);
      messages.push({ role: 'user', content: text });
      send.disabled = true;
      const typing = el('p', { class: 'ai-msg ai-assistant ai-typing', text: '…' });
      log.append(typing);
      try {
        const r = await fetch('/assistant/chat', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ messages: messages.slice(-12), page: location.pathname }),
        });
        if (!r.ok) throw new Error(r.status);
        const j = await r.json();
        const reply = String(j.reply || j.message || '').trim() || 'Sorry, I have no answer for that. Please call or email us.';
        typing.remove();
        add('assistant', reply);
        messages.push({ role: 'assistant', content: reply });
      } catch (err) {
        typing.remove();
        add('assistant', tel ? `Sorry, the chat isn't available right now. You can call our assistant at ${phone}.` : "Sorry, the chat isn't available right now. Please use the contact details on this page.");
      }
      send.disabled = false;
      input.focus();
    });
    body.append(el('div', { class: 'ai-block' }, el('p', { class: 'ai-label', text: 'Chat by text' }), log, form));
  }

  // Voice: callback
  if (hasCallback) {
    const status = el('p', { class: 'ai-status', role: 'status' });
    const form = el('form', { class: 'ai-form', novalidate: '' },
      el('label', {}, el('span', { text: 'Your name' }), el('input', { name: 'name', autocomplete: 'name', required: '', maxlength: '80' })),
      el('label', {}, el('span', { text: 'Phone number' }), el('input', { name: 'phone', type: 'tel', autocomplete: 'tel', required: '', maxlength: '25', placeholder: '+1 416 555 0123' })),
      el('label', { class: 'ai-check' }, el('input', { name: 'consent', type: 'checkbox', required: '' }),
        el('span', { text: 'I agree to receive one call from the IdeationMax AI assistant at this number.' })),
      el('button', { class: 'btn btn-primary ai-wide', type: 'submit' }, 'Have it call me'),
      status);
    form.addEventListener('submit', async (e) => {
      e.preventDefault();
      const data = Object.fromEntries(new FormData(form));
      const digits = String(data.phone || '').replace(/[^\d+]/g, '');
      if (!data.name || digits.replace('+', '').length < 10 || !data.consent) {
        status.textContent = 'Please add your name, a full phone number, and tick the box.';
        return;
      }
      form.querySelector('button').disabled = true;
      status.textContent = 'Requesting the call…';
      try {
        const r = await fetch('/assistant/callback', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ name: data.name, phone: digits, consent: true, source: location.pathname }),
        });
        if (!r.ok) throw new Error(r.status);
        status.textContent = 'Done. The assistant will call you in a moment.';
      } catch (err) {
        status.textContent = tel ? `That didn't work. Please call ${phone} instead.` : "That didn't work. Please use the contact details on this page.";
        form.querySelector('button').disabled = false;
      }
    });
    body.append(el('details', { class: 'ai-block ai-details' }, el('summary', { class: 'ai-label', text: 'Or have it call you' }), form));
  }

  // ----- Open / close -----
  const setOpen = (open) => {
    panel.hidden = !open;
    launcher.setAttribute('aria-expanded', String(open));
    launcher.classList.toggle('open', open);
    if (open) (panel.querySelector('input, a.btn') || close).focus();
  };
  launcher.addEventListener('click', () => setOpen(panel.hidden));
  close.addEventListener('click', () => { setOpen(false); launcher.focus(); });
  document.addEventListener('keydown', (e) => { if (e.key === 'Escape' && !panel.hidden) { setOpen(false); launcher.focus(); } });
  document.querySelectorAll('[data-open-assistant]').forEach((b) => {
    b.hidden = false;
    b.addEventListener('click', (e) => { e.preventDefault(); setOpen(true); });
  });

  document.body.append(panel, launcher);
})();
