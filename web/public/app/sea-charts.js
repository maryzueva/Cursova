(() => {
  const width = 320;
  const height = 250;
  // Палітри діаграм під тему інтерфейсу: кольори належності, тло, поле графіка, сітка, підписи.
  const THEMES = {
    dark: {
      colors: { friend: '#5BC8FF', hostile: '#FF6B61', neutral: '#7FCB8A', unknown: '#FFD60A' },
      theme: {
        bg: '#1F2F3D', plot: '#192836', grid: '#2E4252', ring: '#3E5568',
        ink: '#B4C2CD', strong: '#E6EDF2', line: '#7CC4F0', bar: '#3FA79E', barBg: '#24384A', depth: '#2E5A6E',
      },
    },
    light: {
      colors: { friend: '#4A93B2', hostile: '#C74848', neutral: '#80AD87', unknown: '#DBAD12' },
      theme: {
        bg: '#F3F6F8', plot: '#FFFFFF', grid: '#DBE5EB', ring: '#BBC8D0',
        ink: '#496071', strong: '#203C50', line: '#237595', bar: '#43938E', barBg: '#E3ECEF', depth: '#B6D5D7',
      },
    },
  };
  const colors = { ...THEMES.dark.colors };
  const theme = { ...THEMES.dark.theme };
  const groups = [['friend', 'Свої'], ['hostile', 'Противник'], ['neutral', 'Нейтральні'], ['unknown', 'Невідомі']];
  const rect = (x, y, w, h, fill) => `<rect x="${x}" y="${y}" width="${w}" height="${h}" fill="${fill}"/>`;
  const point = (x, y, color) => `<circle cx="${x}" cy="${y}" r="4" fill="${color}" stroke="${theme.bg}" stroke-width="1.2"/>`;
  const line = (x1, y1, x2, y2, stroke = theme.grid) =>
    `<path d="M${x1} ${y1}L${x2} ${y2}" fill="none" stroke="${stroke}"/>`;
  const escapeText = (value) => String(value).replace(/[&<>]/g, (char) =>
    ({ '&': '&amp;', '<': '&lt;', '>': '&gt;' })[char]);
  const label = (x, y, value, anchor = 'start', strong = false) =>
    `<text x="${x}" y="${y}" text-anchor="${anchor}" fill="${strong ? theme.strong : theme.ink}" font-size="12" font-weight="${strong ? 650 : 500}">${escapeText(value)}</text>`;
  const tick = (value) => Number(value.toFixed(1)).toLocaleString('uk-UA');
  const legend = () => groups.map(([key, name], index) => {
    const x = [9, 60, 140, 230][index];
    return point(x + 4, 235, colors[key]) + label(x + 12, 239, name);
  }).join('');
  // Значення під діаграмою: для кожної намальованої діаграми запамʼятовуємо функцію,
  // що за точкою viewBox повертає текст. Ключ — сам data-URL, тож значення завжди
  // відповідає саме тій картинці, яку бачить оператор.
  const INSPECT_KEEP = 32;
  const inspections = new Map();
  const pair = (xName, x, yName, y) => `${xName}: ${tick(x)} · ${yName}: ${tick(y)}`;
  function wrap(body, inspect) {
    const image = 'data:image/svg+xml;charset=utf-8,' + encodeURIComponent(
      `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 ${width} ${height}" font-family="system-ui">${rect(0, 0, width, height, theme.bg)}${body}</svg>`,
    );
    if (inspect) {
      inspections.set(image, inspect);
      if (inspections.size > INSPECT_KEEP) inspections.delete(inspections.keys().next().value);
    }
    return image;
  }
  // vx, vy — точка у viewBox діаграми (320 × 250); порожній рядок — значення немає.
  window.seaChartValue = (image, vx, vy) => inspections.get(image)?.(vx, vy) ?? '';
  window.seaChartInspectable = (image) => inspections.has(image);
  const emptyChart = () => wrap(`<rect x="14" y="14" width="292" height="222" rx="10" fill="${theme.plot}" stroke="${theme.grid}" stroke-dasharray="4 4"/>`
    + label(160, 127, 'Для цієї діаграми ще немає даних', 'middle', true));
  let empty = emptyChart();

  const ramp = (value) => {
    const stops = [[10, 23, 44], [24, 94, 142], [40, 167, 158], [250, 219, 113]];
    const t = Math.max(0, Math.min(1, value)) * (stops.length - 1);
    const low = Math.min(stops.length - 2, Math.floor(t));
    const mix = t - low;
    const rgb = stops[low].map((v, index) => Math.round(v + (stops[low + 1][index] - v) * mix));
    return `rgb(${rgb.join(',')})`;
  };

  function heatmap(rows, columns, xLabel, yLabel, xTicks = [], yTicks = [], describe) {
    if (!rows.length || !columns) return empty;
    const cellWidth = 262 / columns;
    const cellHeight = 148 / rows.length;
    const cells = rows.map((row, y) => row.slice(0, columns).map((value, x) =>
      rect(43 + x * cellWidth, 20 + y * cellHeight, cellWidth + 0.1, cellHeight + 0.1,
        ramp(value))).join('')).join('');
    const xScale = xTicks.map((value, index) => {
      const x = 43 + 262 * index / Math.max(1, xTicks.length - 1);
      return line(x, 168, x, 172) + label(x, 184, value, 'middle');
    }).join('');
    const yScale = yTicks.map((value, index) =>
      label(39, 24 + 144 * index / Math.max(1, yTicks.length - 1), value, 'end')).join('');
    const key = label(43, 233, 'Інтенсивність', 'start', true)
        + Array.from({ length: 36 }, (_, i) => rect(124 + i * 3, 224, 3.2, 9, ramp(i / 35))).join('')
        + label(240, 232, '0 → 1');
    return wrap(cells + xScale + yScale + label(174, 202, xLabel, 'middle', true)
      + label(4, 13, yLabel, 'start', true) + key, (vx, vy) => {
      const col = Math.floor((vx - 43) / cellWidth);
      const row = Math.floor((vy - 20) / cellHeight);
      if (col < 0 || col >= columns || row < 0 || row >= rows.length) return;
      const value = rows[row][col];
      if (!Number.isFinite(value)) return;
      return `${describe?.(row, col) ?? ''}Інтенсивність: ${value.toFixed(2).replace('.', ',')}`;
    });
  }

  function polar(tracks, angleKey, plotRange, activeSector) {
    if (!tracks.length) return empty;
    const circle = (r) => `<circle cx="160" cy="108" r="${r}" fill="none" stroke="${theme.ring}" stroke-dasharray="2 2"/>`;
    const polarPoint = (r, angle) => [160 + r * Math.sin(angle), 108 - r * Math.cos(angle)].join(' ');
    let content = `<circle cx="160" cy="108" r="76" fill="${theme.plot}"/>`
      + [25, 50, 75].map(circle).join('')
      + Array.from({ length: 8 }, (_, i) => {
        const angle = i * Math.PI / 4;
        return line(160, 108, 160 + 75 * Math.sin(angle), 108 - 75 * Math.cos(angle));
      }).join('')
      + label(160, 24, 'Пн', 'middle', true) + label(245, 112, 'Сх', 'middle', true)
      + label(160, 199, 'Пд', 'middle', true) + label(75, 112, 'Зх', 'middle', true);
    if (plotRange) {
      const max = Math.max(1, ...tracks.map((track) => track.range_km));
      content += tracks.map((track) => {
        const angle = track[angleKey] * Math.PI / 180;
        const radius = 75 * track.range_km / max;
        return point(160 + radius * Math.sin(angle), 108 - radius * Math.cos(angle), colors[track.aff]);
      }).join('') + `<path d="M160 103l5 9h-10z" fill="${theme.strong}"/>`
        + [25, 50, 75].map((r) => label(165 + r * 0.62, 111 + r * 0.68, `${tick(max * r / 75)} км`)).join('')
        + label(160, 216, `Об’єкти · ${tracks.length}`, 'middle');
    } else {
      const bins = Array.from({ length: 16 }, () => ({}));
      for (const track of tracks) {
        const bin = bins[sectorOf(track[angleKey])];
        bin[track.aff] = (bin[track.aff] ?? 0) + 1;
      }
      const max = Math.max(1, ...bins.map((bin) => Object.values(bin).reduce((sum, count) => sum + count, 0)));
      content += bins.map((bin, index) => {
        let radius = 0;
        return groups.filter(([aff]) => bin[aff]).map(([aff]) => {
          const count = bin[aff];
          const length = 75 * count / max;
          const start = index * Math.PI / 8 - Math.PI / 16;
          const end = start + Math.PI / 8;
          const outer = radius + length;
          const inner = radius ? ` L${polarPoint(radius, end)} A${radius} ${radius} 0 0 0 ${polarPoint(radius, start)}` : ' L160 108';
          const bar = `<path d="M${polarPoint(outer, start)} A${outer} ${outer} 0 0 1 ${polarPoint(outer, end)}${inner} Z" fill="${colors[aff]}" stroke="${theme.bg}" stroke-width=".65"/>`;
          radius += length;
          return bar;
        }).join('');
      }).join('') + label(160, 216, `Максимум у секторі · ${max}`, 'middle');
    }
    // Сектор, підсвічений і на карті
    if (Number.isInteger(activeSector)) {
      const start = activeSector * Math.PI / 8 - Math.PI / 16;
      const end = start + Math.PI / 8;
      content += `<path d="M160 108 L${polarPoint(75, start)} A75 75 0 0 1 ${polarPoint(75, end)} Z" fill="${theme.line}" fill-opacity=".12" stroke="${theme.line}" stroke-width="2"/>`;
    }
    return wrap(content + legend());
  }

  function surfaceWaterfall(history) {
    if (!history.length) return empty;
    const rows = history.slice(-32).reverse();
    const cell = 264 / 72;
    const rowHeight = 145 / 32;
    const cells = rows.map((objects, row) => {
      const bins = Array.from({ length: 72 }, () => []);
      for (const { bearing_deg, aff } of objects) bins[Math.floor((bearing_deg % 360) / 5)].push(aff);
      return bins.map((affiliations, index) => {
        const dominant = ['hostile', 'unknown', 'friend', 'neutral'].find((aff) => affiliations.includes(aff));
        return dominant ? rect(44 + index * cell, 20 + row * rowHeight, cell - 0.35, rowHeight - 0.5, colors[dominant]) : '';
      }).join('');
    }).join('');
    return wrap(rect(44, 20, 264, 145, theme.plot) + cells
      + label(39, 25, 'зараз', 'end') + label(39, 165, 'раніше', 'end')
      + ['0°', '90°', '180°', '270°', '360°'].map((value, index) =>
        label(44 + 264 * index / 4, 181, value, 'middle')).join('')
      + label(176, 204, 'Азимут · найновіший кадр угорі', 'middle', true) + legend());
  }

  // Масштаби діаграми розсіювання: спільні для малювання й для пошуку точки під курсором.
  function scatterScale(values, ranges = [], depth = false) {
    const xMax = Math.max(1, ...values.map(([x]) => x), ...ranges.map(([x, , w]) => x + w));
    const yMax = Math.max(1, ...values.map(([, y]) => y), ...ranges.map(([, y, , h]) => y + h));
    const xAt = (x) => 43 + x / xMax * 254;
    const yAt = (y) => depth ? 26 + y / yMax * 152 : 178 - y / yMax * 152;
    return { xMax, yMax, xAt, yAt };
  }

  function scatter(values, xLabel, yLabel, ranges = [], depth = false) {
    if (!values.length) return empty;
    const { xMax, yMax, xAt, yAt } = scatterScale(values, ranges, depth);
    const grid = Array.from({ length: 5 }, (_, i) => {
      const x = xAt(xMax * i / 4);
      const y = yAt(yMax * i / 4);
      return line(x, 26, x, 178) + line(43, y, 297, y)
        + label(x, 193, tick(xMax * i / 4), 'middle')
        + label(38, y + 3, tick(yMax * i / 4), 'end');
    }).join('');
    return wrap(rect(43, 26, 254, 152, theme.plot) + grid
      + ranges.map(([x, y, w, h, color]) => `<rect x="${xAt(x)}" y="${Math.min(yAt(y), yAt(y + h))}" width="${Math.max(2, xAt(x + w) - xAt(x))}" height="${Math.max(2, Math.abs(yAt(y + h) - yAt(y)))}" fill="${color}" fill-opacity="0.12" stroke="${color}" stroke-dasharray="4 2"/>`).join('')
      + values.map(([x, y, color]) => point(xAt(x), yAt(y), color)).join('')
      + label(170, 211, xLabel, 'middle', true) + label(10, 15, yLabel, 'start', true) + legend(), (vx, vy) => {
      let closest;
      let distance = 11;
      for (const [px, py, , id] of values) {
        const d = Math.hypot(vx - xAt(px), vy - yAt(py));
        if (d < distance) {
          distance = d;
          closest = (id ? `${id} · ` : '') + pair(xLabel, px, yLabel, py);
        }
      }
      if (closest) return closest;
      for (const [rx, ry, w, h] of ranges) {
        if (vx >= xAt(rx) && vx <= xAt(rx + w)
          && vy >= Math.min(yAt(ry), yAt(ry + h)) && vy <= Math.max(yAt(ry), yAt(ry + h))) {
          return `${xLabel}: ${tick(rx)}–${tick(rx + w)} · ${yLabel}: ${tick(ry)}–${tick(ry + h)}`;
        }
      }
    });
  }

  window.seaEmptyChart = empty;
  window.seaChartTheme = 'dark';
  // Перемикає палітру; повертає true, якщо тема змінилась і готові діаграми треба перемалювати.
  window.setSeaChartTheme = (name) => {
    if (!THEMES[name] || name === window.seaChartTheme) return false;
    Object.assign(colors, THEMES[name].colors);
    Object.assign(theme, THEMES[name].theme);
    window.seaChartTheme = name;
    empty = emptyChart();
    window.seaEmptyChart = empty;
    return true;
  };

  function series(points, xTitle, yTitle, { depth = false, color = theme.line } = {}) {
    if (!points.length) return empty;
    const [xMin, xMax] = [points[0][0], Math.max(points[0][0] + 1, points.at(-1)[0])];
    const yMin = Math.min(0, ...points.map(([, value]) => value));
    const yMax = Math.max(yMin + 0.1, ...points.map(([, value]) => value));
    const xAt = (x) => 45 + (x - xMin) / (xMax - xMin) * 252;
    const yAt = (y) => depth ? 28 + (y - yMin) / (yMax - yMin) * 158 : 186 - (y - yMin) / (yMax - yMin) * 158;
    const grid = Array.from({ length: 5 }, (_, index) => {
      const x = xMin + (xMax - xMin) * index / 4;
      const y = yMin + (yMax - yMin) * index / 4;
      return line(xAt(x), 28, xAt(x), 186) + line(45, yAt(y), 297, yAt(y))
        + label(xAt(x), 201, tick(x), 'middle') + label(41, yAt(y) + 3, tick(y), 'end');
    }).join('');
    const dots = points.map(([x, y]) => `${xAt(x)},${yAt(y)}`);
    const area = depth
      ? `<polygon points="${dots.join(' ')} ${xAt(points.at(-1)[0])},186 ${xAt(points[0][0])},186" fill="${theme.depth}" fill-opacity=".8"/>`
      : '';
    const trace = dots.length === 1
      ? point(xAt(points[0][0]), yAt(points[0][1]), color)
      : `<polyline points="${dots.join(' ')}" fill="none" stroke="${color}" stroke-width="2.5" stroke-linejoin="round"/>`;
    return wrap(rect(45, 28, 252, 158, theme.plot) + grid + area + trace
      + label(45, 16, yTitle, 'start', true) + label(171, 226, xTitle, 'middle', true), (vx, vy) => {
      if (vx < 45 || vx > 297 || vy < 28 || vy > 186) return;
      const nearest = points.reduce((best, p) => Math.abs(xAt(p[0]) - vx) < Math.abs(xAt(best[0]) - vx) ? p : best);
      return pair(xTitle, nearest[0], yTitle, nearest[1]);
    });
  }

  function bars(entries) {
    if (!entries.length) return empty;
    const top = entries.slice(0, 8);
    const max = Math.max(1, ...top.map(([, count]) => count));
    return wrap(top.map(([name, count], index) => {
      const y = 17 + index * 27;
      const width = 126 * count / max;
      const shortName = name.length > 24 ? name.slice(0, 23) + '…' : name;
      return label(8, y + 10, shortName)
        + rect(151, y, 126, 12, theme.barBg)
        + rect(151, y, width, 12, theme.bar)
        + label(298, y + 10, count, 'end', true);
    }).join(''), (vx, vy) => {
      if (vx < 8 || vx > 300 || vy < 17) return;
      const item = top[Math.floor((vy - 17) / 27)];
      if (item && (vy - 17) % 27 <= 14) return `${item[0]}: ${item[1]}`;
    });
  }

  const typeCounts = (tracks) => {
    const counts = new Map();
    for (const { kind_label } of tracks) counts.set(kind_label, (counts.get(kind_label) ?? 0) + 1);
    return [...counts].sort(([a, n], [b, m]) => m - n || a.localeCompare(b, 'uk'));
  };
  const sectorOf = (deg) => Math.floor((((deg % 360) + 360 + 11.25) % 360) / 22.5);
  // Сектор пеленгів (16 по 22,5°): для підсвітки цілей сектора на карті.
  window.seaSector = {
    index: sectorOf,
    // сектор під точкою viewBox кругової діаграми або null поза колом
    atPoint(vx, vy) {
      const dx = vx - 160;
      const dy = vy - 108;
      return Math.hypot(dx, dy) > 80 ? null : sectorOf(Math.atan2(dx, -dy) * 180 / Math.PI);
    },
  };
  const cpaTracks = (tracks) => tracks.filter(({ analysis }) => analysis?.tcpa_min > 0);
  const splitLayers = (feed) => {
    const tracks = [...feed.tracks.values()].map(({ track }) => track);
    // Діаграми РЛС: надводні, повітряні й наземні цілі (усе, крім підводних контактів ГАС).
    return {
      tracks,
      surface: tracks.filter((track) => track.layer !== 'subsurface'),
      sub: tracks.filter((track) => track.layer === 'subsurface'),
    };
  };

  function dashboardChart(feed, tab, tracks) {
    const frames = feed.frameHistory ?? [];
    const environment = feed.settings?.environment;
    const rows = environment?.conditions ?? [];
    switch (tab) {
      case 'types':
        return bars(typeCounts(tracks));
      case 'activity':
        return series(frames.map(({ time, count }) => [(time - frames[0].time) / 60000, count]),
          'Час від початку вікна, хв', 'Об’єкти');
      case 'coastalProfile':
        return series(environment?.coastal_profile ?? [], 'Відстань від берега, км', 'Глибина, м', { depth: true });
      case 'channelProfile':
        return series(environment?.channel_section ?? [], 'Відстань поперек каналу, м', 'Глибина, м', { depth: true });
      case 'waterLevel':
        return series(rows.map(([hour, level]) => [hour, level]), 'Година сценарію', 'Рівень води, м');
      case 'wind':
        return series(rows.map(([hour, , wind]) => [hour, wind]), 'Година сценарію', 'Швидкість вітру, м/с');
      case 'waves':
        return series(rows.map(([hour, , , waves]) => [hour, waves]), 'Година сценарію', 'Висота хвиль, м');
      default:
        return undefined;
    }
  }

  window.renderSeaChart = (feed, tab, { activeSector, showNeutral = true } = {}) => {
    const { tracks, surface, sub } = splitLayers(feed);
    const dashboard = dashboardChart(feed, tab, tracks);
    if (dashboard) return dashboard;
    if (tab === 'seaThreat') return polar(surface.filter((track) => showNeutral || track.aff !== 'neutral'), 'bearing_deg', false, activeSector);
    if (tab === 'seaCourse') return polar(surface, 'hdg_deg', false);
    if (tab === 'seaPpi') return polar(surface, 'bearing_deg', true);
    if (tab === 'seaWaterfall') return surfaceWaterfall(feed.surfaceHistory);
    if (tab === 'subBtr') {
      const config = feed.settings?.btr;
      const ticks = config ? [0, 0.25, 0.5, 0.75, 1].map((fraction) =>
        `${tick(config.az0_deg + fraction * config.bins * config.step_deg)}°`) : [];
      return heatmap(feed.btr, config?.bins, 'Пеленг', 'Час ↓', ticks, [], (row, col) =>
        `Пеленг: ${tick(config.az0_deg + (col + 0.5) * config.step_deg)}° · ${tick((feed.btr.length - row - 1) * config.row_s)} с тому · `);
    }
    if (tab === 'signal') {
      if (feed.signalType !== 'doppler') {
        const config = feed.settings?.lofar;
        const ticks = config ? [0, 0.25, 0.5, 0.75, 1].map((fraction) => tick(fraction * config.fmax_hz)) : [];
        return heatmap(feed.signal, config?.bins, 'Частота, Гц', 'Час ↓', ticks, [], (row, col) =>
          `${tick((col + 0.5) * config.fmax_hz / config.bins)} Гц · ${tick((feed.signal.length - row - 1) * config.row_s)} с тому · `);
      }
      // Як LOFAR: по горизонталі частота — доплерівський зсув f = 2·v/λ від −vmax (ліворуч,
      // ціль віддаляється) до +vmax (праворуч, наближається), по вертикалі час, найновіший рядок унизу.
      // Сервер шле стовпчики від +vmax до −vmax, тож кожен перевертаємо в рядок.
      const rows = feed.signal.map((column) => [...column].reverse());
      const bins = rows[0]?.length ?? 0;
      const doppler = feed.settings?.doppler;
      const vmax = feed.signalVmax ?? doppler?.vmax_ms;
      const khzPerMs = 2 * (doppler?.radar_ghz ?? 9.4) * 1e9 / 299792458 / 1000;
      const signed = (value, digits) => (value ? (value > 0 ? '+' : '') + value.toFixed(digits).replace('.', ',') : '0');
      const ticks = vmax ? [-1, -0.5, 0, 0.5, 1].map((fraction) => signed(fraction * vmax * khzPerMs, 1)) : [];
      return heatmap(rows, bins, 'Доплерівський зсув, кГц', 'Час ↓', ticks, [], (row, col) => {
        const speed = (vmax ?? 0) * (2 * (col + 0.5) / bins - 1);
        return `${signed(speed * khzPerMs, 2)} кГц (${signed(speed, 1)} м/с) · ${tick((rows.length - row - 1) * (doppler?.col_s ?? 0))} с тому · `;
      });
    }
    if (tab === 'subDepth') {
      const selected = sub.find(({ id }) => id === feed.selectedId);
      if (!selected?.depth_m) return empty;
      const [low, high] = selected.depth_m;
      const [near, far] = selected.range_span_km ?? [selected.range_km, selected.range_km];
      return scatter([[selected.range_km, (low + high) / 2, colors[selected.aff], selected.id]],
        'Дальність, км', 'Глибина, м', [[near, low, far - near, high - low, colors[selected.aff]]], true);
    }
    const values = cpaTracks(tab === 'subCpa' ? sub : surface);
    return scatter(values.map(({ analysis, aff, id }) => [analysis.tcpa_min, analysis.cpa_km, colors[aff], id]),
      'Час до зближення, хв', 'Дальність, км');
  };

  // --- Клік по діаграмі ----------------------------------------------------------------------
  // Координати vx, vy — у системі viewBox діаграми (320 × 250). Повертає ділянку під курсором:
  // d — контур підсвітки, items — обʼєкти ділянки, title — заголовок списку
  // (null, якщо це одна точка-обʼєкт і клік одразу показує її на карті).
  const HIT_RADIUS = 10;
  const AFF_ORDER = { hostile: 0, unknown: 1, friend: 2, neutral: 3 };
  const ring = (x, y, r) => `M${x - r} ${y}a${r} ${r} 0 1 0 ${2 * r} 0a${r} ${r} 0 1 0 ${-2 * r} 0Z`;
  const box = (x, y, w, h) => `M${x} ${y}h${w}v${h}h${-w}Z`;
  const itemOf = (track) => ({ id: track.id, label: `${track.id} · ${track.kind_label}`, color: colors[track.aff] });
  const listOf = (tracks) => [...tracks]
    .sort((a, b) => (AFF_ORDER[a.aff] ?? 9) - (AFF_ORDER[b.aff] ?? 9) || a.range_km - b.range_km)
    .map(itemOf);

  function nearestPoint(points, vx, vy) {
    let best = null;
    for (const point of points) {
      const dist = Math.hypot(point.x - vx, point.y - vy);
      if (dist <= HIT_RADIUS && (!best || dist < best.dist)) best = { ...point, dist };
    }
    return best && { d: ring(best.x, best.y, 7), title: null, items: [itemOf(best.track)] };
  }

  function sectorHit(tracks, angleKey, vx, vy, what) {
    const dx = vx - 160;
    const dy = vy - 108;
    if (Math.hypot(dx, dy) > 80) return null;
    const index = sectorOf(Math.atan2(dx, -dy) * 180 / Math.PI);
    const inside = tracks.filter((track) => sectorOf(track[angleKey]) === index);
    if (!inside.length) return null;
    const at = (r, angle) => `${160 + r * Math.sin(angle)} ${108 - r * Math.cos(angle)}`;
    const start = index * Math.PI / 8 - Math.PI / 16;
    return {
      d: `M160 108L${at(78, start)}A78 78 0 0 1 ${at(78, start + Math.PI / 8)}Z`,
      title: `${what} ${tick(index * 22.5)}° ±11°`,
      items: listOf(inside),
    };
  }

  function waterfallHit(feed, vx, vy) {
    const rows = (feed.surfaceHistory ?? []).slice(-32).reverse();
    const cell = 264 / 72;
    const rowHeight = 145 / 32;
    const col = Math.floor((vx - 44) / cell);
    const row = Math.floor((vy - 20) / rowHeight);
    if (col < 0 || col >= 72 || row < 0 || row >= rows.length) return null;
    // Клітинки дрібні, тож беремо найближчу непорожню з сусідніх.
    for (const [dc, dr] of [[0, 0], [-1, 0], [1, 0], [0, -1], [0, 1], [-1, -1], [1, -1], [-1, 1], [1, 1]]) {
      const c = col + dc;
      const r = row + dr;
      const objects = (rows[r] ?? []).filter(({ bearing_deg }) => Math.floor((bearing_deg % 360) / 5) === c);
      const alive = objects.map(({ id }) => feed.tracks.get(id)?.track).filter(Boolean);
      if (!alive.length) continue;
      return {
        d: box(44 + c * cell - 1, 20 + r * rowHeight - 1, cell + 2, rowHeight + 2),
        title: `Азимут ${c * 5}–${c * 5 + 5}°, ${r ? `${r} кадр. тому` : 'зараз'}`,
        items: listOf(alive),
      };
    }
    return null;
  }

  function barsHit(tracks, vx, vy) {
    const top = typeCounts(tracks).slice(0, 8);
    const index = Math.floor((vy - 17 + 7.5) / 27);
    if (index < 0 || index >= top.length || vx < 4 || vx > 304) return null;
    const [name] = top[index];
    return {
      d: box(4, 17 + index * 27 - 5, 300, 22),
      title: name,
      items: listOf(tracks.filter(({ kind_label }) => kind_label === name)),
    };
  }

  window.seaChartHit = (feed, tab, vx, vy) => {
    if (!feed?.tracks) return null;
    const { tracks, surface, sub } = splitLayers(feed);
    switch (tab) {
      case 'seaPpi': {
        const max = Math.max(1, ...surface.map((track) => track.range_km));
        return nearestPoint(surface.map((track) => {
          const angle = track.bearing_deg * Math.PI / 180;
          const radius = 75 * track.range_km / max;
          return { x: 160 + radius * Math.sin(angle), y: 108 - radius * Math.cos(angle), track };
        }), vx, vy);
      }
      case 'seaCpa':
      case 'subCpa': {
        const candidates = cpaTracks(tab === 'subCpa' ? sub : surface);
        const { xAt, yAt } = scatterScale(candidates.map(({ analysis }) => [analysis.tcpa_min, analysis.cpa_km]));
        return nearestPoint(candidates.map((track) =>
          ({ x: xAt(track.analysis.tcpa_min), y: yAt(track.analysis.cpa_km), track })), vx, vy);
      }
      case 'seaThreat':
        return sectorHit(surface, 'bearing_deg', vx, vy, 'Пеленг');
      case 'seaCourse':
        return sectorHit(surface, 'hdg_deg', vx, vy, 'Курс');
      case 'seaWaterfall':
        return waterfallHit(feed, vx, vy);
      case 'types':
        return barsHit(tracks, vx, vy);
      default:
        return null;
    }
  };

  // Вкладки, де діаграма реагує на клік (для підказки під нею).
  window.seaChartClickable = {
    seaPpi: 'Клік по точці — показати ціль на карті',
    seaCpa: 'Клік по точці — показати ціль на карті',
    subCpa: 'Клік по точці — показати ціль на карті',
    seaThreat: 'Клік по сектору — список цілей у ньому',
    seaCourse: 'Клік по сектору — цілі з таким курсом',
    seaWaterfall: 'Клік по клітинці — цілі на цьому азимуті',
    types: 'Клік по рядку — список цілей цього типу',
  };
})();
