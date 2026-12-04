/* Chart rendering for goal and pot pages (Apache ECharts, served locally).
 *
 * Colours come from CSS custom properties in app.css, so light/dark mode each use their
 * own validated palette steps. Charts re-render when the OS colour scheme changes.
 * Server data is in pence; everything is converted to pounds here.
 */
(function () {
  const FONT = 'system-ui, -apple-system, "Segoe UI", sans-serif';
  const css = (name) => getComputedStyle(document.documentElement).getPropertyValue(name).trim();
  const theme = () => ({
    surface: css('--surface-1'),
    text: css('--text-primary'),
    text2: css('--text-secondary'),
    grid: css('--grid'),
    axis: css('--axis'),
    border: css('--border'),
    series: [1, 2, 3, 4, 5, 6, 7, 8].map((i) => css(`--series-${i}`)),
    pos: css('--diverge-pos'),
    neg: css('--diverge-neg'),
  });

  const pounds = (pence) => pence / 100;
  const gbp0 = new Intl.NumberFormat('en-GB', { style: 'currency', currency: 'GBP', maximumFractionDigits: 0 });
  const gbp2 = new Intl.NumberFormat('en-GB', { style: 'currency', currency: 'GBP', minimumFractionDigits: 2 });
  const dayFmt = new Intl.DateTimeFormat('en-GB', { day: 'numeric', month: 'short', year: 'numeric' });
  const monthShort = new Intl.DateTimeFormat('en-GB', { month: 'short', year: '2-digit' });
  const monthLong = new Intl.DateTimeFormat('en-GB', { month: 'long', year: 'numeric' });
  const signed = (v) => (v >= 0 ? '+' : '−') + gbp0.format(Math.abs(v));

  const parseDay = (iso) => {
    const [y, m, d] = iso.split('-').map(Number);
    return new Date(y, m - 1, d).getTime();
  };
  const esc = (s) => String(s).replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));

  /* A clean tick step (1, 2, 2.5 or 5 x 10^n) giving roughly `ticks` intervals. */
  function niceStep(span, ticks) {
    const raw = Math.max(span, 1) / ticks;
    const mag = Math.pow(10, Math.floor(Math.log10(raw)));
    for (const m of [1, 2, 2.5, 5, 10]) if (m * mag >= raw) return m * mag;
    return 10 * mag;
  }
  /* Axis from 0 (or below, for negatives) up to a clean max with even intervals. */
  function niceScale(hi, lo = 0, ticks = 5) {
    const step = niceStep(Math.max(hi, 0) - Math.min(lo, 0), ticks);
    return {
      max: Math.max(step, Math.ceil(hi / step) * step),
      min: lo < 0 ? Math.floor(lo / step) * step : 0,
      interval: step,
    };
  }

  /* One tick style per axis: in full below 10,000, compact (10K, 1.2M) on an axis that reaches it. */
  function moneyTicks(axisMax) {
    if (axisMax < 10000) return (v) => gbp0.format(v);
    return (v) => {
      if (v === 0) return '£0';
      const a = Math.abs(v), sign = v < 0 ? '−' : '';
      if (a >= 1e6) return `${sign}£${+(a / 1e6).toFixed(2)}M`;
      return `${sign}£${+(a / 1e3).toFixed(1)}K`;
    };
  }

  function tooltipBase(t) {
    return {
      backgroundColor: t.surface,
      borderColor: t.border,
      borderWidth: 1,
      padding: [8, 10],
      textStyle: { color: t.text, fontFamily: FONT, fontSize: 12 },
      extraCssText: 'box-shadow: 0 4px 16px rgba(0,0,0,.14); border-radius: 8px; min-width: 180px;',
    };
  }
  const tipTitle = (t, s) => `<div style="color:${t.text2};margin-bottom:4px">${esc(s)}</div>`;
  const tipRow = (color, label, value, dashed) => `
    <div style="display:flex;justify-content:space-between;gap:16px;align-items:center;line-height:1.7">
      <span style="display:flex;align-items:center;gap:6px">
        <span style="width:12px;height:0;border-top:2px ${dashed ? 'dashed' : 'solid'} ${color}"></span>${esc(label)}
      </span>
      <b style="font-variant-numeric:tabular-nums;font-weight:600">${value}</b>
    </div>`;

  const base = (t) => ({
    animationDuration: 300,
    textStyle: { fontFamily: FONT, color: t.text2 },
    grid: { left: 8, right: 16, top: 40, bottom: 8, containLabel: true },
  });
  const legend = (t) => ({
    type: 'scroll', top: 0, left: 0, itemWidth: 20, itemHeight: 8, itemGap: 16,
    textStyle: { color: t.text2, fontSize: 12 }, pageTextStyle: { color: t.text2 },
  });
  const timeAxis = (t) => ({
    type: 'time',
    axisLine: { lineStyle: { color: t.axis } },
    axisTick: { show: false },
    axisLabel: { color: t.text2, hideOverlap: true },
    splitLine: { show: false },
  });
  const valueAxis = (t, scale) => ({
    type: 'value',
    min: scale.min,
    max: scale.max,
    interval: scale.interval,
    axisLabel: { color: t.text2, formatter: moneyTicks(Math.max(Math.abs(scale.max), Math.abs(scale.min))) },
    splitLine: { lineStyle: { color: t.grid, width: 1, type: 'solid' } },
    axisLine: { show: false },
    axisTick: { show: false },
  });

  const mounted = [];
  function mount(el, build) {
    if (!el) return;
    const chart = echarts.init(el, null, { renderer: 'svg' });
    const render = () => chart.setOption(build(theme()), true);
    render();
    mounted.push(render);
    new ResizeObserver(() => chart.resize()).observe(el);
  }
  window.matchMedia('(prefers-color-scheme: dark)').addEventListener('change', () => mounted.forEach((r) => r()));

  /* Line of value over time, carrying the last point to today without a marker. */
  function balanceLine(t, points, extended, name) {
    return {
      name, type: 'line', z: 3,
      data: points.map(([d, p], i) =>
        extended && i === points.length - 1 ? { value: [d, pounds(p)], symbol: 'none' } : [d, pounds(p)]),
      color: t.series[0],
      lineStyle: { width: 2, cap: 'round', join: 'round' },
      symbol: 'circle', symbolSize: 8, showSymbol: points.length <= 48,
      itemStyle: { color: t.series[0], borderColor: t.surface, borderWidth: 2 },
      areaStyle: { color: t.series[0], opacity: 0.1 },
      emphasis: { scale: 1.4, focus: 'none' },
      endLabel: { show: true, color: t.text, fontWeight: 600, distance: 8, formatter: (p) => gbp0.format(p.value[1]) },
    };
  }

  /* Linear interpolation along a two-point reference line, or null outside it. */
  function along(line, x) {
    if (!line) return null;
    const [[d0, p0], [d1, p1]] = line;
    const x0 = parseDay(d0), x1 = parseDay(d1);
    if (x < x0 || x > x1 || x1 === x0) return null;
    return pounds(p0 + ((p1 - p0) * (x - x0)) / (x1 - x0));
  }

  /* Points roughly monthly along a two-point line, so the axis tooltip can snap along it. */
  function densify(line) {
    const [[d0, p0], [d1, p1]] = line;
    const x0 = parseDay(d0), x1 = parseDay(d1);
    const steps = Math.max(1, Math.round((x1 - x0) / (30.4375 * 864e5)));
    return Array.from({ length: steps + 1 }, (_, i) => {
      const x = x0 + ((x1 - x0) * i) / steps;
      return [x, pounds(p0 + ((p1 - p0) * i) / steps)];
    });
  }

  function goalProgress(el, data) {
    mount(el, (t) => {
      const target = pounds(data.target);
      const all = [...data.points, ...(data.ideal || []), ...(data.projection || [])].map(([, p]) => pounds(p));
      const yScale = niceScale(Math.max(target * 1.04, ...all));
      const series = [balanceLine(t, data.points, data.extendedToToday, 'Saved')];
      series[0].markLine = {
        silent: true, symbol: 'none', animation: false,
        lineStyle: { color: t.text2, width: 1, type: 'solid' },
        label: { color: t.text2, position: 'insideStartTop', formatter: `Target ${gbp0.format(target)}` },
        data: [{ yAxis: target }],
      };
      if (data.ideal) {
        series.push({
          name: 'Ideal path', type: 'line', z: 2, symbol: 'none', silent: true, color: t.text2,
          data: densify(data.ideal),
          lineStyle: { width: 1.5, type: [4, 4], color: t.text2 },
        });
      }
      if (data.projection) {
        series.push({
          name: 'Projection', type: 'line', z: 2, symbol: 'none', silent: true, color: t.series[0],
          data: densify(data.projection),
          lineStyle: { width: 2, type: [6, 4], color: t.series[0], opacity: 0.8 },
        });
      }
      return {
        ...base(t),
        grid: { ...base(t).grid, top: 16, right: 72 },  // legend is HTML, above the chart
        xAxis: timeAxis(t),
        yAxis: valueAxis(t, yScale),
        tooltip: {
          ...tooltipBase(t), trigger: 'axis',
          axisPointer: { type: 'line', lineStyle: { color: t.axis, width: 1 } },
          formatter: (params) => {
            const x = params[0].axisValue;
            const saved = params.find((p) => p.seriesName === 'Saved');
            const onSaved = saved && Math.abs(parseDay(saved.value[0]) - x) < 864e5;
            let html = tipTitle(t, dayFmt.format(new Date(x)));
            if (onSaved) html += tipRow(t.series[0], 'Saved', gbp0.format(saved.value[1]));
            const ideal = along(data.ideal, x);
            if (ideal !== null) html += tipRow(t.text2, 'Ideal path', gbp0.format(ideal), true);
            const proj = along(data.projection, x);
            if (proj !== null && !onSaved) {
              html += tipRow(t.series[0], 'Projection', gbp0.format(proj), true);
            }
            return html + `<div style="color:${t.text2};margin-top:4px">Target ${gbp0.format(target)}</div>`;
          },
        },
        series,
      };
    });
  }

  function stackedByPot(el, d) {
    mount(el, (t) => {
      const n = d.series.length;
      const totals = d.months.map((_, i) => d.series.reduce((s, x) => s + x.values[i], 0));
      const yScale = niceScale(pounds(Math.max(...totals)));
      return {
        ...base(t),
        legend: { ...legend(t), icon: 'roundRect', itemWidth: 10, itemHeight: 10, data: d.series.map((s) => s.name) },
        xAxis: {
          type: 'category', data: d.months,
          axisLine: { lineStyle: { color: t.axis } }, axisTick: { show: false },
          axisLabel: { color: t.text2, hideOverlap: true, formatter: (v) => monthShort.format(parseDay(v)) },
        },
        yAxis: valueAxis(t, yScale),
        tooltip: {
          ...tooltipBase(t), trigger: 'axis',
          axisPointer: { type: 'shadow', shadowStyle: { color: t.grid, opacity: 0.5 } },
          formatter: (params) => {
            const i = params[0].dataIndex;
            const last = i === d.months.length - 1;
            let html = tipTitle(t, monthLong.format(parseDay(d.months[i])) + (last ? ' (so far)' : ''));
            [...params].reverse().forEach((p) => { html += tipRow(p.color, p.seriesName, gbp0.format(p.value)); });
            return html + tipRow('transparent', 'Total', gbp0.format(pounds(totals[i])));
          },
        },
        series: d.series.map((s, i) => ({
          name: s.name, type: 'bar', stack: 'total', barMaxWidth: 24,
          data: s.values.map(pounds),
          itemStyle: {
            color: t.series[i], borderColor: t.surface, borderWidth: 1,
            borderRadius: i === n - 1 ? [4, 4, 0, 0] : 0,
          },
          emphasis: { focus: 'series' },
        })),
      };
    });
  }

  /* Monthly change columns. With { invert: true } (debts) a fall is the good direction. */
  function monthlyChange(el, d, opts = {}) {
    const good = (v) => (opts.invert ? v <= 0 : v >= 0);
    const words = opts.invert ? ['Paid down', 'Went up'] : ['Growth', 'Fall'];
    mount(el, (t) => {
      const vals = d.values.map(pounds);
      const yScale = niceScale(Math.max(0, ...vals), Math.min(0, ...vals), 4);
      return {
        ...base(t),
        grid: { ...base(t).grid, top: 16 },
        xAxis: {
          type: 'category', data: d.months,
          axisLine: { onZero: true, lineStyle: { color: t.axis } }, axisTick: { show: false },
          axisLabel: { color: t.text2, hideOverlap: true, formatter: (v) => monthShort.format(parseDay(v)) },
        },
        yAxis: valueAxis(t, yScale),
        tooltip: {
          ...tooltipBase(t), trigger: 'item',
          formatter: (p) => {
            const last = p.dataIndex === d.months.length - 1;
            return tipTitle(t, monthLong.format(parseDay(d.months[p.dataIndex])) + (last ? ' (so far)' : '')) +
              tipRow(p.color, good(p.value) ? words[0] : words[1], signed(p.value));
          },
        },
        series: [{
          name: 'Change', type: 'bar', barMaxWidth: 24,
          data: vals.map((v) => ({
            value: v,
            itemStyle: { color: good(v) ? t.pos : t.neg, borderRadius: v >= 0 ? [4, 4, 0, 0] : [0, 0, 4, 4] },
          })),
        }],
      };
    });
  }

  function potBalance(el, data) {
    mount(el, (t) => {
      const yScale = niceScale(Math.max(...data.points.map(([, p]) => pounds(p))) * 1.05);
      return {
        ...base(t),
        grid: { ...base(t).grid, top: 16, right: 72 },
        xAxis: timeAxis(t),
        yAxis: valueAxis(t, yScale),
        tooltip: {
          ...tooltipBase(t), trigger: 'axis',
          axisPointer: { type: 'line', lineStyle: { color: t.axis, width: 1 } },
          formatter: (params) => {
            const p = params[0];
            const carried = data.extendedToToday && p.dataIndex === data.points.length - 1;
            return tipTitle(t, dayFmt.format(parseDay(p.value[0])) + (carried ? ' (today, last known)' : '')) +
              tipRow(t.series[0], 'Balance', gbp2.format(p.value[1]));
          },
        },
        series: [balanceLine(t, data.points, data.extendedToToday, 'Balance')],
      };
    });
  }

  /* Debt over time: owed (muted) and the true debt after savings (accent), plus a projection to
     zero and a marker where a 0% deal ends. */
  function debtProgress(el, data) {
    mount(el, (t) => {
      const main = data.trueDebt || data.owed;
      const all = [...data.owed, ...(data.trueDebt || []), ...(data.start || [])].map(([, p]) => pounds(p));
      const yScale = niceScale(Math.max(...all, 1) * 1.05);
      const series = [balanceLine(t, main, data.extendedToToday, data.trueDebt ? 'True debt' : 'Owed')];
      if (data.trueDebt) {
        series.push({
          name: 'Owed', type: 'line', z: 2, color: t.text2,
          data: data.owed.map(([d, p], i) =>
            data.extendedToToday && i === data.owed.length - 1 ? { value: [d, pounds(p)], symbol: 'none' } : [d, pounds(p)]),
          lineStyle: { width: 2, color: t.text2 }, symbol: 'circle', symbolSize: 6, showSymbol: data.owed.length <= 48,
          itemStyle: { color: t.text2, borderColor: t.surface, borderWidth: 2 },
        });
      }
      if (data.projection) {
        series.push({
          name: 'Projection', type: 'line', z: 2, symbol: 'none', silent: true, color: t.series[0],
          data: densify(data.projection), lineStyle: { width: 2, type: [6, 4], color: t.series[0], opacity: 0.8 },
        });
      }
      if (data.start) {
        // Not logged balances: just where the debt began, joined to the first one logged.
        series.push({
          name: 'Start', type: 'line', z: 1, silent: true, color: t.text2,
          data: data.start.map(([d, p], i) => (i === 0 ? [d, pounds(p)] : { value: [d, pounds(p)], symbol: 'none' })),
          lineStyle: { width: 2, type: [6, 4], color: t.text2, opacity: 0.8 },
          symbol: 'circle', symbolSize: 6, itemStyle: { color: t.text2, borderColor: t.surface, borderWidth: 2 },
        });
      }
      const markers = [];
      if (data.interestFreeUntil) markers.push({ xAxis: data.interestFreeUntil, label: { formatter: '0% ends' } });
      if (data.endsOn) markers.push({ xAxis: data.endsOn, label: { formatter: 'End date' } });
      if (markers.length) {
        series[0].markLine = {
          silent: true, symbol: 'none', animation: false,
          lineStyle: { color: t.text2, width: 1, type: 'solid' },
          label: { color: t.text2, position: 'insideEndTop' },
          data: markers,
        };
      }
      const nearest = (line, x) => {
        if (!line) return null;
        let best = null;
        for (const [d, p] of line) if (parseDay(d) <= x + 864e5 / 2) best = p; else break;
        return best === null ? null : pounds(best);
      };
      return {
        ...base(t),
        grid: { ...base(t).grid, top: 16, right: 72 },
        xAxis: {
          ...timeAxis(t),
          // Keep the date markers in view even when the projection finishes before them.
          max: markers.length
            ? (v) => Math.max(v.max, ...markers.map((m) => parseDay(m.xAxis) + 14 * 864e5))
            : undefined,
        },
        yAxis: valueAxis(t, yScale),
        tooltip: {
          ...tooltipBase(t), trigger: 'axis',
          axisPointer: { type: 'line', lineStyle: { color: t.axis, width: 1 } },
          formatter: (params) => {
            const x = params[0].axisValue;
            const lastDay = parseDay(data.owed[data.owed.length - 1][0]);
            let html = tipTitle(t, dayFmt.format(new Date(x)));
            if (data.start && x < parseDay(data.owed[0][0]) - 864e5 / 2) {
              html += tipRow(t.text2, 'Started at', gbp0.format(pounds(data.start[0][1])));
            } else if (x <= lastDay + 864e5 / 2) {
              if (data.trueDebt) html += tipRow(t.series[0], 'True debt', gbp0.format(nearest(data.trueDebt, x)));
              html += tipRow(data.trueDebt ? t.text2 : t.series[0], 'Owed', gbp0.format(nearest(data.owed, x)));
            } else {
              const proj = along(data.projection, x);
              if (proj !== null) html += tipRow(t.series[0], 'Projection', gbp0.format(proj), true);
            }
            return html;
          },
        },
        series,
      };
    });
  }

  window.BudgetCharts = { goalProgress, stackedByPot, monthlyChange, potBalance, debtProgress };
})();
