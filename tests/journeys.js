/* Served only by tests/journeys.py. The two frames use the shipping UI and
 * independent page state. Only the isolated server fakes ledger settlement. */
'use strict';

const buyer = document.getElementById('flow');
const shop = document.getElementById('shopcase');
const statusLine = document.getElementById('status');
const steps = document.getElementById('checks');
const find = (frame, css) => frame.contentDocument?.querySelector(css);
const all = (frame, css) => [...(frame.contentDocument?.querySelectorAll(css) || [])];
const words = (element) => element.textContent.replace(/\s+/g, ' ').trim();
const control = (name) => '[data-act="' + name + '"]';
const action = (name) => '#stage ' + control(name);
const idle = (frame) => find(frame, '#app')?.getAttribute('aria-busy') !== 'true';

function assert(ok, message) {
  if (!ok) throw new Error(message);
}
function pass(label) {
  const line = document.createElement('li');
  line.textContent = 'Passed · ' + label;
  steps.append(line);
}
async function wait(frame, description, predicate) {
  statusLine.textContent = description;
  const deadline = performance.now() + 15000;
  while (performance.now() < deadline) {
    if (idle(frame) && predicate()) return;
    await new Promise((resolve) => setTimeout(resolve, 35));
  }
  const error = find(frame, 'dialog[open] #heading, #stage h2, #app h1');
  throw new Error(description + ' timed out' + (error ? ' (' + words(error) + ')' : ''));
}
const ready = (frame, css) => wait(frame, 'Waiting for ' + css, () => find(frame, css));
async function click(frame, css) {
  await ready(frame, css);
  find(frame, css).click();
}
async function reload(frame) {
  const oldDocument = frame.contentDocument;
  frame.contentWindow.location.reload();
  await wait(frame, 'Reloading invoice', () => frame.contentDocument !== oldDocument && find(frame, '#app'));
}
const close = (frame) => click(frame, '#pop[open] ' + control('close'));
const linkFor = (id) => location.origin + '/#pay/' + id;
const card = (column, id) => find(column, control('history') + '[data-val="' + id + '"]')?.closest('.orderItem');
const listCard = (id) => '#orders ' + control('history') + '[data-val="' + id + '"]';
const firstPage = (css) => ready(buyer, css);
const pay = (name) => click(buyer, action(name));
const due = (value) => assert(words(find(buyer, '#amount')).startsWith(value), 'Merchant amount changed');

function compareAttempts() {
  const timeline = all(buyer, '#pop[open] .timeitem');
  assert(timeline.length === 2, 'Expected two receipt entries');
  assert(words(timeline[0]).includes('Rolled back') && words(timeline[0]).includes('was still claimable'),
    'Rejection must explain historical claim availability');
  assert(words(timeline[1]).includes('Paid') && words(timeline[1]).includes('14.88 DEMO'),
    'Unexpected paid receipt');
  const claims = timeline.map((item) => [...item.querySelectorAll('code')].map(words)
    .find((s) => /^00000000[a-f0-9]{64}$/.test(s)));
  assert(claims[0] && claims[0] === claims[1], 'Both receipts must refer to one payout');
  const links = timeline.map((item) => item.querySelector('a.proof').href);
  assert(links[0] !== links[1] && links.every((s) => /^https:\/\/horizon-testnet\.stellar\.org\/transactions\/[0-9a-f]{64}$/.test(s)),
    'Each attempt needs its own Testnet transaction reference');
}

