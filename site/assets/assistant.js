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
    const voiceOk = cfg.voice && !!SR && (cfg.tts || 'speechSynthesis' in window);

    // ---------- shell ----------
    const launcher = el('button', { class: 'ai-launcher', type: 'button', 'aria-expanded': 'false', 'aria-controls': 'ai-panel' },
      svg(cfg.chat && voiceOk ? MIC : CHAT), el('span', { class: 'ai-launcher-dot', 'aria-hidden': 'true' }),
      el('span', { class: 'ai-launcher-text', text: cfg.chat ? 'Ask our AI assistant' : 'Book a call' }));
    const panel = el('section', { class: 'ai-panel', id: 'ai-panel', role: 'dialog', 'aria-label': 'IdeationMax AI assistant', hidden: true });
    const close = el('button', { class: 'ai-close', type: 'button', 'aria-label': 'Close assistant' }, '×');
    const newChat = el('button', { class: 'ai-new', type: 'button', hidden: true }, 'New chat');
    panel.append(el('header', { class: 'ai-head' },
      el('div', {}, el('p', { class: 'ai-title', text: 'IdeationMax AI assistant' }),
        el('p', { class: 'ai-sub', text: 'A live PolyDial demo: ask by text or voice, book a call' })),
      el('div', { class: 'ai-head-btns' }, newChat, close)));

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
    // The conversation is kept in localStorage, so it survives reloads, other pages of the site and new tabs,
    // and is forgotten after a day without use or when the visitor presses "New chat".
    const STORE = 'imx-chat-v2';
    const KEEP_MS = 24 * 3600 * 1000;
    const SEND_MESSAGES = 40; // the API accepts up to 40 messages per request
    const MAX_CHARS = 2000; // and up to 2000 characters per message
    let history = [];
    try {
      const saved = JSON.parse(localStorage.getItem(STORE) || 'null');
      if (saved && Date.now() - saved.at < KEEP_MS && Array.isArray(saved.messages)) history = saved.messages;
      else if (!saved) history = JSON.parse(sessionStorage.getItem('imx-chat') || '[]'); // carry over a chat from the old version
    } catch (e) { history = []; }
    history = history.filter((m) => m && (m.role === 'user' || m.role === 'assistant') && typeof m.content === 'string' && m.content.trim());
    const save = () => {
      try { localStorage.setItem(STORE, JSON.stringify({ at: Date.now(), messages: history.slice(-60) })); } catch (e) { /* private mode */ }
    };
    // What the API gets: the latest messages, each cut to the API's length limit, starting with a visitor message.
    const forApi = () => {
      const out = history.slice(-SEND_MESSAGES).map((m) => ({
        role: m.role, content: m.content.length > MAX_CHARS ? `${m.content.slice(0, MAX_CHARS - 1)}…` : m.content,
      }));
      while (out.length && out[0].role !== 'user') out.shift();
      return out;
    };
    let speakReplies = false;
    let ask = null; // set below when chat is on: ask(text, mode)
    let talk = null; // set below when voice is on: starts listening
    let chatBox = null; // the conversation (log, input, voice controls); lives in the panel or in the hero
    let resetChat = null;
    let lang = navigator.language || 'en-US';
    if (!LANGS.some(([c]) => c === lang)) lang = (LANGS.find(([c]) => c.slice(0, 2) === lang.slice(0, 2)) || LANGS[0])[0];

    if (cfg.chat) {
      const v = addTab('chat', voiceOk ? 'Chat or talk' : 'Chat');
      chatBox = el('div', { class: 'ai-chatbox' });
      v.append(chatBox);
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
        // In the hero, keep the reply box on screen as the conversation grows.
        const card = chatBox.closest('.hero-chat');
        if (card) {
          const r = card.getBoundingClientRect();
          if (r.top < innerHeight && r.bottom > innerHeight) card.scrollIntoView({ block: 'end', behavior: matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth' });
        }
      };
      let chips = null;
      const fill = () => {
        log.textContent = '';
        add('assistant', 'Hi! I can tell you about IdeationMax, our founder, our work and the AI proof of concept offer, and book you a call or demo.' + (voiceOk ? ' Type, or press Talk and ask out loud.' : ''));
        history.forEach((m) => add(m.role, m.content));
        newChat.hidden = !history.length;
        document.querySelectorAll('[data-new-chat]').forEach((b) => { b.hidden = !history.length; });
        // Starter questions, so nobody faces an empty chat. They go away after the first question.
        chips = null;
        if (!history.length) {
          chips = el('div', { class: 'ai-chips', role: 'group', 'aria-label': 'Suggested questions' },
            STARTERS.map((q) => el('button', { type: 'button', text: q })));
          chips.addEventListener('click', (e) => { const b = e.target.closest('button'); if (b) ask(b.textContent, 'text'); });
          log.append(chips);
        }
      };
      fill();
      resetChat = () => {
        if (busy) return;
        history.length = 0;
        try { localStorage.removeItem(STORE); sessionStorage.removeItem('imx-chat'); } catch (e) { /* private mode */ }
        stopSpeech();
        fill();
        input.focus();
      };
      newChat.addEventListener('click', () => resetChat());

      // Spoken answers. Phones are stricter than laptops:
      // - iOS (and some Android browsers) only play speech that was first started from a tap. The answer
      //   arrives after a network call, so unlockSpeech() speaks a silent line during the tap itself.
      // - Calling speak() right after cancel() makes Safari drop the new speech, so wait a moment.
      // - Long text is often cut off or never starts on mobile, so speak it a sentence or two at a time.
      // - Voices load late and name languages as en_US or en-US; pick one when speaking, not before.
      const tts = 'speechSynthesis' in window ? window.speechSynthesis : null;
      let unlocked = false;
      const queue = []; // keeps utterances referenced so mobile Chrome doesn't drop them mid-speech
      // Server voice (when the site has OPENAI_API_KEY): MP3s played through one audio element.
      // Phones only let an element play sound later if it first played during a tap, so unlockSpeech()
      // plays a tiny silent clip on it then.
      const player = new Audio();
      player.setAttribute('playsinline', '');
      const SILENT = (() => { // 0.1 s of silence as a WAV data URI
        const n = 800; const b = new Uint8Array(44 + n); const v = new DataView(b.buffer);
        const str = (o, t) => [...t].forEach((c, i) => { b[o + i] = c.charCodeAt(0); });
        str(0, 'RIFF'); v.setUint32(4, 36 + n, true); str(8, 'WAVEfmt '); v.setUint32(16, 16, true); v.setUint16(20, 1, true);
        v.setUint16(22, 1, true); v.setUint32(24, 8000, true); v.setUint32(28, 8000, true); v.setUint16(32, 1, true); v.setUint16(34, 8, true);
        str(36, 'data'); v.setUint32(40, n, true); b.fill(128, 44);
        return `data:audio/wav;base64,${btoa(String.fromCharCode(...b))}`;
      })();
      let speakToken = 0; // a newer answer or a stop cancels an answer still being fetched
      let lastUrl = null;
      const unlockSpeech = () => {
        if (unlocked) return;
        unlocked = true;
        if (cfg.tts) { player.src = SILENT; player.play().catch(() => { unlocked = false; }); }
        if (tts) { try { const u = new SpeechSynthesisUtterance(' '); u.volume = 0; tts.speak(u); } catch (e) { /* not supported */ } }
      };
      if (tts && tts.onvoiceschanged !== undefined) tts.onvoiceschanged = () => tts.getVoices();
      const pickVoice = () => {
        const voices = tts.getVoices();
        const norm = (l) => (l || '').replace('_', '-').toLowerCase();
        const want = norm(lang);
        return voices.find((x) => norm(x.lang) === want && x.localService)
          || voices.find((x) => norm(x.lang) === want)
          || voices.find((x) => norm(x.lang).startsWith(want.slice(0, 2)));
      };
      const chunks = (text) => {
        const out = [];
        let cur = '';
        (text.replace(/\s+/g, ' ').match(/[^.!?。！？]+[.!?。！？]*\s*/g) || [text]).forEach((part) => {
          if ((cur + part).length > 180 && cur) { out.push(cur.trim()); cur = ''; }
          cur += part;
        });
        if (cur.trim()) out.push(cur.trim());
        return out;
      };
      const stopSpeech = () => {
        speakToken += 1;
        player.pause();
        queue.length = 0;
        if (tts) tts.cancel();
      };
      const browserSpeak = (text) => {
        if (!tts) return;
        const wasBusy = tts.speaking || tts.pending;
        stopSpeech();
        setTimeout(() => {
          if (tts.paused) tts.resume();
          const voice = pickVoice();
          chunks(text).forEach((part) => {
            const u = new SpeechSynthesisUtterance(part);
            u.lang = voice ? voice.lang.replace('_', '-') : lang;
            if (voice) u.voice = voice;
            u.onend = u.onerror = () => { const i = queue.indexOf(u); if (i >= 0) queue.splice(i, 1); };
            queue.push(u);
            tts.speak(u);
          });
        }, wasBusy ? 250 : 60);
      };
      const speak = async (text) => {
        if (!speakReplies || !text) return;
        if (!cfg.tts) { browserSpeak(text); return; }
        stopSpeech();
        const token = speakToken;
        try {
          const r = await fetch('/api/tts', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ text: text.slice(0, 1500) }) });
          if (!r.ok) throw new Error(String(r.status));
          const blob = await r.blob();
          if (token !== speakToken) return; // stopped or replaced while loading
          if (lastUrl) URL.revokeObjectURL(lastUrl);
          lastUrl = URL.createObjectURL(blob);
          player.src = lastUrl;
          await player.play();
        } catch (e) {
          if (token === speakToken) browserSpeak(text); // no server voice right now: use the browser's
        }
      };

      let busy = false;
      ask = async (raw, mode) => {
        const text = raw.trim().slice(0, 1000);
        if (!text || busy) return;
        busy = true;
        if (chips) { chips.remove(); chips = null; }
        add('user', text);
        history.push({ role: 'user', content: text });
        send.disabled = true;
        const typing = el('div', { class: 'ai-msg ai-assistant ai-typing' }, el('p', { text: 'Thinking…' }));
        log.append(typing); log.scrollTop = log.scrollHeight;
        let reply;
        let booking = null;
        let ok = false;
        try {
          const r = await fetch('/api/chat', {
            method: 'POST', headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ messages: forApi(), mode }),
          });
          const j = await r.json().catch(() => ({}));
          if (r.status === 429) reply = 'You are sending messages a bit fast. Please wait a moment and try again.';
          else if (!r.ok) throw new Error(String(r.status));
          else if (!j.reply) throw new Error('empty reply');
          else { reply = j.reply; booking = (j.bookings || [])[0] || null; ok = true; }
        } catch (e) {
          reply = "Sorry, I can't answer right now. You can book a call in the Book tab or call 647-872-4666.";
        }
        typing.remove();
        add('assistant', reply, booking);
        // Only real answers join the conversation. After an error the question is dropped from it,
        // so the next request is still a clean user/assistant sequence.
        if (ok) history.push({ role: 'assistant', content: reply });
        else history.pop();
        save();
        newChat.hidden = !history.length;
        document.querySelectorAll('[data-new-chat]').forEach((b) => { b.hidden = !history.length; });
        speak(reply);
        send.disabled = false;
        busy = false;
      };
      form.addEventListener('submit', (e) => { e.preventDefault(); if (speakReplies) unlockSpeech(); const t = input.value; input.value = ''; ask(t, 'text'); input.focus(); });
      chatBox.append(log, form);

      if (voiceOk) {
        const mic = el('button', { class: 'ai-mic', type: 'button', 'aria-pressed': 'false' },
          el('span', { class: 'ai-mic-icon', 'aria-hidden': 'true' }), el('span', { class: 'ai-mic-label', text: 'Talk' }));
        const langSel = el('select', { class: 'ai-lang', 'aria-label': 'Language you will speak' }, LANGS.map(([c, n]) => el('option', { value: c, selected: c === lang }, n)));
        const spk = el('label', { class: 'ai-speak' }, el('input', { type: 'checkbox' }), el('span', { text: 'Speak answers' }));
        const spkBox = spk.querySelector('input');
        langSel.addEventListener('change', () => { lang = langSel.value; });
        spkBox.addEventListener('change', () => { speakReplies = spkBox.checked; if (speakReplies) unlockSpeech(); else stopSpeech(); });
        let rec = null;
        talk = () => { if (!rec) mic.click(); };
        mic.addEventListener('click', () => {
          if (rec) { rec.stop(); return; }
          stopSpeech();
          unlockSpeech(); // this tap is the one chance on phones to allow the spoken answer later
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
        chatBox.append(el('div', { class: 'ai-voice' }, mic, langSel, spk));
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
    let leaveHero = () => {}; // set by the hero section below
    let nudge = null; // the one-time greeting, see below
    function closeNudge() { if (nudge) { nudge.remove(); nudge = null; } }
    const setOpen = (open, tab) => {
      // The panel always shows the conversation, so bring it back from the hero first.
      if (open && chatBox && views.chat && chatBox.parentElement !== views.chat.v) { views.chat.v.append(chatBox); leaveHero(); }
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
    // On wider screens the conversation opens in place: the hero bar grows into a chat card in the hero.
    // On phones it opens the panel, which is full screen there (see case-study.css).
    const hero = document.querySelector('[data-hero-ask]');
    let card = null;
    if (hero && cfg.chat) {
      const field = hero.elements.q;
      const wide = () => window.matchMedia('(min-width: 641px)').matches;
      const heroNew = el('button', { class: 'hero-chat-btn', type: 'button', 'data-new-chat': true, hidden: !history.length }, 'New chat');
      const popOut = el('button', { class: 'hero-chat-btn', type: 'button', title: 'Keep chatting in a corner panel while you browse' }, 'Pop out ↗');
      const hide = el('button', { class: 'hero-chat-btn hero-chat-x', type: 'button', 'aria-label': 'Close chat (the conversation is kept)' }, '×');
      const slot = el('div', { class: 'hero-chat-slot' });
      card = el('section', { class: 'hero-chat', 'aria-label': 'Chat with our AI agent', hidden: true },
        el('div', { class: 'hero-chat-head' },
          el('p', { class: 'hero-chat-title' }, el('span', { class: 'live-dot', 'aria-hidden': 'true' }), voiceOk ? 'IdeationMax AI agent · text or voice' : 'IdeationMax AI agent'),
          el('div', { class: 'hero-chat-btns' }, heroNew, popOut, hide)),
        slot);
      hero.after(card);
      leaveHero = () => { card.hidden = true; hero.hidden = false; };
      const enterHero = () => {
        closeNudge();
        if (!panel.hidden) setOpen(false);
        slot.append(chatBox);
        hero.hidden = true; card.hidden = false;
        const log = chatBox.querySelector('.ai-log');
        log.scrollTop = log.scrollHeight;
      };
      // Open the conversation where it fits, then ask or start listening.
      const start = (then) => {
        if (wide()) { enterHero(); then(); card.scrollIntoView({ block: 'nearest', behavior: 'smooth' }); }
        else { closeNudge(); setOpen(true, 'chat'); then(); }
      };
      hero.hidden = false;
      hero.parentElement.classList.add('has-ask');
      hero.addEventListener('submit', (e) => {
        e.preventDefault();
        const t = field.value.trim();
        if (!t) { field.focus(); return; }
        field.value = '';
        start(() => { ask(t, 'text'); chatBox.querySelector('.ai-chat-form input').focus({ preventScroll: true }); });
      });
      hero.querySelectorAll('[data-ask]').forEach((b) => b.addEventListener('click', () => start(() => ask(b.textContent, 'text'))));
      const heroTalk = hero.querySelector('[data-hero-talk]');
      if (heroTalk && talk) {
        heroTalk.hidden = false;
        heroTalk.addEventListener('click', () => start(() => talk()));
      }
      heroNew.addEventListener('click', () => resetChat());
      popOut.addEventListener('click', () => setOpen(true, 'chat'));
      hide.addEventListener('click', () => { views.chat.v.append(chatBox); leaveHero(); field.focus(); });
      // A visitor coming back to an ongoing conversation sees it where they left it.
      if (history.length && wide()) enterHero();
    }

    // ---------- one-time greeting ----------
    // Shown once per visit, after 8 seconds and once the hero chat bar (if any) is off screen,
    // unless the visitor has already opened or used the assistant.
    const seen = () => { try { return !!sessionStorage.getItem('imx-nudge'); } catch (e) { return true; } };
    if (cfg.chat && !history.length && !seen()) {
      let timeUp = false;
      let heroVisible = !!(hero && !hero.hidden);
      const maybeShow = () => {
        if (!timeUp || heroVisible || !panel.hidden || (card && !card.hidden) || history.length || seen()) return;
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
