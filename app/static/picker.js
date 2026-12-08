// Provider picker: suggests listed banks and lenders as you type. Click one, use the arrow keys
// and Enter, or just type the whole name. The server checks the name either way.
(function () {
  const data = document.getElementById('provider-choices');
  if (!data) return;
  const choices = JSON.parse(data.textContent);
  const key = (s) => s.toLowerCase().replace(/[^a-z0-9]/g, '');
  for (const c of choices) c.keys = [c.name, ...c.aliases].map(key);

  function find(text) {
    const k = key(text);
    return k ? choices.find((c) => c.keys.includes(k)) : null;
  }

  // Providers whose name (or another name for them, like "Amex") starts with what's typed.
  function matches(text) {
    const k = key(text);
    return k ? choices.filter((c) => c.keys.some((x) => x.startsWith(k))) : choices;
  }

  document.querySelectorAll('[data-picker]').forEach((box) => {
    const input = box.querySelector('input');
    const list = box.querySelector('ul');
    const logo = box.querySelector('.picker-logo');
    let shown = [];
    let active = -1;

    function showLogo() {
      const c = find(input.value);
      if (c && c.logo) { logo.src = c.logo; logo.hidden = false; box.classList.add('has-logo'); }
      else { logo.hidden = true; box.classList.remove('has-logo'); }
    }

    function close() {
      list.hidden = true;
      input.setAttribute('aria-expanded', 'false');
      input.removeAttribute('aria-activedescendant');
      active = -1;
    }

    function highlight(i) {
      const items = list.children;
      if (active >= 0 && items[active]) items[active].classList.remove('active');
      active = i;
      if (i >= 0 && items[i]) {
        items[i].classList.add('active');
        items[i].scrollIntoView({ block: 'nearest' });
        input.setAttribute('aria-activedescendant', items[i].id);
      }
    }

    // showAll: on first click, list everything (with the current choice highlighted) so a
    // provider that's already set can be changed without clearing the box first.
    function open(showAll) {
      const current = showAll ? find(input.value) : null;
      shown = current ? choices : matches(input.value);
      list.replaceChildren();
      if (!shown.length) {
        const li = document.createElement('li');
        li.className = 'picker-empty';
        li.textContent = 'Not on the list';
        list.append(li);
      }
      shown.forEach((c, i) => {
        const li = document.createElement('li');
        li.id = `${list.id}-${i}`;
        li.setAttribute('role', 'option');
        if (c.logo) {
          const img = document.createElement('img');
          img.src = c.logo; img.alt = ''; img.className = 'provider-logo provider-logo--inline';
          li.append(img);
        } else {
          const blank = document.createElement('span');
          blank.className = 'picker-blank';
          li.append(blank);
        }
        const name = document.createElement('span');
        name.textContent = c.name;
        li.append(name);
        // mousedown, not click, so it fires before the input loses focus.
        li.addEventListener('mousedown', (e) => { e.preventDefault(); choose(c); });
        list.append(li);
      });
      list.hidden = false;
      input.setAttribute('aria-expanded', 'true');
      active = -1;
      if (current) highlight(shown.indexOf(current));
      else if (input.value.trim() && shown.length) highlight(0);
    }

    function choose(c) {
      input.value = c.name;
      showLogo();
      close();
    }

    input.addEventListener('focus', () => { input.select(); open(true); });
    input.addEventListener('input', () => { showLogo(); open(false); });
    input.addEventListener('blur', () => {
      // Typed in full ("amex")? Tidy it to the listed name.
      const c = find(input.value);
      if (c) input.value = c.name;
      showLogo();
      close();
    });
    input.addEventListener('keydown', (e) => {
      if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
        e.preventDefault();
        if (list.hidden) open(true);
        const n = shown.length;
        if (!n) return;
        highlight(e.key === 'ArrowDown' ? (active + 1) % n : (active - 1 + n) % n);
      } else if (e.key === 'Enter' && !list.hidden && active >= 0 && shown[active]) {
        e.preventDefault();
        choose(shown[active]);
      } else if (e.key === 'Escape' && !list.hidden) {
        e.preventDefault();
        close();
      }
    });
    showLogo();
  });
})();
