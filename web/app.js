'use strict';
const offline = location.protocol === 'file:';
const $ = (id) => document.getElementById(id);
const app = $('app');
const now = () => Math.floor(Date.now() / 1000);
const escapeText = (s) =>
  String(s ?? '').replace(
    /[&<>"']/g,
    (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[c],
  );
const short = (s, n = 7) => (s ? `${s.slice(0, n)}…${s.slice(-n)}` : '—');
const ref = (id) => 'CM-' + id.slice(0, 8).toUpperCase();
const linkTo = (id) => location.origin + location.pathname + '#pay/' + id;
const num = (n) =>
  Number(n)
    .toFixed(7)
    .replace(/(\.\d{2}.*?)0+$/, '$1');
const units = (n) => num(n) + ' DEMO';
const timeText = (t) =>
  new Date(1000 * t).toLocaleString([], {
    month: 'short',
    day: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
  });
const svg = (d) =>
  `<svg viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><path d="${d}"/></svg>`;
const arrow = svg('M3 12h18m-7-7 7 7-7 7');
const shield = svg('M12 2 4 5v6q0 6 8 11 8-5 8-11V5Z M8.5 12l2.5 2.5 4.5-5');
const replay = svg('M3 4v6h6M3 10a9 9 0 1 1 2 8');
const check = svg('M3 12l6 6 12-13');
const button = (act, label, cls = '', val = '') =>
  `<button type="button" class="${cls}" data-act="${act}" data-val="${escapeText(val)}">${label}</button>`;
const primary = (act, label, val) => button(act, label + arrow, 'primary', val);
const under = (s) => `<div class="under">${s}</div>`;
const minor = (s) => `<p class="minor">${s}</p>`;
const infoLine = (name, txt) => `<p class="infoLine"><b>${name}</b><code>${escapeText(txt)}</code></p>`;
const row = (name, val, cls = '') =>
  `<div class="row ${cls}"><span>${name}</span><strong>${val}</strong></div>`;
const intro = (title, desc = '') =>
  `<h2 id="title" tabindex="-1">${title}</h2>${desc ? `<p class="lede">${desc}</p>` : ''}`;
const horizon = 'https://horizon-testnet.stellar.org/transactions/';
const proofLink = (hash, label = 'Open on Stellar') =>
  `<a class="proof" href="${horizon}${escapeText(hash)}" target="_blank" rel="noreferrer">${label} ↗</a>`;
const stamp = (msg, cls = '') => `<div class="stamp ${cls}">${msg}</div>`;
const get = (key, def = null, session = false) => {
  try {
    return JSON.parse((session ? sessionStorage : localStorage).getItem('fs2:' + key)) ?? def;
  } catch {
    return def;
  }
};
function save(key, value, session = false) {
  try {
    (session ? sessionStorage : localStorage).setItem('fs2:' + key, JSON.stringify(value));
    return true;
  } catch {
    return false;
  }
}
const nonce = () =>
  Array.from(crypto.getRandomValues(new Uint8Array(32)), (b) => b.toString(16).padStart(2, '0')).join(
    '',
  );
function merchantToken() {
  // A checkout opened with rel=noopener must not inherit the issuing desk.
  let token = get('merchant', null, true);
  if (!token) {
    token = get('merchant') || nonce();
    if (!save('merchant', token, true))
      throw Error('Allow session storage to create and revisit merchant invoices.');
    save('merchant', null);
  }
  return token;
}
const orderPattern = /^[a-f0-9]{32}$/;
const hashPattern = /^[a-f0-9]{64}$/;
const localURL = ['127.0.0.1', 'localhost'].includes(location.hostname);
const draftKey = (id) => 'wallet:' + id;
const asPrice = (val) => {
  const input = val.trim();
  if (!/^(?:0|[1-9][0-9]?)(?:\.\d{1,2})?$/.test(input) || Number(input) <= 0 || Number(input) > 50)
    throw Error('Enter 0.01 to 50.00 DEMO with up to two decimal places.');
  return num(input);
};
const ledgerFee = (r) => `${r.fee} stroops`;
const pendingKey = (id) => 'waiting:' + id;
const orderName = (order) => `${ref(order.id)} · ${units(order.amount)}`;
const latest = (o) => o.attempts.at(-1);
let active = null,
  wallet = null,
  quote = null,
  cap = null,
  buyer = null,
  page = '',
  busy = false,
  currentOrders = [],
  refreshTimer,
  noticeTimer,
  epoch = 0,
  pollTimer;
function notice(message) {
  $('flash').textContent = message;
  clearTimeout(noticeTimer);
  noticeTimer = setTimeout(() => ($('flash').textContent = ''), 3900);
}
function dialog(title, body) {
  $('content').innerHTML = `<h2 id="heading">${title}</h2>${body}`;
  if (!$('pop').open) $('pop').showModal();
  $('pop').scrollTop = 0;
}
const closeDialog = () => $('pop').close();
async function api(action, params = {}) {
  if (offline)
    throw Error('This file contains the recorded walkthrough. Launch the local server for Testnet.');
  const resp = await fetch('/api/' + action, {
    method: 'POST',
    cache: 'no-store',
    headers: { 'Content-Type': 'application/json', 'X-FirstSpend': 'demo' },
    body: JSON.stringify(params),
    signal: AbortSignal.timeout(155000),
  });
  const data = await resp.json();
  if (!resp.ok)
    throw Object.assign(new Error(data.error || 'Unable to check this invoice.'), {
      status: resp.status,
    });
  return data;
}
function problem(error) {
  const message = escapeText(error.message || 'Please try again.');
  if ($('pop').open) {
    const el = document.createElement('p');
    el.className = 'inline-error';
    el.setAttribute('role', 'alert');
    el.textContent = error.message;
    $('content').querySelector('.inline-error')?.remove();
    $('content').append(el);
    return;
  }
  if (page === 'pay' && !$('stage')) {
    app.innerHTML =
      '<section class="sheet paper"><h1>Invoice unavailable</h1><p>' +
      message +
      '</p>' +
      primary('refresh', 'Check again') +
      '<div class="center"><a href="#checkout">Recorded checkout</a></div></section>';
  } else if ($('stage')?.dataset.busy === 'true') {
    stage(
      intro('Checkout paused.', message) +
        primary('refresh', 'Return to invoice') +
        under(button('history', 'View payment history')) +
        (buyer && !get(pendingKey(active.id)) ? under(button('forget', 'Use another wallet')) : ''),
    );
  } else dialog('One more thing', `<p>${message}</p>` + primary('close', 'Go back'));
}
function setBusy(v) {
  busy = v;
  document.body.classList.toggle('busy', v);
  $('app').setAttribute('aria-busy', String(v));
}
async function safely(fn) {
  if (busy) return;
  setBusy(true);
  const before = location.hash;
  try {
    await fn();
  } catch (e) {
    problem(e);
  } finally {
    setBusy(false);
    if (before !== location.hash) await route();
  }
}
const marketArt = 'cedar.svg';
const cedarMark = `<svg viewBox="0 0 32 32" aria-hidden="true" fill="currentColor">
  <path d="M16 1 4.5 14 16 9l11.5 5ZM16 12 2 23l14-5 14 5ZM16 21 1 30l13-3.5V31h4v-4.5L31 30Z"/>
</svg>`;
const engraving = `<div class="engraving" aria-hidden="true">
  <div class="sun">${check}</div><img alt="" fetchpriority="high" src="${marketArt}">
</div>`;
const research = document.body.hasAttribute('data-study');
const line = {
  checkout: 'M4 5h16a2 2 0 0 1 2 2v10a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2V7a2 2 0 0 1 2-2ZM2 10h20M6 15h4',
  store: 'M4 11v9h16v-9M2 8l2-5h16l2 5v1a2.5 2.5 0 0 1-5 0 2.5 2.5 0 0 1-5 0 2.5 2.5 0 0 1-5 0 2.5 2.5 0 0 1-5 0ZM10 20v-5h4v5',
  slips: 'M5 3h14v18l-3.5-2-3.5 2-3.5-2L5 21ZM9 8h6M9 12h4',
  sun: 'M17 12a5 5 0 1 1-10 0 5 5 0 0 1 10 0ZM12 2v2m0 16v2M2 12h2m16 0h2M5 5l1.5 1.5M17.5 17.5 19 19M5 19l1.5-1.5M17.5 6.5 19 5',
  moon: 'M20.8 14.1A9 9 0 0 1 9.9 3.2 9 9 0 1 0 20.8 14.1Z',
  help: 'M22 12a10 10 0 1 1-20 0 10 10 0 1 1 20 0ZM9.3 9a2.8 2.8 0 0 1 5.5.7c0 2.2-2.8 2.1-2.8 4.2M12 17h.01',
  info: 'M21.5 12a9.5 9.5 0 1 1-19 0 9.5 9.5 0 1 1 19 0ZM12 11v5m0-9v.3',
  stellar: 'M3 13.8a9.1 9.1 0 0 1 15.5-8.3M21 10.3A9.1 9.1 0 0 1 5.5 18.5M1 15.1 23 4M1 20 23 8.9',
  external: 'M5 19 19 5M6 5h13v13',
  wallet: 'M19 8V5a1 1 0 0 0-1.2-1L5 6A2.5 2.5 0 0 0 3 8.5V18a2 2 0 0 0 2 2h14a2 2 0 0 0 2-2V9a1 1 0 0 0-1-1H4M21 12h-5a2 2 0 0 0 0 4h5',
  swap: 'M3 7h18l-4-4m4 14H3l4 4M3 17l4-4M21 7l-4 4',
  bag: 'M4 8h16l1 13H3ZM8 10V7a4 4 0 1 1 8 0v3',
  copy: 'M8 8h12v13H8zM4 16V3h11',
  play: 'M21.5 12a9.5 9.5 0 1 1-19 0 9.5 9.5 0 1 1 19 0ZM10 8.5v7l5.5-3.5Z',
  book: 'M4 4h5q3 0 3 3v14q0-3-3-3H3V4Zm16 0h-5q-3 0-3 3v14q0-3 3-3h6V4Z',
  stop: 'M12 7v6m0 4h.01M22 12a10 10 0 1 1-20 0 10 10 0 1 1 20 0Z',
  success: 'M7.5 12.2 11 15.5l5.8-6.4M22 12a10 10 0 1 1-20 0 10 10 0 1 1 20 0Z',
};
const icon = name => svg(line[name]);
const iconButton = (act, name, label) =>
  `<button type="button" class="icon-btn" aria-label="${label}" title="${label}" data-act="${act}">${icon(name)}</button>`;
const linkLabel = (url, title, glyph, current) =>
  `<a href="#${url}" ${current === url ? 'aria-current="page"' : ''}>${icon(glyph)}${title}</a>`;
function theme(mode) {
  const light = mode === 'light';
  document.documentElement.dataset.theme = light ? 'light' : 'dark';
  document.querySelector('meta[name="theme-color"]').content = light ? '#f5f5ef' : '#101311';
  const replayMode = offline || page === 'checkout';
  $('utilities').innerHTML = `<span class="network">${icon('stellar')}<span class="net-name">Stellar Testnet</span>${replayMode ? '<span class="replay-mode">Replay</span>' : ''}</span>` +
    iconButton('theme', light ? 'moon' : 'sun', light ? 'Use dark theme' : 'Use light theme') +
    iconButton('help', 'help', 'FirstSpend help');
}
function nav(current) {
  $('nav').innerHTML = linkLabel('checkout', 'Checkout', 'checkout', current === 'pay' ? 'checkout' : current) +
    linkLabel('merchant', 'Merchant', 'store', current) + linkLabel('receipts', 'Receipts', 'slips', current);
  theme(get('theme', 'dark'));
}
function help() {
  dialog('How FirstSpend works',
    '<p>Pay a bill from a Stellar payout that’s waiting to be claimed. FirstSpend claims it and pays the exact invoice in one transaction.</p>' +
    '<h3>What if I have no spare XLM?</h3><p>When you need a new trustline to keep your change, part of the payout buys XLM for your wallet. You set the most you’ll spend on that conversion.</p>' +
    '<h3>What if the price moves?</h3><p>If the conversion costs more than your limit, the payment rolls back. The merchant receives nothing and the payout stays claimable.</p>' +
    '<h3>Is this real money?</h3><p>No. The replay shows recorded Stellar Testnet transactions. The local prototype uses disposable accounts and a test asset called DEMO.</p>' +
    '<div class="actions"><a href="https://github.com/Crackdevs/FirstSpend" target="_blank" rel="noreferrer">Source and setup ↗</a>' +
    (offline && location.protocol === 'https:' ? '<a href="FirstSpend.mp4" target="_blank" rel="noreferrer">Watch the walkthrough ↗</a>' : '') + '</div>' +
    primary('close', 'Got it'));
}
function toolbar(title, sub, actions) {
  return `<div class="toolbar"><div class="page-title"><h1>${title}</h1>${sub}</div><div class="tool-actions">${actions}</div></div>`;
}
const explain = () => offline && location.protocol === 'https:'
  ? '<a class="soft" href="FirstSpend.mp4" target="_blank" rel="noreferrer">' + icon('play') + 'Watch demo</a>'
  : button('guide', icon('book') + 'How to test', 'soft');
const tryLive = () => button('live', (offline ? 'Run locally' : 'New invoice') + icon('external'), 'outline');
function ticket() {
  const demo = page === 'checkout';
  const heading = research ? 'h1' : 'h2';
  app.className = 'checkout';
  const invoice = button('copy', ref(active.id) + icon('copy'), 'ref', active.id)
    .replace('<button', '<button title="Copy invoice ID" aria-label="Copy invoice ID ' + ref(active.id) + '"');
  app.innerHTML = (research ? '' : toolbar('Checkout', invoice, demo ? explain() + tryLive() :
    button('about', icon('slips') + 'Invoice details', 'outline'))) +
    `<article class="ticket"><section class="left">
    ${engraving}
    <div class="bill"><div class="payee">${cedarMark}<${heading} id="shop"></${heading}></div>
    <div class="amount" id="amount"></div></div>
    </section><section class="right" id="stage" aria-live="polite"></section></article>
    <div class="tools" id="tools"></div><div id="activity"></div>`;
  $('amount').innerHTML = `${num(active.amount)} <small>DEMO</small>`;
}
function replayInvoices() {
  const last = latest(active);
  const invoice = (id, result) => {
    const state = result?.success ? 'Paid' : result ? 'Unpaid · payment stopped' : 'Unpaid';
    return `<div class="invoice-row">
      <span class="invoice-name">${icon('slips')}${id === active.id ? 'This checkout' : 'Other invoice'}</span>
      <span class="mono">${ref(id)}</span><b>${units(active.amount)}</b>
      <span class="invoice-state ${result?.success ? 'ok' : result ? 'open' : ''}">${result?.success ? check : ''}${state}</span>
    </div>`;
  };
  return `<section class="activity">
    <div class="activity-heading"><h2>Merchant view</h2>${button('proof', 'See Testnet proof' + arrow, 'soft')}</div>
    <div class="records">${invoice(active.id, last)}${invoice(DEMO.other)}</div></section>`;
}
function activity() {
  if (research) return;
  if (page === 'checkout') {
    $('activity').innerHTML = replayInvoices();
    return;
  }
  const rows = (active.attempts || []).slice().reverse();
  if (!rows.length) {
    $('activity').innerHTML = '';
    return;
  }
  $('activity').innerHTML = `<section class="activity">
    <div class="activity-heading"><h2>Payment activity</h2>
    ${button('history', 'View history' + arrow, 'soft')}</div>
    <div class="records">${rows.map((r) => `<div class="record">
      <span class="outcome ${r.success ? 'ok' : 'open'}">${icon(r.success ? 'success' : 'stop')}
      <span>${r.success ? 'Payment confirmed' : 'Payment stopped'}</span></span>
      <span class="detail">${r.success ? 'Cedar Market received ' + units(r.invoice) :
        r.code === 'op_over_source_max' ? 'Conversion exceeded ' + units(r.cap) : 'The shop received nothing'}</span>
      <span class="ledger">Ledger ${escapeText(r.ledger)}</span>
      <a class="tx" href="${horizon}${escapeText(r.hash)}" target="_blank" rel="noreferrer" aria-label="Open transaction ${escapeText(short(r.hash))} on Stellar Testnet">${short(r.hash, 6)}${icon('external')}</a>
    </div>`).join('')}</div></section>`;
}
function stage(html, more = '', done = false, running = false) {
  const demo = page === 'checkout';
  if (!$('stage')) ticket();
  $('shop').textContent = done ? 'Paid Cedar Market' : 'Pay Cedar Market';
  $('shop').closest('.left').dataset.paid = String(done);
  $('stage').dataset.busy = String(running);
  $('stage').innerHTML = `<div class="fade">${html}</div>`;
  $('tools').innerHTML = (demo
      ? `<span class="sticker">${icon('play')}Testnet replay <span>·</span> No funds move</span>`
      : `<span class="sticker">${icon('stellar')}Stellar Testnet · DEMO has no cash value</span>`) +
    `<div class="sidegroup">${more}</div>`;
  activity();
  if (!running && $('title') && document.activeElement === document.body)
    $('title').focus({ preventScroll: true });
  if (scrollY > 35 && !research) {
    if (innerWidth < 800) $('stage').scrollIntoView({ block: 'start' });
    else window.scrollTo(0, 0);
  }
}
function progress(title, desc, n) {
  stage(
    stamp('Stellar Testnet') +
      intro(title, desc) +
      `<div class="flow" aria-hidden="true">${[0, 1, 2, 3].map((i) => `<i class="${i === n ? 'run' : i < n ? 'done' : ''}"></i>`).join('')}</div>` +
      minor(
        [
          'Creating a disposable account',
          'Checking the invoice and payout',
          'Checking the signature',
          'Waiting for ledger confirmation',
        ][n],
      ),
    '',
    false,
    true,
  );
}
function recordOrder(o) {
  if (!orderPattern.test(o.id)) return;
  const ids = get('visited', []).filter((x) => x !== o.id);
  save('visited', [o.id, ...ids].slice(0, 30));
  save('order:' + o.id, o);
}
function details(order) {
  return (
    infoLine('Invoice reference', order.id) +
    infoLine('Cedar Market · receiving account', order.shop) +
    infoLine('Asset', 'DEMO:' + order.issuer) +
    (order.expires ? minor('Expires ' + timeText(order.expires)) : '')
  );
}
function terms() {
  if (page === 'checkout')
    return dialog(
      'Spend it while it’s pending.',
      `<p>FirstSpend claims a pending Stellar payout and pays the merchant in one transaction. If the payment fails, Stellar rolls back the claim.</p><p>This walkthrough uses recorded transactions on Stellar Testnet. DEMO has no cash value. No keys are created here.</p><p>The sponsor pays the network fee, even when the payment fails. The demo sets up liquidity at a test price.</p>` +
        (offline && location.protocol === 'https:'
          ? '<div class="actions"><a href="FirstSpend.mp4" target="_blank" rel="noreferrer">Watch the 58s walkthrough ↗</a><a href="proof-v2.json" target="_blank" rel="noreferrer">Public evidence ↗</a></div>'
          : '') +
        primary('proof', 'See both attempts') +
        under(button('live', 'Try a live checkout')),
    );
  dialog(
    'Invoice details',
    `<p>${escapeText(orderName(active))}</p>` +
      details(active) +
      (buyer
        ? infoLine('Buyer', buyer.info.buyer) +
          infoLine('Claim ID', buyer.info.claim || 'Waiting for external payout') +
          (hashPattern.test(buyer.info.origin) ? proofLink(buyer.info.origin, 'Wallet setup') : '')
        : '') +
      (quote ? infoLine('Transaction hash', quote.hash) : '') +
      `<p>Only valueless Testnet tokens move. The server provides the shop, issuer, test offer and fee sponsor. The buyer signs in this browser.</p>` +
      (buyer && !get(pendingKey(active.id))
        ? button('forget', buyer.info.existing ? 'Use another wallet' : 'Remove disposable wallet', 'quiet')
        : ''),
  );
}
function conversion() {
  const price = quote?.cost || '0.12';
  const amount = num(quote?.xlm || '0.60');
  const reserve = Math.min(Number(amount), 0.50);
  dialog(
    'Where does the ' + num(price) + ' go?',
    `<p>${units(price)} buys ${amount} XLM for your wallet. The sponsor pays the network fee separately.</p><hr>` +
      row('Added to your reserve', num(reserve) + ' XLM') +
      row('Extra XLM available', num(Number(amount) - reserve) + ' XLM') +
      `<p>Stellar requires a trustline to keep DEMO in your wallet. This buys the XLM you need to open it.</p><p>The demo supplies the offer. The live checkout checks Stellar’s price. You skip this purchase if you already have the reserve or use the whole payout.</p>` +
      primary('close', 'Back to checkout'),
  );
}
function payment(review = false) {
  const demo = page === 'checkout',
    info = buyer.info,
    invoice = active.amount;
  const converting = cap !== null,
    test = cap === '0.10' && Number(quote.cost) > 0.1;
  const xlm = num(quote.xlm || '0.60');
  const account = info.existing ? stamp('Varial · ' + short(info.buyer)) : '';
  const deadline = info.reclaimAt
    ? minor('The sender can take this payout back from ' + timeText(info.reclaimAt) + ' (your time). This quote ends earlier.')
    : '';
  // Compare whole stroops so spending the last fraction never displays −0.00.
  const stroops = value => Math.round(Number(value) * 1e7);
  const change = stroops(info.total) - stroops(invoice);
  const estimated = (change - stroops(quote.cost)) / 1e7,
    minimum = (change - stroops(cap)) / 1e7;
  const previous = latest(active);
  const retry =
    converting && previous?.claim === info.claim && previous.code === 'op_over_source_max' && !test;
  const price = converting
    ? `<div class="breakdown"><span>${icon('swap')}${button('conversion', 'Buy ' + xlm + ' XLM' + icon('info'), 'hint').replace('<button', '<button aria-label="Why buy ' + xlm + ' XLM?"')}</span><strong>−${units(quote.cost)}</strong></div>`
    : '';
  let content;
  if (!review) {
    content =
      intro(
        'Spend it while it’s pending.',
        `Claim your ${Number(info.total)} DEMO payout and pay the shop in one step.`,
      ) +
      row(icon('wallet') + 'Pending payout', units(info.total), 'balance') +
      row(icon('bag') + 'Cedar Market', '−' + units(invoice)) +
      price +
      row(converting ? 'Estimated change' : 'You keep', units(estimated), 'total') +
      minor(
        converting
          ? `You keep at least <b>${units(minimum)}</b>. The conversion is capped at ${units(cap)}.`
          : info.hasLine
            ? 'You already hold this asset. Your existing trustline stays open.'
          : info.funded
            ? 'Your wallet already covers the reserve.'
            : 'You’re using the full payout. No conversion needed.',
      ) +
      deadline + primary('review', 'Review payment') +
      under(shield + (info.reclaimAt ? 'A failed payment won’t spend this payout.' : 'If payment fails, your payout stays claimable.'));
    if (!demo && wallet && !wallet.persistent)
      content += minor('Keep this tab open. This browser couldn’t save the disposable signing key.');
  } else {
    const description = test
      ? 'This is a real Testnet attempt. The current quote exceeds your limit. If the price falls enough before settlement, the shop will be paid.'
      : retry
        ? 'The quote was above your last limit. Check the new maximum before you retry.'
        : `Cedar Market gets ${units(invoice)} from your ${units(info.total)} payout if this payment goes through.`;
    content =
      (test ? stamp('Intentional failure test', 'warning') : '') +
      intro(
        test ? 'Test your price limit.' : retry ? 'Review the new limit' : 'Review payment',
        description,
      ) +
      row(icon('bag') + 'Cedar Market', units(invoice)) +
      price +
      (converting ? row('Conversion limit', (retry ? `${previous.cap} → ` : '') + units(cap)) : '') +
      row('Network fee', 'Paid by sponsor') +
      (test
        ? minor('The quote exceeds your limit. The shop should receive zero.')
        : row(converting ? 'Minimum change' : 'You keep', units(minimum), 'total') +
          (converting ? minor(`At this quote you’ll keep ${units(estimated)}.`) : '')) +
      deadline + (demo
        ? ''
        : `<details><summary>Payment details · ${quote.operations.length} operations</summary>${minor(`Quote expires ${timeText(quote.expires)}. This transaction binds the invoice amount, merchant, asset and expiry.`)}${infoLine('Signed reference', active.id)}${infoLine('Claim', info.claim)}${infoLine('Merchant', active.shop)}${infoLine('Transaction hash', quote.hash)}</details>`) +
      primary(
        'approve',
        demo
          ? 'Replay payment · ' + units(invoice)
          : test
            ? 'Sign the failure test'
            : info.existing ? 'Review in Varial · ' + units(invoice) : 'Sign & pay ' + units(invoice),
      ) +
      under(button('back', 'Go back'));
  }
  const side = review
    ? ''
    : demo
      ? button('fail', replay + ' Replay the failed attempt', 'side')
      : converting && cap === '0.15' && Number(quote.cost) > 0.1 &&
          Math.round(Number(info.total) * 100) - Math.round(Number(invoice) * 100) > 15
        ? button('test', 'Test a lower limit', 'side')
        : '';
  stage(account + content, side);
}
function rejection(r) {
  const price = r.code === 'op_over_source_max',
    shop = r.code === 'op_no_trust' || r.code === 'op_line_full';
  const canRetry =
    r.claimAvailable &&
    r.claim === buyer?.info.claim &&
    active.status === 'open' &&
    (page === 'checkout' || wallet);
  const title = r.claimAvailable
    ? `All ${Number(r.total)} DEMO stayed claimable.`
    : 'Payment did not go through.';
  const msg = price
    ? `Cedar Market received nothing. The conversion exceeded your ${units(r.cap)} limit.`
    : shop
      ? 'The shop could not accept this asset. Ask the merchant to check its trustline.'
      : 'Stellar rejected this payment. Check the transaction before trying again.';
  stage(
    stamp('Payment stopped · Ledger ' + r.ledger, 'warning') +
      intro(title, msg) +
      row('Cedar Market received', '0.00 DEMO') +
      row('Payout after this attempt', r.claimAvailable ? units(r.total) : 'Unconfirmed') +
      row('Claim reference', short(r.claim.slice(8), 6)) +
      proofLink(r.hash, 'View failed transaction') +
      (canRetry && price && r.cap === '0.10'
        ? primary('retry', 'Review a 0.15 DEMO limit')
        : primary('history', 'View payment history')) +
      (canRetry ? under(button('leave', 'Leave payout unclaimed')) : ''),
    page === 'checkout'
      ? button('reset', replay + ' Start over', 'side')
      : button('history', 'See attempts', 'side'),
  );
}
function paid(r) {
  const own = page === 'checkout' || buyer?.info.buyer === r.buyer;
  const change = units(r.buyerTokens);
  const retried = active.attempts.some((p) => !p.success && p.claim === r.claim);
  stage(
    stamp(check + 'Payment confirmed · ' + r.ledger, 'paid') +
      intro(
        own ? `You kept ${change}.` : 'Invoice paid.',
        `Cedar Market received ${units(r.invoice)}${retried ? ' from the payout preserved in the earlier attempt' : ''}.`,
      ) +
      row('Payout claimed', units(r.total)) +
      (r.cap ? row('Converted to ' + num(r.xlm || '0.60') + ' XLM', units(r.cost)) : '') +
      row('Change in wallet', change, 'total') +
      (r.cap
        ? minor(Number(r.xlm || '0.60') > 0.5
              ? 'Of the 0.60 XLM, 0.50 is reserved and 0.10 is available.'
              : 'The purchased XLM covers the remaining reserve for your trustline.')
        : minor('No conversion was needed.')) +
      primary('history', retried ? 'Compare both attempts' : 'View receipt') +
      under('Claim ' + short(r.claim.slice(8), 6) + ' · Used once'),
    page === 'checkout'
      ? button('reset', replay + ' Start over', 'side')
      : button('save', 'Save receipt', 'side', active.id),
    true,
  );
}
function recorded() {
  active = { ...DEMO.story, attempts: [], status: 'open' };
  buyer = { info: { total: DEMO.paid.total, claim: DEMO.paid.claim } };
  cap = '0.15';
  quote = { cost: DEMO.paid.cost };
  payment();
}

// Buyer session, persistent order and recovery
function setup() {
  const order = active;
  const preferred =
    Number(order.amount) > 0.0 && Number(order.amount) <= 0.94
      ? '1.04'
      : Number(order.amount) > 49.90
        ? order.amount
        : '50.00';
  stage(
    stamp('Live checkout · Testnet') +
      intro(
        'Choose a test payout',
        'Use a disposable wallet or connect an existing Testnet account. You’ll review the payment before signing.',
      ) +
      `<form id="start"><label for="payout">Pending payout</label><div class="amountbox"><input id="payout" inputmode="decimal" autocomplete="off" maxlength="5" value="${preferred}" required><span>DEMO</span></div>
 <div class="inline">${button('exact', 'Match the invoice', 'quiet')}${button('default', 'Use 50 DEMO', 'quiet')}</div>
 <details id="options"><summary>Wallet and payout options</summary>
 <label for="balance">Disposable wallet balance</label>
 <select id="balance"><option value="basic">1.00 XLM · no spare reserve</option><option value="funded">1.60 XLM · reserve covered</option></select>
 <label class="check"><input type="checkbox" id="external">Use an external DEMO payout</label>
 ${minor('Use a matching claim ID from this demo issuer. A separate sender can create one with the supplied command.')}</details>
 <button type="submit" class="primary">Create demo wallet ${arrow}</button></form>` +
      under(button('connect', icon('wallet') + ' Connect Varial (Freighter)', 'side')) +
      under(`Testnet only · Expires ${timeText(order.expires)}`),
    button('history', 'Payment history', 'side'),
  );
}
async function start(existing = false) {
  const total = asPrice($('payout').value),
    funded = !existing && $('balance').value === 'funded',
    external = $('external').checked;
  const remainder = Math.round((Number(total) - Number(active.amount)) * 100);
  if (remainder < 0) throw Error('The payout must cover the whole invoice.');
  if (!crypto.subtle) throw Error('Open this checkout over HTTPS or localhost to sign in the browser.');
  const id = active.id,
    key = nonce();
  progress(
    existing ? 'Connect your Testnet wallet.' : 'Opening your wallet.',
    existing ? 'Choose the account in Varial. FirstSpend will read its public reserve and trustlines. No payment is signed yet.'
             : 'Creating a non-exportable browser key and funding disposable Stellar Testnet accounts. This can take a minute.',
    0,
  );
  const w = existing ? await FSConnected.connect() : await FSWallet.create(key);
  let info;
  try {
    info = await api('start', { id, key, publicKey: w.publicKey, funded, total, external, existing });
  } catch (e) {
    if (!existing) await FSWallet.forget(key);
    throw e;
  }
  if (
    firstSpendAddress(w.publicKey) !== info.buyer ||
    info.total !== total ||
    Boolean(info.existing) !== existing || info.external !== external ||
    (!existing && info.funded !== funded) ||
    info.shop !== active.shop ||
    info.issuer !== active.issuer
  )
    throw Error('The wallet or invoice terms changed. Signing stopped.');
  wallet = w;
  buyer = { key, info, publicKey: w.publicKey, existing };
  if (!save(draftKey(id), buyer, true)) notice('Keep this tab open. Storage is unavailable.');
  if (external) externalForm();
  else await prepare();
}
function externalCommand() {
  return `python external_payout.py --buyer ${buyer.info.buyer} --issuer ${active.issuer} --amount ${buyer.info.total} --return-after 86400`;
}
function externalForm() {
  stage(
    stamp('Separate Testnet sender') +
      intro(
        'Bring a pending payout.',
        `Paste the ID of a ${units(buyer.info.total)} payout to ${short(buyer.info.buyer)}. It can include a timed return to the sender.`,
      ) +
      button('command', 'Show the sender command ↗', 'quiet') +
      `<form id="attach"><label for="claim">Stellar claim ID</label><textarea id="claim" rows="3" required spellcheck="false" maxlength="72" placeholder="00000000…"></textarea><button class="primary" type="submit">Check payout ${arrow}</button></form>` +
      under(button('forget', 'Use a different wallet')),
  );
}
async function attach() {
  const claim = $('claim').value.trim().toLowerCase();
  if (!/^00000000[a-f0-9]{64}$/.test(claim))
    throw Error('Paste the complete 72-character claim ID from the sender.');
  progress(
    'Checking your payout.',
    'Matching the claimant, asset, issuer, amount and release conditions.',
    1,
  );
  const attached = await api('attach', { id: active.id, key: buyer.key, claim });
  if (attached.claim !== claim || Object.keys(buyer.info).some(k => k !== 'claim' && buyer.info[k] !== attached[k]))
    throw Error('Payout details changed. Nothing was signed.');
  buyer.info = attached;
  save(draftKey(active.id), buyer, true);
  await prepare();
}
async function verify() {
  if (!wallet || firstSpendAddress(wallet.publicKey) !== buyer.info.buyer)
    throw Error('This wallet does not match the buyer. No signature was sent.');
  if (page !== 'pay' || active.id !== location.hash.split('/')[1])
    throw Error('This is no longer the selected invoice.');
  await verifyPayment(quote, buyer.info, active, cap);
}
async function prepare(limit = '0.15', review = false) {
  progress(
    'Checking your payout.',
    'Confirming the shop can receive DEMO and checking the current cost of holding your change.',
    1,
  );
  const { info, key } = buyer;
  const change = Math.round(Number(info.total) * 100) - Math.round(Number(active.amount) * 100);
  cap = info.funded || change === 0 ? null : Math.min(change / 100, Number(limit)).toFixed(2);
  quote = null;
  quote = await api('prepare', { id: active.id, key, cap });
  await verify();
  payment(review);
}
async function approve() {
  if (page === 'checkout') {
    active.attempts.push(DEMO.paid);
    active.status = 'paid';
    return paid(DEMO.paid);
  }
  if (get(pendingKey(active.id))) return pending(get(pendingKey(active.id)));
  if (quote.expires <= now())
    return stage(
      intro(
        'This quote expired.',
        'Your wallet has not signed it. Check the current price before you continue.',
      ) + primary('fresh', 'Get a fresh quote'),
    );
  progress(
    wallet.existing ? 'Check Varial to sign.' : 'Checking your signature.',
    wallet.existing ? 'Review the Testnet transaction in your wallet. You can decline the request to stay unpaid.'
      : 'Rebuilding the payment in this browser and verifying the invoice reference, amount and destination.',
    2,
  );
  const id = active.id,
    hash = quote.hash;
  await verify();
  const signature = wallet.existing
    ? await FSConnected.sign(wallet, quote.xdr, hash)
    : await FSWallet.sign(wallet, hash);
  if (location.hash !== '#pay/' + id) throw Error('Invoice changed. No signature was submitted.');
  if (!save(pendingKey(id), hash))
    throw Error('Local storage is unavailable. We stopped before submitting your payment.');
  progress(
    'Confirming on Stellar.',
    'Checking this transaction against the invoice. Please leave this window open.',
    3,
  );
  try {
    const r = await api('submit', { id, key: buyer.key, hash, signature });
    if (r.pending || r.hash !== hash) return pending(hash);
    await settled(r);
  } catch (e) {
    if ([400, 409, 410, 422].includes(e.status)) {
      // A definite conflict on this submission is not a timeout. A different
      // buyer may already own the invoice lock. Fetch that state before retry.
      if (e.status === 409) {
        const latestOrder = await api('order', { id }).catch(() => null);
        if (!latestOrder)
          return pending(
            hash,
            'Invoice status unavailable. Check this hash before trying again.',
            false,
          );
        if (get(pendingKey(id)) === hash) save(pendingKey(id), null);
        active = latestOrder;
        recordOrder(active);
        if (active.pendingHash) return pending(active.pendingHash);
        if (active.status === 'paid') return paid(latest(active));
      }
      save(pendingKey(id), null);
      return stage(
        intro('Payment paused.', escapeText(e.message)) +
          primary('refresh', 'Check invoice status') +
          proofLink(hash, 'Inspect original hash'),
      );
    }
    return reconcile(hash);
  }
}
async function settled(r) {
  if (r.notSubmitted && r.orderId === active.id) {
    if (get(pendingKey(active.id)) === r.hash) save(pendingKey(active.id), null);
    quote = null;
    return stage(
      intro('No funds moved.', 'This attempt never settled. Check the invoice for a fresh quote or ask the merchant for a new link.') +
      primary('refresh', 'Check invoice'),
    );
  }
  if (r.orderId !== active.id || r.invoice !== active.amount)
    throw Error('Receipt does not match this invoice.');
  const id = active.id;
  if (get(pendingKey(id)) === r.hash) save(pendingKey(id), null);
  if (!active.attempts.some((a) => a.hash === r.hash)) active.attempts.push(r);
  active.pendingHash = null;
  active.status = r.success ? 'paid' : 'open';
  recordOrder(active);
  quote = null;
  if (r.success) paid(r);
  else rejection(r);
}
function pending(hash, text = '', wait = true) {
  stage(
    stamp('Pending · No second signature') +
      intro(
        'Checking settlement.',
        text ||
          'The network has not confirmed this payment yet. Check the original transaction before taking another action.',
      ) +
      infoLine('Original transaction', hash) +
      proofLink(hash) +
      primary('reconcile', 'Check status', hash) +
      under(button('history', 'View payment history')),
  );
  clearTimeout(pollTimer);
  const id = active.id;
  if (wait)
    pollTimer = setTimeout(() => {
      if (!busy && page === 'pay' && active?.id === id && !$('pop').open)
        safely(() => reconcile(hash, false));
    }, 6500);
}
async function reconcile(hash, wait = true) {
  const id = active.id;
  clearTimeout(pollTimer);
  progress(
    'Checking the original payment.',
    'Reading the transaction hash without submitting another payment.',
    3,
  );
  let r;
  try {
    r = await api('reconcile', { id, hash });
  } catch (e) {
    if (e.status === 409 || e.status === 410) {
      const fresh = await api('order', { id }).catch(() => null);
      if (fresh?.status === 'paid' || fresh?.pendingHash) {
        active = fresh;
        recordOrder(fresh);
        if (fresh.status === 'paid') {
          save(pendingKey(id), null);
          return paid(latest(fresh));
        }
        return pending(fresh.pendingHash);
      }
      return pending(
        hash,
        'The server has no confirmed record for this hash. Keep the reference and check Stellar. The app will not resubmit it.',
        false,
      );
    }
    return pending(
      hash,
      'The network check failed. Keep this hash and check again when connected.',
      false,
    );
  }
  if (r.pending || r.hash !== hash) return pending(hash, '', wait);
  return settled(r);
}
async function loadBuyer(id, turn) {
  if (offline) return explainLive();
  const order = await api('order', { id });
  if (turn !== epoch) return;
  if (order.id !== id) throw Error('Invoice reference changed.');
  active = order;
  recordOrder(order);
  buyer = get(draftKey(id), null, true);
  const remembered = get(pendingKey(id));
  if (remembered && active.attempts.some((a) => a.hash === remembered)) save(pendingKey(id), null);
  if (order.status === 'paid') {
    save(pendingKey(id), null);
    return paid(latest(order));
  }
  // Restore the non-exportable key before reconciliation so a confirmed price
  // rejection during reload can offer its original buyer a safe retry.
  if (buyer) wallet = buyer.existing ? FSConnected.resume(buyer.publicKey) : await FSWallet.load(buyer.key);
  if (order.pendingHash || get(pendingKey(id))) return reconcile(order.pendingHash || remembered);
  if (order.status === 'expired')
    return stage(
      intro(
        'This invoice expired.',
        order.stale
          ? 'The demo issuer changed after a server restart. Ask Cedar Market for a new invoice.'
          : 'Ask the merchant for a new payment link.',
      ) + primary('history', 'See payment history'),
    );
  if (!buyer) return setup();
  if (!wallet)
    return stage(
      intro(
        'This wallet is unavailable.',
        'The original signing key was removed or expired. Check your invoice history before creating a different Testnet wallet.',
      ) +
        primary('history', 'Check payment history') +
        under(button('forget', 'Remove wallet reference')),
    );
  if (!buyer.info.claim) return externalForm();
  const last = latest(order);
  if (last && last.claim === buyer.info.claim) return rejection(last);
  await prepare();
}
async function forget() {
  const ref = buyer;
  if (!ref || get(pendingKey(active.id)))
    throw Error('Resolve pending payments before removing a wallet.');
  if (!ref.existing) await FSWallet.forget(ref.key);
  save(draftKey(active.id), null, true);
  buyer = wallet = quote = null;
  closeDialog();
  await loadBuyer(active.id, epoch);
}
function explainLive() {
  dialog(
    'Open the live checkout.',
    `<p><a href="https://github.com/Crackdevs/FirstSpend" target="_blank" rel="noreferrer">Get FirstSpend on GitHub ↗</a> and start its local Testnet server with Python 3.11 or newer.</p><pre>python run.py</pre>
 <a class="primary" href="http://127.0.0.1:18479/" target="_blank" rel="noreferrer">Open local checkout ${arrow}</a><p>No wallet extension or real funds are needed. This single file plays back recorded transactions.</p>`,
  );
}
function amountForm() {
  return `<section class="paper"><h2>Create an invoice</h2><p>Set the amount once. Your buyer gets a link with fixed terms.</p><form id="issue"><label for="due">Amount due</label><div class="amountbox"><input id="due" required value="35.00" maxlength="5" inputmode="decimal" autocomplete="off"><span>DEMO</span></div><button type="submit" class="primary">Create invoice ${arrow}</button></form>
 <div class="center">${button('pair', 'Create two at this price', 'quiet')}</div><div class="divider"></div>
 ${stamp('Try the demo')}<p>Issue two equal bills. Pay one in another tab. Only its matching reference should settle.</p>
 ${button('small', 'Try a 0.80 DEMO bill', 'quiet')}</section>`;
}
function status(o) {
  return {
    expired: 'Expired',
    open: o.attempts.length ? 'Unpaid · attempt failed' : 'Unpaid',
    paid: 'Paid',
    pending: 'Checking',
  }[o.status];
}
function orderCard(o, merchant = true) {
  const canPay = o.status === 'open';
  const id = o.id;
  const detail = canPay
    ? 'Expires ' + timeText(o.expires)
    : o.status === 'paid'
      ? 'Ledger ' + latest(o).ledger
      : o.stale
        ? 'Previous demo session'
        : timeText(o.expires);
  return `<article class="orderItem"><div class="row"><strong>${units(o.amount)}</strong><b class="${o.status === 'paid' ? 'ok' : 'open'}">${status(o)}</b></div>
 <p class="minor">${ref(id)} &nbsp; · &nbsp; ${detail}</p>
 <div class="actions">${canPay ? `<a class="outline" href="#pay/${id}" ${merchant ? 'target="_blank" rel="noopener"' : ''}>${merchant ? 'Open checkout ↗' : 'Continue'}</a>${merchant ? button('share', 'Link & QR', '', id) : ''}` : ''}
 ${button('history', o.status === 'paid' ? 'View receipt' : 'Details', '', id)}
 ${o.attempts.length || o.pendingHash ? button('verify', 'Verify on Stellar', '', id) : ''}</div></article>`;
}
const fromCache = (id) =>
  active?.id === id ? active : currentOrders.find((o) => o.id === id) || get('order:' + id);
const empty = `<p class="callout">New invoices will appear here with their own payment link and reference.</p>`;
async function refreshOrders(silent = false) {
  const results = await api('orders', { merchant: merchantToken() });
  if (page !== 'merchant' || !$('orders')) return;
  const changed = JSON.stringify(currentOrders) !== JSON.stringify(results.orders);
  currentOrders = results.orders;
  if (changed || !silent) {
    $('orders').innerHTML = currentOrders.map((o) => orderCard(o)).join('') || empty;
    $('count').textContent = `Invoices (${currentOrders.length})`;
  }
  $('sync').textContent = 'Updated ' + new Date().toLocaleTimeString();
}
function merchantBanner(description) {
  return toolbar('Merchant', '', explain() + (offline ? tryLive() : '<a class="outline" href="#checkout">View replay' + arrow + '</a>')) +
    `<div class="shop-banner"><div class="shop-info">${stamp(offline ? 'Recorded invoices' : 'Stellar Testnet')}<h2>${cedarMark}Cedar Market</h2><p>${description}</p></div>${engraving}</div>`;
}
function recordedMerchant() {
  const sample = DEMO.story;
  app.innerHTML =
    merchantBanner('Two invoices for 35 DEMO. Only the matching one was paid.') +
    `<div class="columns"><section class="paper"><h2>Payment confirmed</h2><p>A price limit stopped the first attempt. The buyer raised the limit and paid with the same payout.</p>
    ${row('Paid to the shop', units(sample.amount), 'total')}
    ${primary('proof', 'Compare both attempts')}
    ${under(button('live', 'Set up a live test ↗'))}</section>
    <section class="paper"><h2>Invoices (2)</h2><p>Recorded at the end of this Testnet run.</p>
    <article class="orderItem">${row(ref(sample.id), '35.00 DEMO')}<strong class="ok">Paid · Ledger ${DEMO.paid.ledger}</strong>
    ${proofLink(DEMO.paid.hash, 'See the payment')}</article>
    <article class="orderItem">${row(ref(DEMO.other), '35.00 DEMO')}<strong class="open">Unpaid at capture</strong>
    ${minor('The local order book records this state. No transaction was submitted for this bill.')}</article></section></div>`;
}
async function merchant() {
  app.className = 'workspace';
  if (offline) return recordedMerchant();
  app.innerHTML =
    merchantBanner('Create a bill, share its link and verify the payment on Stellar.') +
    `
 <div class="columns">${amountForm()}<div class="paper"><div class="access"><h2 id="count">Invoices</h2>${button('reloadOrders', 'Refresh')}</div><p id="sync" class="minor" role="status">Opening your invoices…</p><div id="orders"></div></div></div>` +
    minor(
      'Links last one hour. Keep this tab for your invoice list. Individual links and receipts survive a refresh.',
    );
  await refreshOrders();
  refreshTimer = setInterval(() => {
    if (!busy && page === 'merchant' && !document.hidden)
      refreshOrders(true).catch(() => {
        if ($('sync')) $('sync').textContent = 'Offline · Refresh to check the latest status.';
      });
  }, 4500);
}
async function issue(count) {
  const amount = asPrice($('due').value);
  for (let i = 0; i < count; i++) await api('issue', { merchant: merchantToken(), amount });
  await refreshOrders();
  notice(count === 1 ? 'Invoice created' : 'Two invoices created with distinct references');
}
function share(id) {
  const o = fromCache(id);
  dialog(
    'Share this invoice',
    `<p>${orderName(o)}</p><img class="qr" src="/api/qr/${id}" alt="QR code for this invoice"><code class="copytext">${escapeText(linkTo(id))}</code>` +
      minor(
        localURL
          ? 'Local link · Open in a second tab or browser on this computer. Phone scanning requires the same HTTPS checkout host.'
          : 'The QR code opens this invoice on the same HTTPS host.',
      ) +
      primary('copy', 'Copy payment link', linkTo(id)) +
      `<div class="center"><a href="#pay/${id}" target="_blank" rel="noopener">Open checkout ↗</a></div>`,
  );
}

function receiptHistory(o, replayOnly = false) {
  const items = o.attempts
    .map((r, i) => {
      const desc = r.success
        ? `The shop received ${units(r.invoice)}. The buyer kept ${units(r.buyerTokens)}${r.cap ? ' and converted ' + units(r.cost) + ' into ' + num(r.xlm || '0.60') + ' XLM' : ''}.`
        : `The shop received zero.${r.code === 'op_over_source_max' ? ` The conversion exceeded the ${units(r.cap)} limit.` : ''}${r.claimAvailable ? ` The ${units(r.total)} payout was still claimable at this ledger.` : ' Claim availability was not confirmed.'}`;
      return `<section class="timeitem ${r.success ? 'ok' : 'open'}"><b>${i + 1} · ${r.success ? 'Paid' : 'Rolled back'}</b> &nbsp; ${r.ledger}
 <p>${desc}</p>${minor('Claim ' + short(r.claim.slice(8), 6) + ' · Fee paid by sponsor ' + ledgerFee(r))}
 <div class="actions">${proofLink(r.hash, 'View transaction')}${replayOnly ? '' : button('verify', 'Verify on Stellar', '', o.id + ':' + r.hash)}</div>
 <details><summary>Full reference</summary>${infoLine('Transaction', r.hash)}${infoLine('Claim ID', r.claim)}${infoLine('Buyer', r.buyer)}${minor('Ongoing sponsorships after the transaction · ' + r.sponsoring)}</details>
 </section>`;
    })
    .join('');
  return (
    `<p><b>${orderName(o)}</b> · ${status(o)}</p>` +
    (o.attempts.length > 1 && new Set(o.attempts.map((r) => r.claim)).size === 1
      ? `<p>Both attempts used the same claim. The last confirmed result is shown below.</p>`
      : '') +
    (items || (!o.pendingHash ? `<p>There are no confirmed attempts on this invoice yet.</p>` : '')) +
    (o.pendingHash
      ? `<p>Waiting for Stellar to confirm the original transaction.</p>${proofLink(o.pendingHash)}${button('verify', 'Check original hash', 'quiet', o.id)}`
      : '') +
    `<details><summary>Invoice and destination</summary>${details(o)}</details>` +
    (replayOnly
      ? `<p class="minor">Recorded Testnet results. The walkthrough never sends a transaction.</p>`
      : primary('save', 'Download receipt', o.id))
  );
}
async function openHistory(id) {
  const o = id ? fromCache(id) : active;
  if (page === 'checkout') return active.attempts.length === 2
    ? showProof()
    : dialog('Recorded receipt', receiptHistory(active, true) + primary('proof', 'Compare both recorded attempts'));
  let fresh = o;
  try {
    fresh = await api('order', { id: o.id });
    if (active?.id === o.id) {
      active = fresh;
      recordOrder(fresh);
    } else if (page === 'receipts') recordOrder(fresh);
  } catch {
    dialog('Saved copy · offline', minor('Refresh to check the current status.') + receiptHistory(o));
    return;
  }
  if (currentOrders.some((v) => v.id === o.id))
    currentOrders = currentOrders.map((v) => (v.id === o.id ? fresh : v));
  dialog('Payment history', receiptHistory(fresh));
}
async function verifyOrder(value) {
  const [id, attempt] = value.split(':');
  const order = fromCache(id),
    hash = attempt || order.pendingHash || latest(order)?.hash;
  if (!hash) return;
  dialog(
    'Checking Stellar…',
    `<p>Reading the original transaction. Confirming the signed order reference, asset, destination, amount and ledger result.</p>` +
      proofLink(hash),
  );
  const result = await api('verify', { id, hash });
  if (result.notSubmitted && result.orderId === id && result.hash === hash) {
    if (page === 'merchant') await refreshOrders();
    return dialog('This attempt never settled',
      '<p>No funds moved on this attempt. Refresh the invoice to see its current status.</p>' +
      primary('refresh', 'Refresh status'));
  }
  if (result.pending)
    return dialog(
      'Still unconfirmed',
      `<p>Check the original hash. Do not take another payment for this order.</p>` +
        proofLink(hash) +
        primary('verify', 'Check again', value),
    );
  if (result.hash !== hash || result.orderId !== id || result.invoice !== order.amount)
    throw Error('Ledger result mismatch.');
  if (!$('pop').open) return;
  dialog(
    result.success ? 'Payment verified.' : 'Rollback verified.',
    `<p>Stellar Testnet confirms the signed reference for <b>${ref(id)}</b>. This check uses the payment operation in this transaction, independently of the shop’s balance.</p><hr>` +
      row('Credited to Cedar Market', units(result.shopTokens)) +
      row('Ledger', result.ledger) +
      row('Conversion', units(result.cost)) +
      row('Ongoing sponsorships', result.sponsoring) +
      infoLine('Order ID', id) +
      infoLine('Destination', order.shop) +
      proofLink(hash) +
      primary('history', 'View full history', id),
  );
  if (page === 'merchant') await refreshOrders();
}
function download(order) {
  const url = URL.createObjectURL(
    new Blob(
      [
        JSON.stringify(
          { network: 'stellar:testnet', retrievedAt: new Date().toISOString(), order },
          null,
          2,
        ),
      ],
      { type: 'application/json' },
    ),
  );
  const a = document.createElement('a');
  a.href = url;
  a.download = 'FirstSpend-' + ref(order.id) + '.json';
  a.click();
  setTimeout(() => URL.revokeObjectURL(url), 30000);
}
// Public replay only. No request runs on page load, in the study, or from the signing app.
const readback = (group) => !research && offline && location.protocol === 'https:'
  ? `<div class="readback">${button('readback', icon('stellar') + ' Check against Stellar', 'outline', group)}
      <p class="minor" role="status">Compare the recorded hashes, ledger numbers and outcomes with Testnet.</p></div>`
  : '';
async function compareLedger(group) {
  const box = $('pop').querySelector('.readback');
  if (!box || research || !offline || location.protocol !== 'https:') return;
  const results = group === 'returning'
    ? [DEMO.wallet.first, DEMO.wallet.again, DEMO.wallet.returned]
    : [DEMO.failed, DEMO.paid];
  const status = box.querySelector('[role="status"]');
  status.textContent = 'Reading Stellar Testnet…';
  const checked = await Promise.all(results.map(async r => {
    try {
      if (!hashPattern.test(r.hash)) return 'mismatch';
      const raw = await fetch(horizon + r.hash, {cache:'no-store', credentials:'omit',
        referrerPolicy:'no-referrer', redirect:'error', signal:AbortSignal.timeout(12000)});
      if (!raw.ok) return 'unavailable';
      const row = await raw.json();
      return row.hash === r.hash && row.ledger === r.ledger && row.successful === r.success
        ? 'match' : 'mismatch';
    } catch { return 'unavailable'; }
  }));
  const count = checked.filter(c => c === 'match').length;
  status.textContent = checked.includes('mismatch') ? 'A record differs. Check the original transactions before relying on this replay.'
    : count === checked.length ? `All ${count} hashes, ledger numbers and outcomes match Stellar Testnet. The local verifier also checks the signed invoice terms.`
    : `${count} of ${checked.length} matched. Other records are unavailable. Testnet history may expire.`;
  status.classList.toggle('ok', count === checked.length);
}
function walletProof() {
  const { first, again, returned, opening, payout } = DEMO.wallet;
  dialog('One wallet, two purchases.',
    '<p>We used a disposable account created before checkout. This was a team test using the Stellar SDK.</p>' +
    '<h3>First purchase</h3><p>The wallet had 0.15 XLM free. It needed another 0.35 XLM to keep change.</p>' +
    row('Pending payout', units(first.total)) + row('Cedar Market', units(first.shopTokens)) +
    row('Converted to ' + num(first.xlm) + ' XLM', units(first.cost)) + row('Change', units(first.buyerTokens), 'total') +
    `<div class="actions">${proofLink(opening, 'Wallet creation')}${proofLink(payout, 'Payout')}${proofLink(first.hash, 'First payment')}</div>` +
    '<h3>Second purchase</h3><p>The same wallet paid the full payout. Its existing trustline stayed open.</p>' +
    row('Cedar Market', units(again.shopTokens)) + row('Converted to XLM', units(again.cost)) +
    proofLink(again.hash, 'Second payment') +
    '<h3>When the sender took it back</h3><p>A separate payout reached its return time. The sender recovered it. Checkout refused a fresh quote and the local invoice stayed unpaid.</p>' +
    proofLink(returned.hash, 'Sender recovery') + readback('returning'));
}
function showProof() {
  const o = { ...DEMO.story, attempts: [DEMO.failed, DEMO.paid], status: 'paid' };
  dialog(
    'One claim. Two attempts.',
      readback('attempts') + receiptHistory(o, true) +
      (DEMO.other
        ? `<p>A second ${units(o.amount)} invoice, ${ref(DEMO.other)}, remained unpaid in the local order book when this proof was captured.</p>`
          : '') + (research ? '' : under(button('walletProof', 'See the returning wallet test ' + arrow, 'side'))),
  );
}
async function receipts() {
  app.className = 'workspace';
  const proof = `<section class="paper">
    <div class="access"><h2>Recorded checkout</h2><span class="ok">${icon('success')}Paid</span></div>
    <p class="receipt-desc">Cedar Market · ${ref(DEMO.story.id)}</p>
    ${row('Pending payout', units(DEMO.paid.total))}
    ${row('Paid to the shop', units(DEMO.paid.invoice))}
    ${row('Converted to XLM', units(DEMO.paid.cost))}
    ${row('Change in wallet', units(DEMO.paid.buyerTokens), 'total')}
    ${primary('proof', 'Compare both attempts')}</section>`;
  const extra = `<section class="paper more-receipts"><h2>Returning wallet</h2>
    <p>One wallet paid two bills. It bought XLM only on the first purchase. A third payout went back to its sender.</p>
    ${button('walletProof', 'Inspect the three outcomes' + arrow, 'outline')}<div class="divider"></div>
    ${DEMO.small ? `<h2>Small payout</h2>
    <p>A separate test account sent 1.04 DEMO. After paying the shop, the wallet used ${units(DEMO.small.cost)} to buy XLM.</p>
    ${row('Cedar Market', units(DEMO.small.shopTokens))}
    ${row('Converted to XLM', units(DEMO.small.cost))}
    ${row('Change in wallet', units(DEMO.small.buyerTokens))}
    ${minor('Of the 0.60 XLM bought, 0.50 supports the trustline and 0.10 is available. The sponsor paid the network fee.')}
    <div class="actions">${DEMO.smallOrigin ? proofLink(DEMO.smallOrigin, 'External payout') : ''}${proofLink(DEMO.small.hash, 'Shop payment')}</div><div class="divider"></div>` : ''}
    <details><summary>Earlier Testnet experiments</summary>${RECORD.transactions.map((r) => proofLink(r.hash, escapeText(r.step.replaceAll('_', ' ')) + ' · ' + r.ledger)).join('')}</details></section>`;
  const local = offline ? '' : `<section class="paper"><div class="access"><h2>Your checkouts</h2>${button('refresh','Refresh')}</div>
    <div id="receipts">${minor('Checking this browser’s invoices…')}</div></section>`;
  app.innerHTML = toolbar('Receipts', '', explain() + '<a class="outline" href="#checkout">Back to checkout' + arrow + '</a>') +
    `<div class="columns">${local || proof}<div class="archive">${local ? proof : ''}${extra}</div></div>`;
  if (offline) return;
  const ids = get('visited', []).filter((id) => orderPattern.test(id));
  const all = await Promise.all(
    ids.map(async (id) => {
      try {
        const o = await api('order', { id });
        save('order:' + id, o);
        return o;
      } catch {
        const o = get('order:' + id);
        return o ? { ...o, local: true } : null;
      }
    }),
  );
  if (!$('receipts')) return;
  currentOrders = all.filter(Boolean);
  $('receipts').innerHTML =
    currentOrders
      .map((o) => (o.local ? minor('Saved copy · refresh to verify') : '') + orderCard(o, false))
      .join('') || minor('Live invoices you open in this browser will appear here.');
}
async function clipboard(text) {
  try {
    await navigator.clipboard.writeText(text);
    if ($('pop').open) closeDialog();
    notice('Copied to clipboard');
  } catch {
    dialog('Copy this text', `<code class="copytext">${escapeText(text)}</code>`);
  }
}
function go(to) {
  if (location.hash === '#' + to) return route();
  location.hash = to;
}
async function act(key, value) {
  switch (key) {
    case 'theme': {
      const mode = document.documentElement.dataset.theme === 'light' ? 'dark' : 'light';
      save('theme', mode);
      theme(mode);
      document.querySelector('[data-act="theme"]').focus({ preventScroll: true });
      return;
    }
    case 'guide':
      return dialog('Try the recorded checkout',
        '<h3>1. Stop the first payment</h3><p>Choose “Replay the failed attempt”. The conversion costs more than the buyer allowed. Check what happened to the payout.</p>' +
        '<h3>2. Review the new limit</h3><p>Compare the quote with the new limit. Replay the payment or leave the payout unclaimed.</p>' +
        '<h3>3. Check the receipt</h3><p>Compare the two attempts and open their Stellar records. Both refer to the same payout.</p>' +
        (page === 'checkout' ? primary('close', 'Back to checkout') : '<a class="primary" href="#checkout">Open checkout' + arrow + '</a>'));
    case 'help':
      return help();
    case 'close':
      return closeDialog();
    case 'about':
      return terms();
    case 'live':
      closeDialog();
      return offline ? explainLive() : go('merchant');
    case 'reset':
    case 'leave':
      closeDialog();
      return page === 'checkout' ? recorded() : go('receipts');
    case 'refresh':
      return route();
    case 'reloadOrders':
      return refreshOrders();
    case 'exact':
      $('payout').value = active.amount;
      return;
    case 'default':
      $('payout').value = '50.00';
      return;
    case 'small':
      $('due').value = '0.80';
      $('due').focus();
      return;
    case 'pair':
      return issue(2);
    case 'copy':
      return clipboard(value);
    case 'share':
      return share(value);
    case 'history':
      return openHistory(value);
    case 'verify':
      return verifyOrder(value);
    case 'proof':
      return showProof();
    case 'walletProof':
      return walletProof();
    case 'readback':
      return compareLedger(value);
    case 'save':
      return download(fromCache(value));
    case 'command':
      return dialog(
        'Create an external payout',
        `<p>Run this command from the project folder with the dependencies installed. A disposable sender creates a Testnet payout with a 24-hour recovery condition.</p><pre>${externalCommand()}</pre><p>Paste the claim ID here. The sender key expires when the command exits. For a live return test, use the recovery exercise in the README.</p>` +
          primary('copy', 'Copy command', externalCommand()),
      );
    case 'conversion':
      return conversion();
    case 'connect':
      return start(true);
    case 'forget':
      if (buyer?.existing) return dialog('Leave this checkout?',
        '<p>FirstSpend will forget this checkout session. Your Varial account and any unclaimed payout stay in your wallet. Manage site access in Varial.</p>' +
        primary('remove', 'Leave checkout') + under(button('close', 'Cancel')));
      return dialog(
        'Remove this wallet?',
        `<p>The disposable signing key will be deleted from this browser. You’ll lose access to any unspent test tokens. The invoice history remains.</p>` +
          primary('remove', 'Remove disposable wallet') +
          under(button('close', 'Keep wallet')),
      );
    case 'remove':
      return forget();
    case 'fresh':
      return prepare();
    case 'test':
      return prepare('0.10', true);
    case 'fail':
      active.attempts = [DEMO.failed];
      return rejection(DEMO.failed);
    case 'retry':
      return page === 'checkout' ? payment(true) : prepare('0.15', true);
    case 'review':
      if (page !== 'checkout' && quote.expires < now() + 10) return prepare('0.15', true);
      return payment(true);
    case 'back':
      if (page !== 'checkout' && cap === '0.10' && Number(quote.cost) > 0.1) return prepare();
      return payment();
    case 'approve':
      return approve();
    case 'reconcile':
      return reconcile(value);
  }
}
async function route() {
  clearInterval(refreshTimer);
  clearTimeout(pollTimer);
  closeDialog();
  const turn = ++epoch;
  const [name, id] = location.hash.slice(1).split('/');
  page = ['pay', 'receipts', 'merchant'].includes(name) ? name : 'checkout';
  active = buyer = wallet = quote = cap = null;
  currentOrders = [];
  nav(page);
  app.className = '';
  app.innerHTML = '<p role="status">Opening checkout…</p>';
  window.scrollTo(0, 0);
  document.title =
    'FirstSpend · ' +
    { checkout: 'Recorded checkout', pay: 'Cedar Market', merchant: 'Merchant', receipts: 'Receipts' }[
      page
    ];
  try {
    if (page === 'checkout') return recorded();
    if (page === 'pay') {
      if (!orderPattern.test(id) || offline) {
        app.innerHTML = '<a href="#checkout">Back to the recorded checkout</a>';
        if (offline) return explainLive();
        throw Error('Invalid invoice link. Ask the merchant for a new one.');
      }
      if (!busy) return safely(() => loadBuyer(id, turn));
      return await loadBuyer(id, turn);
    }
    if (page === 'merchant') return await merchant();
    return await receipts();
  } catch (e) {
    if (turn === epoch) {
      app.innerHTML =
        '<section class="sheet paper"><h1>This page couldn’t load.</h1><p>' +
        escapeText(e.message) +
        '</p>' +
        primary('refresh', 'Try again') +
        '<div class="center"><a href="#checkout">Recorded checkout</a></div></section>';
    }
  }
}
document.addEventListener('click', (event) => {
  const control = event.target.closest('[data-act]');
  if (busy) {
    if (event.target.closest('a[href^="#"]')) event.preventDefault();
    return;
  }
  if (control) safely(() => act(control.dataset.act, control.dataset.val));
});
document.addEventListener('submit', (event) => {
  event.preventDefault();
  if (event.target.id === 'start') safely(start);
  if (event.target.id === 'attach') safely(attach);
  if (event.target.id === 'issue') safely(() => issue(1));
});
window.addEventListener('hashchange', () => {
  if (!busy) route();
});
window.addEventListener('pageshow', (event) => {
  if (event.persisted && !busy) route();
});
route();
