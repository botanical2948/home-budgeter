// Log balances page: "Same" buttons and a live "Change" column. The form works without this.
(function () {
  const gbp = new Intl.NumberFormat('en-GB', { style: 'currency', currency: 'GBP' });
  const rows = [...document.querySelectorAll('[data-balance-row]')];

  function parsePence(text) {
    const clean = text.replace(/[£,\s]/g, '');
    if (!/^\d+(\.\d{1,2})?$/.test(clean)) return null;
    return Math.round(parseFloat(clean) * 100);
  }

  function showChange(row) {
    const cell = row.querySelector('[data-change]');
    const input = row.querySelector('input');
    const last = row.dataset.last === undefined ? null : Number(row.dataset.last);
    const now = parsePence(input.value);
    cell.textContent = '';
    cell.className = 'num small';
    if (input.value.trim() === '' || now === null || last === null) return;
    const diff = now - last;
    if (diff === 0) {
      cell.textContent = 'No change';
      cell.classList.add('muted');
      return;
    }
    cell.textContent = (diff > 0 ? '+' : '−') + gbp.format(Math.abs(diff) / 100);
    // Owing less is good news, so a debt going down is shown as an improvement.
    const better = 'debt' in row.dataset ? diff < 0 : diff > 0;
    cell.classList.add(better ? 'delta-up' : 'delta-down');
  }

  function fillSame(row) {
    const input = row.querySelector('input');
    input.value = (Number(row.dataset.last) / 100).toFixed(2);
    showChange(row);
  }

  for (const row of rows) {
    const input = row.querySelector('input');
    input.addEventListener('input', () => showChange(row));
    const same = row.querySelector('[data-same]');
    if (same) {
      same.hidden = false;
      same.addEventListener('click', () => fillSame(row));
    }
    showChange(row);
  }

  const fill = document.querySelector('[data-fill-blanks]');
  if (fill && rows.some((r) => r.dataset.last !== undefined)) {
    fill.hidden = false;
    fill.addEventListener('click', () => {
      for (const row of rows) {
        if (row.dataset.last !== undefined && row.querySelector('input').value.trim() === '') {
          fillSame(row);
        }
      }
    });
  }
})();
