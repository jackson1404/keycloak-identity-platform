(() => {
  function addBranding() {
    if (document.querySelector('.chainpilot-brand')) return;
    const panel = document.createElement('aside');
    panel.className = 'chainpilot-brand';
    panel.setAttribute('aria-label', 'ChainPilot AI');
    const intro = document.createElement('div');
    const brand = document.createElement('p');
    brand.className = 'chainpilot-brand-name';
    brand.textContent = 'CHAINPILOT AI';
    const title = document.createElement('h2');
    title.textContent = 'AI-powered trading for the next generation';
    const description = document.createElement('p');
    description.textContent = 'Trade stablecoins and tokenized stocks with an intelligent blockchain agent.';
    intro.append(brand, title, description);
    const features = document.createElement('div');
    features.className = 'chainpilot-features';
    [
      ['AI Trading Agent', 'Chat and execute smart trades'],
      ['Stablecoin Payments', 'Secure and fast transactions'],
      ['Tokenized Stocks', 'Trade real-world assets on-chain']
    ].forEach(([name, detail]) => {
      const card = document.createElement('div');
      card.className = 'chainpilot-feature';
      const heading = document.createElement('strong');
      heading.textContent = name;
      const text = document.createElement('span');
      text.textContent = detail;
      card.append(heading, text);
      features.append(card);
    });
    panel.append(intro, features);
    document.body.prepend(panel);
    document.body.classList.add('chainpilot-themed');
  }
  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', addBranding, { once: true });
  } else {
    addBranding();
  }
})();
