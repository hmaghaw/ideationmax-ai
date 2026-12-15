// IdeationMax AI assistant widget: chat by text, talk by voice, book a call or demo, or call by phone.
// A live showcase of what PolyDial does for a business. Talks only to this site's own /api/ (see assistant/).
// Reads /api/config to find which features are on; if the assistant service isn't running, nothing is shown.
(() => {
  const el = (tag, attrs = {}, ...kids) => {
    const n = document.createElement(tag);
    Object.entries(attrs).forEach(([k, v]) => {
      if (v === false || v == null) return;
      if (k === 'class') n.className = v;
      else if (k === 'text') n.textContent = v;
      else n.setAttribute(k, v === true ? '' : v);
    });
    kids.flat().forEach((k) => k != null && n.append(k));
    return n;
  };
  const SR = window.SpeechRecognition || window.webkitSpeechRecognition;
  const LANGS = [
    ['en-US', 'English'], ['fr-FR', 'Français'], ['es-ES', 'Español'], ['ar-EG', 'العربية'], ['pt-BR', 'Português'],
    ['de-DE', 'Deutsch'], ['it-IT', 'Italiano'], ['hi-IN', 'हिन्दी'], ['zh-CN', '中文'], ['ur-PK', 'اردو'], ['tl-PH', 'Tagalog'],
  ];
  const svg = (d) => {
    const n = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
    n.setAttribute('width', '22'); n.setAttribute('height', '22'); n.setAttribute('viewBox', '0 0 24 24');
    n.setAttribute('fill', 'none'); n.setAttribute('stroke', 'currentColor'); n.setAttribute('stroke-width', '2.2');
    n.setAttribute('stroke-linecap', 'round'); n.setAttribute('aria-hidden', 'true');
    n.innerHTML = d;
    return n;
  };
  const MIC = '<rect x="9" y="3" width="6" height="12" rx="3"/><path d="M5 11a7 7 0 0 0 14 0M12 18v3"/>';
  const CHAT = '<path d="M4 5h16v11H9l-5 4z" stroke-linejoin="round"/>';
  const STARTERS = ['What could AI do for my business?', 'Can I hear a voice agent demo?', 'Book a call with Hany'];
  const KINDS = [['intro_call', 'Intro call'], ['demo', 'PolyDial / AI demo'], ['poc', 'AI proof of concept discussion']];

  const start = async () => {
    let cfg;
    try {
      const r = await fetch('/api/config', { headers: { Accept: 'application/json' } });
      if (!r.ok) return;
      cfg = await r.json();
    } catch (e) { return; }
    if (!cfg.chat && !cfg.booking && !cfg.phone) return;
    const voiceOk = cfg.voice && !!SR && 'speechSynthesis' in window;

    // ---------- shell ----------
    const launcher = el('button', { class: 'ai-launcher', type: 'button', 'aria-expanded': 'false', 'aria-controls': 'ai-panel' },
      svg(cfg.chat && voiceOk ? MIC : CHAT), el('span', { class: 'ai-launcher-dot', 'aria-hidden': 'true' }),
      el('span', { class: 'ai-launcher-text', text: cfg.chat ? 'Ask our AI assistant' : 'Book a call' }));
    const panel = el('section', { class: 'ai-panel', id: 'ai-panel', role: 'dialog', 'aria-label': 'IdeationMax AI assistant', hidden: true });
    const close = el('button', { class: 'ai-close', type: 'button', 'aria-label': 'Close assistant' }, '×');
    panel.append(el('header', { class: 'ai-head' },
      el('div', {}, el('p', { class: 'ai-title', text: 'IdeationMax AI assistant' }),
        el('p', { class: 'ai-sub', text: 'A live PolyDial demo: ask by text or voice, book a call' })), close));

    const tabs = el('div', { class: 'ai-tabs', role: 'tablist' });
    const body = el('div', { class: 'ai-body' });
    panel.append(tabs, body);
    const views = {};
    const addTab = (id, label) => {
      const b = el('button', { class: 'ai-tab', type: 'button', role: 'tab', 'aria-selected': 'false', 'data-tab': id }, label);
      const v = el('div', { class: 'ai-view', role: 'tabpanel', hidden: true });
      tabs.append(b); body.append(v); views[id] = { b, v };
      b.addEventListener('click', () => show(id));
      return v;
    };
    const show = (id) => Object.entries(views).forEach(([k, { b, v }]) => {
      b.setAttribute('aria-selected', String(k === id));
      v.hidden = k !== id;
      if (k === id && k === 'book') loadSlots();
    });

    // ---------- chat ----------
    let history = [];
    try { history = JSON.parse(sessionStorage.getItem('imx-chat') || '[]'); } catch (e) { history = []; }
    let speakReplies = false;
    let ask = null; // set below when chat is on: ask(text, mode)
    let talk = null; // set below when voice is on: starts listening
    let lang = navigator.language || 'en-US';
    if (!LANGS.some(([c]) => c === lang)) lang = (LANGS.find(([c]) => c.slice(0, 2) === lang.slice(0, 2)) || LANGS[0])[0];

    if (cfg.chat) {
      const v = addTab('chat', voiceOk ? 'Chat or talk' : 'Chat');
      const log = el('div', { class: 'ai-log', 'aria-live': 'polite' });
      const input = el('input', { name: 'message', autocomplete: 'off', maxlength: '1000', placeholder: 'Ask about a demo, the offer, our work…', 'aria-label': 'Your message' });
      const send = el('button', { class: 'btn btn-primary', type: 'submit' }, 'Send');
      const form = el('form', { class: 'ai-chat-form' }, input, send);
      const add = (role, text, booking) => {
        const p = el('div', { class: `ai-msg ai-${role}` }, el('p', { text }));
        if (booking) {
          p.append(el('a', { class: 'ai-ics', href: `/api/bookings/${encodeURIComponent(booking.id)}.ics`, download: 'ideationmax-booking.ics' }, `Add this booking (${booking.kind_label}) to your calendar`));
        }
        log.append(p);
        log.scrollTop = log.scrollHeight;
      };
      add('assistant', 'Hi! I can tell you about IdeationMax, our founder, our work and the AI proof of concept offer, and book you a call or demo.' + (voiceOk ? ' Type, or press Talk and ask out loud.' : ''));
      history.forEach((m) => add(m.role, m.content));
      // Starter questions, so nobody faces an empty chat. They go away after the first question.
      let chips = null;
      if (!history.length) {
        chips = el('div', { class: 'ai-chips', role: 'group', 'aria-label': 'Suggested questions' },
          STARTERS.map((q) => el('button', { type: 'button', text: q })));
        chips.addEventListener('click', (e) => { const b = e.target.closest('button'); if (b) ask(b.textContent, 'text'); });
        log.append(chips);
      }

      const speak = (text) => {
        if (!speakReplies || !('speechSynthesis' in window)) return;
        speechSynthesis.cancel();
        const u = new SpeechSynthesisUtterance(text);
        u.lang = lang;
        const voice = speechSynthesis.getVoices().find((x) => x.lang && x.lang.toLowerCase().startsWith(lang.slice(0, 2).toLowerCase()));
        if (voice) u.voice = voice;
        speechSynthesis.speak(u);
      };

      ask = async (raw, mode) => {
        const text = raw.trim();
        if (!text) return;
        if (chips) { chips.remove(); chips = null; }
        add('user', text);
        history.push({ role: 'user', content: text });
        send.disabled = true;
        const typing = el('div', { class: 'ai-msg ai-assistant ai-typing' }, el('p', { text: 'Thinking…' }));
        log.append(typing); log.scrollTop = log.scrollHeight;
        let reply;
        let booking = null;
        try {
          const r = await fetch('/api/chat', {
            method: 'POST', headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ messages: history.slice(-20), mode }),
          });
          const j = await r.json().catch(() => ({}));
          if (r.status === 429) reply = 'You are sending messages a bit fast. Please wait a moment and try again.';
          else if (!r.ok) throw new Error(String(r.status));
          else { reply = j.reply; booking = (j.bookings || [])[0] || null; }
        } catch (e) {
          reply = "Sorry, I can't answer right now. You can book a call in the Book tab or call 647-872-4666.";
        }
        typing.remove();
        add('assistant', reply, booking);
        history.push({ role: 'assistant', content: reply });
        try { sessionStorage.setItem('imx-chat', JSON.stringify(history.slice(-30))); } catch (e) { /* private mode */ }
        speak(reply);
        send.disabled = false;
      };
      form.addEventListener('submit', (e) => { e.preventDefault(); const t = input.value; input.value = ''; ask(t, 'text'); input.focus(); });
      v.append(log, form);

      if (voiceOk) {
        const mic = el('button', { class: 'ai-mic', type: 'button', 'aria-pressed': 'false' },
          el('span', { class: 'ai-mic-icon', 'aria-hidden': 'true' }), el('span', { class: 'ai-mic-label', text: 'Talk' }));
        const langSel = el('select', { class: 'ai-lang', 'aria-label': 'Language you will speak' }, LANGS.map(([c, n]) => el('option', { value: c, selected: c === lang }, n)));
        const spk = el('label', { class: 'ai-speak' }, el('input', { type: 'checkbox' }), el('span', { text: 'Speak answers' }));
        const spkBox = spk.querySelector('input');
        langSel.addEventListener('change', () => { lang = langSel.value; });
        spkBox.addEventListener('change', () => { speakReplies = spkBox.checked; if (!speakReplies) speechSynthesis.cancel(); });
        let rec = null;
        talk = () => { if (!rec) mic.click(); };
        mic.addEventListener('click', () => {
          if (rec) { rec.stop(); return; }
          speechSynthesis.cancel();
          speakReplies = true; spkBox.checked = true;
          rec = new SR();
          rec.lang = lang; rec.interimResults = true; rec.maxAlternatives = 1;
          let finalText = '';
          mic.classList.add('listening'); mic.setAttribute('aria-pressed', 'true'); mic.querySelector('.ai-mic-label').textContent = 'Listening… tap to stop';
          rec.onresult = (ev) => {
            let interim = '';
            for (const r of ev.results) { if (r.isFinal) finalText += r[0].transcript; else interim += r[0].transcript; }
            input.value = finalText || interim;
          };
          rec.onend = () => {
            mic.classList.remove('listening'); mic.setAttribute('aria-pressed', 'false'); mic.querySelector('.ai-mic-label').textContent = 'Talk';
            rec = null;
            const t = input.value; input.value = '';
            if (t.trim()) ask(t, 'voice');
          };
          rec.onerror = (ev) => { if (ev.error === 'not-allowed') add('assistant', 'Microphone access is blocked. Allow it in your browser, or type your question.'); };
          rec.start();
        });
        v.append(el('div', { class: 'ai-voice' }, mic, langSel, spk));
      }
    }

    // ---------- booking ----------
    let slotsLoaded = false;
    const slotSel = el('select', { name: 'start', required: true, 'aria-label': 'Time' }, el('option', { value: '', text: 'Loading times…' }));
    const loadSlots = async () => {
      if (slotsLoaded) return;
      slotsLoaded = true;
      try {
        const j = await (await fetch('/api/slots?days=14')).json();
        slotSel.textContent = '';
        if (!j.slots.length) { slotSel.append(el('option', { value: '', text: 'No open times. Please call us.' })); return; }
        slotSel.append(el('option', { value: '', text: `Choose a time (${j.minutes} min)` }));
        const groups = {};
        j.slots.forEach((s) => { const [day, time] = s.label.split(', '); (groups[day] = groups[day] || []).push([s.start, time || s.label]); });
        Object.entries(groups).forEach(([day, list]) => {
          slotSel.append(el('optgroup', { label: day }, list.map(([value, label]) => el('option', { value }, label))));
        });
      } catch (e) {
        slotsLoaded = false; slotSel.textContent = ''; slotSel.append(el('option', { value: '', text: 'Could not load times' }));
      }
    };
    if (cfg.booking) {
      const v = addTab('book', 'Book a call');
      const status = el('p', { class: 'ai-status', role: 'status' });
      const form = el('form', { class: 'ai-form', novalidate: true },
        el('label', {}, el('span', { text: 'What would you like?' }), el('select', { name: 'kind' }, KINDS.map(([k, n]) => el('option', { value: k }, n)))),
        el('label', {}, el('span', { text: 'When (Toronto time)' }), slotSel),
        el('label', {}, el('span', { text: 'Your name' }), el('input', { name: 'name', autocomplete: 'name', maxlength: '80', required: true })),
        el('label', {}, el('span', { text: 'Email' }), el('input', { name: 'email', type: 'email', autocomplete: 'email', maxlength: '200' })),
        el('label', {}, el('span', { text: 'Phone (optional)' }), el('input', { name: 'phone', type: 'tel', autocomplete: 'tel', maxlength: '25' })),
        el('label', {}, el('span', { text: 'What would you like to discuss? (optional)' }), el('input', { name: 'notes', maxlength: '500' })),
        el('label', { class: 'ai-check' }, el('input', { name: 'consent', type: 'checkbox' }), el('span', { text: 'IdeationMax may contact me about this booking.' })),
        el('button', { class: 'btn btn-primary ai-wide', type: 'submit' }, 'Book it'), status);
      form.addEventListener('submit', async (e) => {
        e.preventDefault();
        const d = Object.fromEntries(new FormData(form));
        if (!d.start || !d.name || !(d.email || d.phone) || !d.consent) {
          status.textContent = 'Please pick a time, add your name and an email or phone, and tick the box.';
          return;
        }
        const btn = form.querySelector('button[type=submit]');
        btn.disabled = true; status.textContent = 'Booking…';
        try {
          const r = await fetch('/api/book', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ ...d, consent: true }) });
          const j = await r.json().catch(() => ({}));
          if (!r.ok) {
            status.textContent = j.error || 'That did not work. Please try another time.';
            slotsLoaded = false; loadSlots(); btn.disabled = false;
            return;
          }
          form.replaceWith(el('div', { class: 'ai-done' },
            el('p', { class: 'ai-label', text: 'You are booked!' }),
            el('p', { text: `${j.kind_label}: ${j.start_local}.` }),
            el('a', { class: 'btn btn-ghost ai-wide', href: `/api/bookings/${encodeURIComponent(j.id)}.ics`, download: 'ideationmax-booking.ics' }, 'Add to my calendar')));
        } catch (err) {
          status.textContent = 'That did not work. Please try again or call 647-872-4666.';
          btn.disabled = false;
        }
      });
      v.append(el('p', { class: 'ai-intro', text: 'Pick a time for an intro call or a live demo. You can also just ask the assistant to book it for you.' }), form);
    }

    // ---------- phone ----------
    if (cfg.phone) {
      const v = addTab('call', 'Call');
      const tel = cfg.phone.replace(/[^\d+]/g, '');
      v.append(
        el('p', { class: 'ai-intro', text: 'Call our AI phone assistant: the same assistant as here, answering by voice, and it can book a call for you. This is what PolyDial does for businesses.' }),
        el('a', { class: 'btn btn-brass ai-wide', href: `tel:${tel}` }, `Call ${cfg.phone}`),
        el('p', { class: 'ai-note', text: 'Available 24/7.' }));
    }

    show(Object.keys(views)[0]);

    // ---------- open / close ----------
    const setOpen = (open, tab) => {
      panel.hidden = !open;
      launcher.setAttribute('aria-expanded', String(open));
      launcher.classList.toggle('open', open);
      if (open) {
        if (tab && views[tab]) show(tab);
        const field = panel.querySelector('.ai-view:not([hidden]) input, .ai-view:not([hidden]) select');
        (field || close).focus();
      }
    };
    launcher.addEventListener('click', () => { closeNudge(); setOpen(panel.hidden); });
    close.addEventListener('click', () => { setOpen(false); launcher.focus(); });
    document.addEventListener('keydown', (e) => {
      if (e.key !== 'Escape') return;
      if (nudge) closeNudge();
      else if (!panel.hidden) { setOpen(false); launcher.focus(); }
    });
    document.querySelectorAll('[data-open-assistant]').forEach((b) => {
      b.hidden = false;
      b.addEventListener('click', (e) => { e.preventDefault(); setOpen(true, b.dataset.openAssistant || null); });
    });
    document.body.append(panel, launcher);

    // ---------- hero chat bar (index.html) ----------
    const hero = document.querySelector('[data-hero-ask]');
    if (hero && cfg.chat) {
      const field = hero.elements.q;
      const openAndAsk = (text) => { closeNudge(); setOpen(true, 'chat'); ask(text, 'text'); };
      hero.hidden = false;
      hero.parentElement.classList.add('has-ask');
      hero.addEventListener('submit', (e) => {
        e.preventDefault();
        const t = field.value.trim();
        if (!t) { field.focus(); return; }
        field.value = '';
        openAndAsk(t);
      });
      hero.querySelectorAll('[data-ask]').forEach((b) => b.addEventListener('click', () => openAndAsk(b.textContent)));
      const heroTalk = hero.querySelector('[data-hero-talk]');
      if (heroTalk && talk) {
        heroTalk.hidden = false;
        heroTalk.addEventListener('click', () => { closeNudge(); setOpen(true, 'chat'); talk(); });
      }
    }

    // ---------- one-time greeting ----------
    // Shown once per visit, after 8 seconds and once the hero chat bar (if any) is off screen,
    // unless the visitor has already opened or used the assistant.
    function closeNudge() { if (nudge) { nudge.remove(); nudge = null; } }
    let nudge = null;
    const seen = () => { try { return !!sessionStorage.getItem('imx-nudge'); } catch (e) { return true; } };
    if (cfg.chat && !history.length && !seen()) {
      let timeUp = false;
      let heroVisible = !!(hero && !hero.hidden);
      const maybeShow = () => {
        if (!timeUp || heroVisible || !panel.hidden || history.length || seen()) return;
        try { sessionStorage.setItem('imx-nudge', '1'); } catch (e) { return; }
        nudge = el('aside', { class: 'ai-nudge', 'aria-label': 'Message from our AI assistant' });
        const x = el('button', { class: 'ai-nudge-x', type: 'button', 'aria-label': 'Dismiss' }, '×');
        const typeBtn = el('button', { class: 'ai-nudge-type', type: 'button', text: 'Type a question' });
        const row = el('div', { class: 'ai-nudge-row' });
        if (talk) row.append(el('button', { class: 'ai-nudge-talk', type: 'button', text: 'Talk to me' }));
        row.append(typeBtn);
        const nChips = el('div', { class: 'ai-chips', role: 'group', 'aria-label': 'Suggested questions' },
          STARTERS.slice(1).map((q) => el('button', { type: 'button', text: q })));
        nudge.append(x,
          el('div', { class: 'ai-nudge-who' }, el('span', { class: 'ai-nudge-av' }, svg(talk ? MIC : CHAT)),
            el('div', {}, 'IdeationMax AI agent', el('small', { text: talk ? 'Online · ask by text or voice' : 'Online' }))),
          el('p', { text: "Hi! I'm the same kind of AI agent we build for clients. Ask me about our work, the proof of concept offer, or book a call." }),
          row, nChips);
        x.addEventListener('click', () => { closeNudge(); launcher.focus(); });
        typeBtn.addEventListener('click', () => { closeNudge(); setOpen(true, 'chat'); });
        row.querySelector('.ai-nudge-talk')?.addEventListener('click', () => { closeNudge(); setOpen(true, 'chat'); talk(); });
        nChips.addEventListener('click', (e) => { const b = e.target.closest('button'); if (b) { closeNudge(); setOpen(true, 'chat'); ask(b.textContent, 'text'); } });
        document.body.append(nudge);
      };
      setTimeout(() => { timeUp = true; maybeShow(); }, 8000);
      if (heroVisible && 'IntersectionObserver' in window) {
        const heroObs = new IntersectionObserver(([en]) => { heroVisible = en.isIntersecting; maybeShow(); });
        heroObs.observe(hero);
      } else heroVisible = false;
    }
  };

  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', start);
  else start();
})();
