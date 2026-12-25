
// Optional study entry point. Answers never enter the replay, URL or browser storage.
(() => {
  const id = nonce().slice(0, 10);
  let data = {}, started = 0, view = 'intro', reviewed = false;
  const choices = (name, label, options) =>
    '<label for="' + name + '">' + label + '</label><select id="' + name +
    '" name="' + name + '" required><option value="" disabled selected>Choose one…</option>' +
    Object.entries(options).map(([value, text]) =>
      '<option value="' + value + '">' + text + '</option>').join('') + '</select>';
  const next = label => '<button class="primary" type="submit">' + label + arrow + '</button>';
  const tip = text => '<p class="note">' + text + '</p>';
  const skip = (key, label) => button(key, label, 'secondary');
  const screen = (step, title, content, action) => {
    closeDialog();
    app.innerHTML = '<section class="study paper fade"><p class="kicker">' + step +
      '</p><h1 tabindex="-1">' + title + '</h1>' +
      (action ? '<form autocomplete="off">' + content + next(action) + '</form>' : content) +
      '</section>';
    app.querySelector('h1').focus({preventScroll: true});
    window.scrollTo(0, 0);
  };
  function introScreen() {
    $('nav').textContent = 'Research';
    screen('2 minutes · Stellar Testnet', 'A payment stopped. What would you do?',
      '<p>Help us test FirstSpend. You’ll see a recorded checkout and decide whether to try again. Stopping is a useful answer too.</p>' +
      '<p class="fine"><strong>Nothing moves.</strong> No wallet, sign-in, download or real money. Never share a key or recovery phrase.</p>' +
      tip('We keep your choices and time to decide in this tab. You can quit and clear them. Nothing is submitted automatically.') +
      tip('If you send your result, we may use the combined counts in our hackathon entry. A private reply reveals your chat profile to the recipient. We won’t publish names or messages.') +
      primary('begin', 'I agree · Start') +
      tip('<a target="_blank" rel="noreferrer" href="https://github.com/Crackdevs/FirstSpend/tree/main/docs/study">Inspect the source ↗</a>'));
  }
  function intake() {
    view = 'intake';
    $('nav').innerHTML = button('quit', 'Quit & clear');
    screen('01 / Before you try it', 'How do you use Stellar?',
      choices('role','Which describes you best?', {
        user:'I use a wallet for myself', builder:'I build on Stellar',
        both:'I do both', other:'Neither / prefer to skip'}) +
      choices('use','In the last 90 days, what did you receive on Stellar?', {
        claim:'An expected Mainnet payment to claim',
        direct:'A direct Mainnet payment',
        unwanted:'Unsolicited tokens or spam',
        test:'Testnet tokens only', none:'Nothing', unsure:'I’m unsure / prefer to skip'}) +
      tip('Pick the first match. Mainnet means real funds. Only count pending payments you expected, such as a transfer or payout. Ignore surprise tokens for that choice.') +
      choices('seen','Have you seen this FirstSpend checkout before?', {
        new:'No', seen:'Yes', unsure:'Unsure'}), 'Continue');
  }
  function lastPayment() {
    view = 'experience';
    screen('01 / Your last payment', 'What happened that time?',
      choices('need','When did you need those funds?', {
        bill:'That day, to pay for something', transfer:'That day, to send or cash out',
        later:'Later', never:'I had no plans to use them', unsure:'Unsure / prefer to skip'}) +
      choices('action','What did you actually do?', {
        paid:'Claimed and paid for something', sent:'Claimed and sent or cashed out',
        held:'Claimed and held it', wait:'Left it pending', alternate:'Used other funds instead',
        other:'Something else / unsure'}) +
      choices('block','What was the biggest difficulty?', {
        smooth:'None, it worked fine', xlm:'I needed more XLM',
        steps:'Too many steps', trust:'Unsure it was safe',
        time:'Had to wait', other:'Other / unsure'}), 'Try the checkout');
  }
  function task(mode) {
    view = mode;
    if (mode === 'failed') {
      page = 'checkout';
      recorded();
      act('fail');
      if (!$('prompt')) app.insertAdjacentHTML('afterbegin',
        '<p id="prompt" class="task"><b>02 / Recorded checkout</b>You owe Cedar Market 35 DEMO. Your first attempt stopped. Decide what you’d do next.</p>');
      if (!started) started = performance.now();
    } else if (mode === 'review') {
      reviewed = true;
      payment(true);
    } else {
      active.attempts = [DEMO.failed, DEMO.paid];
      active.status = 'paid';
      paid(DEMO.paid);
      $('prompt').innerHTML = '<b>02 / Recorded checkout</b>Take a look at the receipt, then finish the study.';
    }
    $('tools').querySelector('.sidegroup').remove();
    if (!$('finish')) app.insertAdjacentHTML('beforeend', '<div id="finish" class="task-end"></div>');
    $('finish').innerHTML = mode === 'paid' ? primary('answer', 'Answer a few questions') :
      button('stop', 'I’m stuck or would stop here');
    $('title').focus({preventScroll:true});
    window.scrollTo(0,0);
  }
  function decide(decision) {
    data.path = decision;
    data.seconds = String(Math.round((performance.now() - started) / 1000));
    if (decision === 'retried') return task('paid');
    questions();
  }
  function questions() {
    view = 'recall';
    const amount = (name, prompt, values) => choices(name, prompt,
      Object.fromEntries([...values.map(v => [v, v + ' DEMO']), ['unsure','Unsure']]));
    screen('03 / From memory', 'What just happened?',
      amount('pending','After the first attempt, how much was still claimable?', ['0.00','15.00','50.00']) +
      (data.path === 'retried' ?
        amount('shop','How much did Cedar Market receive in total?', ['0.00','35.00','70.00']) +
        amount('change','How much DEMO did you have left?', ['14.85','14.88','15.00']) +
        choices('cost','Besides the bill, what else happened to your DEMO?', {
          fee:'Paid the network fee', none:'None was used', xlm:'Bought XLM for the wallet', unsure:'Unsure'}) :
        choices('why','Why did you stop?', {
          cost:'Didn’t want to change the limit', caution:'Worried about paying twice',
          unclear:'I couldn’t tell what to do', no:'I’d rather leave it pending',
          other:'Another reason / unsure'})), 'Continue');
  }
  function preference() {
    view = 'choice';
    screen('04 / Your take', 'Would this fit your routine?',
      choices('prefer','For a bill like this, which would you choose?', {
        usual:'Claim, then pay separately', together:'Claim and pay in one go', other:'Pay another way',
        neither:'I wouldn’t have this need', unsure:'Unsure'}) +
      choices('issue','What gave you the most pause?', {
        none:'Nothing', change:'How much I would keep', cost:'Buying XLM',
        limit:'Changing the limit', trust:'Trusting the checkout', retry:'Whether I’d pay twice',
        other:'Something else / unsure'}) +
      choices('again','If you reply privately, may we ask you once to try a revision?', {
        no:'No, just this test', yes:'Yes, once in this chat'}), 'Preview my reply');
  }
  function results() {
    view = 'done';
    const lines = ['FirstSpend v1 ' + id,
      'role=' + data.role + ' use=' + data.use + ' seen=' + data.seen];
    if (data.use === 'claim') lines.push('need=' + data.need + ' action=' + data.action + ' block=' + data.block);
    lines.push('path=' + data.path + ' seconds=' + data.seconds + ' pending=' + data.pending,
      data.path === 'retried' ? 'shop=' + data.shop + ' change=' + data.change + ' cost=' + data.cost : 'why=' + data.why,
      'prefer=' + data.prefer + ' issue=' + data.issue + ' again=' + data.again);
    screen('Your reply · Unsent', 'One last step.',
      '<p>Copy this result and send it privately to the person who invited you. If you found the test in a group, use the original poster’s profile. Skip any unsolicited messages.</p>' +
      '<label for="result">Your answers and a random study ID</label>' +
      '<textarea id="result" readonly rows="6" spellcheck="false"></textarea>' +
      primary('copy-result','Copy my result') +
      '<p class="note" role="status" id="notice">Nothing has been sent. You can also leave without sharing.</p>' +
      tip('Optional in your reply — what would you have done in your usual wallet? Leave out names, balances, wallet details and screenshots.') +
      skip('quit','Clear this tab'));
    $('result').value = lines.join('\n');
  }
  async function copyResult() {
    const field = $('result'), message = $('notice');
    try {
      await navigator.clipboard.writeText(field.value);
      message.textContent = 'Copied. Paste into a private reply and send it there. This page sends nothing.';
    } catch {
      field.focus();
      field.select();
      message.textContent = 'Text selected. Choose Copy on your device, then paste it into a private reply.';
    }
  }
  function quit() {
    data = {};
    started = 0;
    reviewed = false;
    $('nav').textContent = 'Research';
    view = 'cleared';
    screen('Session ended', 'Answers cleared.',
      '<p>This tab has discarded your responses. You can close it now.</p>' +
      tip('Anything you copied or sent remains on your clipboard or in your chat.'));
  }
  document.addEventListener('submit', e => {
    e.preventDefault();
    Object.assign(data, Object.fromEntries(new FormData(e.target)));
    switch(view) {
      case 'intake': return data.use === 'claim' ? lastPayment() : task('failed');
      case 'experience': return task('failed');
      case 'recall': return preference();
      case 'choice': return results();
    }
  });
  document.addEventListener('click', e => {
    const key = e.target.closest('[data-act]')?.dataset.act;
    switch (key) {
      case 'begin': return intake();
      case 'quit': return quit();
      case 'retry': if (view === 'failed') task('review'); break;
      case 'back': if (view === 'review') task('failed'); break;
      case 'approve': if (view === 'review') decide('retried'); break;
      case 'leave': return decide(reviewed ? 'reviewed-left' : 'left');
      case 'stop': return decide(reviewed ? 'reviewed-stop' : 'stop');
      case 'answer': return questions();
      case 'history': if (view === 'paid') showProof(); break;
      case 'conversion': return conversion();
      case 'close': return closeDialog();
      case 'copy-result': return copyResult();
    }
  });
  introScreen();
})();