async function run() {
  assert(isSecureContext && crypto.subtle, 'Use the separate local journeys server and a modern browser');
  buyer.src = '/#checkout';
  await firstPage(action('review'));
  due('35.00');
  const statuses = () => all(buyer, '.invoice-state').map(words).join(' / ');
  assert(statuses() === 'Unpaid / Unpaid', 'Replay leaked a future payment');
  assert(words(find(buyer, '#stage')).includes('14.85 DEMO'), 'Minimum change missing');
  assert(words(find(buyer, '#stage')).includes('14.88 DEMO'), 'Estimate missing');
  await pay('conversion');
  await firstPage('#pop[open] #heading');
  assert(words(find(buyer, '#content')).includes('0.50 XLM'), 'Reserve explanation missing');
  await close(buyer);
  await click(buyer, '#tools ' + control('fail'));
  await firstPage(action('retry'));
  assert(statuses() === 'Unpaid · payment stopped / Unpaid', 'A stopped replay marked an invoice paid');
  assert(words(find(buyer, '#stage')).includes('0.00 DEMO'), 'Failed attempt credited the merchant');
  await pay('retry');
  await firstPage(action('approve'));
  assert(words(find(buyer, '#stage')).includes('0.10 → 0.15'), 'Retry did not disclose the limit change');
  await pay('approve');
  assert(statuses() === 'Paid / Unpaid', 'Replay did not isolate the matching invoice');
  assert(find(buyer, '.left[data-paid="true"]'), 'Paid artwork missing');
  await pay('history');
  await firstPage('#pop[open] .timeitem');
  compareAttempts();
  await close(buyer);
  await click(buyer, '#tools ' + control('reset'));
  await firstPage(action('review'));
  assert(statuses() === 'Unpaid / Unpaid', 'Restart retained the previous payment');
  await pay('review');
  await pay('approve');
  await pay('history');
  await firstPage('#pop[open] .timeitem');
  assert(all(buyer, '#pop .timeitem').length === 1, 'Direct replay added a failed attempt');
  await close(buyer);
  pass('Recorded rejection, revised limit, retry and two linked receipts');

  shop.src = '/#merchant';
  await wait(shop, 'Opening merchant orders', () => find(shop, '#count')?.textContent.includes('('));
  const before = all(shop, '#orders .orderItem').length;
  await click(shop, control('pair'));
  await wait(shop, 'Creating two equal invoices', () => all(shop, '#orders .orderItem').length === before + 2);
  const ids = all(shop, '#orders ' + control('share')).slice(0, 2).map((b) => b.dataset.val);
  assert(ids.length === 2 && new Set(ids).size === 2 && ids.every((id) => /^[a-f0-9]{32}$/.test(id)),
    'Two equal bills need unique references');
  const [id, other] = ids;
  assert(ids.every((value) => words(card(shop, value)).includes('35.00 DEMO')), 'Invoice amount mismatch');
  await click(shop, control('share') + '[data-val="' + id + '"]');
  await wait(shop, 'Rendering the invoice QR', () => find(shop, '#pop[open] .qr')?.naturalWidth > 0);
  assert(find(shop, '.qr').getAttribute('src') === '/api/qr/' + id, 'QR belongs to another invoice');
  assert(words(find(shop, '.copytext')) === linkFor(id), 'Payment link changed');
  await close(shop);
  pass('Unique references, equal invoice amounts and a loaded QR bound to the chosen order');

  buyer.src = linkFor(id);
  await firstPage('#start');
  due('35.00');
  await click(buyer, control('exact'));
  assert(find(buyer, '#payout').value === '35.00', 'Exact payout does not match the bill');
  await click(buyer, control('default'));
  due('35.00');
  assert(find(buyer, '#payout').value === '50.00', 'Failed to reset only the payout');
  await click(buyer, '#start [type="submit"]');
  await firstPage(action('review'));
  assert(!words(find(buyer, '#stage')).includes('couldn’t save'), 'IndexedDB key storage unavailable');
  await reload(buyer);
  await firstPage(action('review'));
  due('35.00');
  pass('Invoice stays fixed while payout changes and the IndexedDB wallet survives refresh');

  await click(buyer, '#tools ' + control('test'));
  await pay('approve');
  await firstPage(action('reconcile'));
  const originalHash = words(find(buyer, '#stage code'));
  assert(/^[0-9a-f]{64}$/.test(originalHash), 'Pending hash was lost');
  await reload(buyer);
  await firstPage(action('retry'));
  assert(find(buyer, '#stage a.proof').href.endsWith(originalHash), 'Recovery switched transactions');
  await click(shop, control('reloadOrders'));
  await wait(shop, 'Checking the merchant rollback', () => words(card(shop, id)).includes('attempt failed'));
  pass('Lost response recovers by original hash, shows a rollback to the merchant and allows retry');

  await pay('retry');
  await pay('approve');
  await firstPage(action('history'));
  assert(words(find(buyer, '#stage')).includes('14.88 DEMO'), 'Incorrect change after retry');
  await pay('history');
  await firstPage('#pop[open] .timeitem');
  compareAttempts();
  await close(buyer);
  await reload(shop);
  await ready(shop, listCard(id));
  assert(words(card(shop, id).querySelector('b')) === 'Paid', 'Chosen order failed to settle');
  assert(words(card(shop, other).querySelector('b')) === 'Unpaid', 'Second invoice incorrectly paid');
  await click(shop, '#orders ' + control('verify') + '[data-val="' + id + '"]');
  await wait(shop, 'Verifying the matching payment', () => find(shop, '#heading')?.textContent.includes('Payment verified'));
  assert(words(find(shop, '#content')).includes(id), 'Verification references another order');
  await close(shop);
  await reload(buyer);
  await firstPage(action('history'));
  assert(!find(buyer, action('approve')) && !find(buyer, '#start'), 'Paid invoice can be paid again');
  pass('Only the right invoice settles and merchant verification and refresh preserve the result');

  await click(buyer, 'a[href="#receipts"]');
  await ready(buyer, '#receipts ' + control('history') + '[data-val="' + id + '"]');
  await click(buyer, '#receipts ' + control('history') + '[data-val="' + id + '"]');
  await firstPage('#pop[open] .timeitem');
  compareAttempts();
  await close(buyer);
  pass('Receipts view preserves both historical outcomes');

  await click(shop, control('small'));
  await click(shop, '#issue [type="submit"]');
  await wait(shop, 'Creating a small bill', () => all(shop, '#orders .orderItem').length === before + 3);
  const small = find(shop, '#orders ' + control('share')).dataset.val;
  buyer.src = linkFor(small);
  await firstPage('#start');
  due('0.80');
  assert(find(buyer, '#payout').value === '1.04', 'Wrong suggested small payout');
  await click(buyer, control('exact'));
  await click(buyer, '#start [type="submit"]');
  await firstPage(action('review'));
  assert(!find(buyer, action('conversion')), 'Exact payout should skip conversion');
  await pay('review');
  await pay('approve');
  await firstPage(action('history'));
  assert(words(find(buyer, '#stage')).includes('0.00 DEMO'), 'Exact payment should leave zero change');
  pass('Small payout suggestion and exact payment without conversion');

  async function newBill(price) {
    const count = all(shop, '#orders .orderItem').length;
    find(shop, '#due').value = price;
    await click(shop, '#issue [type="submit"]');
    await wait(shop, 'Issue ' + price, () => all(shop, '#orders .orderItem').length === count + 1);
    buyer.src = linkFor(find(shop, '#orders ' + control('share')).dataset.val);
    await firstPage('#start');
    due(price);
    find(buyer, '#payout').value = '1.04';
  }
  await newBill('0.94');
  await click(buyer, '#start [type="submit"]');
  await firstPage(action('review'));
  assert(words(find(buyer, '#stage')).includes('0.50 XLM'), 'Unexpected reserve amount');
  await pay('review');
  await firstPage(action('approve'));
  assert(!words(find(buyer, '#stage')).includes('failure test'), '0.10 cap misclassified');
  await pay('approve');
  await firstPage(action('history'));
  assert(words(find(buyer, '#stage')).includes('0.00 DEMO'), 'Change not capped at payout');
  pass('0.94 bill uses 0.10 remaining and buys only the required reserve');

  await newBill('0.96');
  await click(buyer, '#options summary');
  await click(buyer, '#external');
  await pay('connect');
  await firstPage('#claim');
  find(buyer, '#claim').value = '00000000' + 'bc'.repeat(32);
  await click(buyer, '#attach [type="submit"]');
  await firstPage(action('review'));
  assert(words(find(buyer, '#stage')).includes('0.35 XLM'), 'Existing wallet shortfall missing');
  await pay('review');
  await firstPage(action('approve'));
  assert(words(find(buyer, '#stage')).includes('sender can take'), 'Missing sender recovery disclosure');
  await pay('approve');
  await firstPage(action('history'));
  assert(words(find(buyer, '#stage')).includes('0.01 DEMO'), 'Wrong change for connected wallet');
  pass('Simulated extension signs a bounded, returnable payout for an existing account');

  await newBill('0.97');
  await click(buyer, '#start [type="submit"]');
  await firstPage(action('refresh'));
  assert(!find(buyer, action('approve')) && words(find(buyer, '#stage')).includes('No payment was submitted'),
    'Unaffordable quote reached signing');
  pass('Unaffordable conversion stops before approval');
}

async function finish(result, message) {
  document.documentElement.dataset.result = result;
  document.title = 'FirstSpend · ' + result;
  statusLine.textContent = message;
  try {
    await fetch('/journeys/' + result, { method: 'POST' });
  } catch {
    statusLine.textContent += ' · Test server disconnected before the result report.';
  }
}
run().then(
  () => finish('passed', 'All ' + steps.children.length + ' browser journeys passed.'),
  (error) => finish('failed', 'Failed after ' + steps.children.length + ' checks · ' + error.message),
);
