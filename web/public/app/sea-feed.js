(() => {
  const formatTime = (value) => new Date(value).toISOString().slice(11, 19);
  const clamp = (value) => Math.max(0, Math.min(1, value));
  // Застарілий трек: без оновлень щонайменше STALE_AFTER_S секунд. Далі знак тьмяніє
  // впродовж FADE_S секунд до непрозорості FADE_MIN.
  const STALE_AFTER_S = 3;
  const FADE_S = 12;
  const FADE_MIN = 0.35;
  // Скільки висить сповіщення «ЗАГРОЗА», мс
  const THREAT_TOAST_MS = 8000;

  class SeaDemoFeed {
    constructor(onChange) {
      this.onChange = onChange;
      this.tracks = new Map();
      this.events = [];
      this.btr = [];
      this.surfaceHistory = [];
      this.frameHistory = [];
      this.signal = [];
      this.charts = new Map();
      this.status = 'Підключення…';
      this.paused = false;
      this.ready = false;
      // Плавний рух знаків між кадрами даних. Інтерфейс вимикає його, коли знаків на екрані багато:
      // тоді знак одразу стає на нову позицію, і карту не треба перемальовувати 25 разів на секунду.
      this.smooth = true;
      const url = new URL('/ws/sea?speed=10', location.href);
      // Параметри сторінки для сервера: ?seed=7 — той самий сценарій, ?load=1000 — навантаження.
      const page = new URLSearchParams(location.search);
      for (const key of ['seed', 'load']) {
        if (page.has(key)) url.searchParams.set(key, page.get(key));
      }
      url.protocol = url.protocol === 'https:' ? 'wss:' : 'ws:';
      this.socket = new WebSocket(url);
      this.socket.addEventListener('message', ({ data }) => {
        let message;
        try {
          message = JSON.parse(data);
        } catch {
          return;
        }
        if (message && typeof message === 'object') this.receive(message);
      });
      this.socket.addEventListener('close', () => {
        this.status = 'Симулятор від’єднано';
        this.onChange();
      });
    }

    receive(message) {
      const now = performance.now();
      switch (message.type) {
        case 'hello':
          this.settings = message;
          break;
        case 'snapshot':
        case 'delta': {
          const snapshot = message.type === 'snapshot';
          if (snapshot) this.frameHistory = [];
          if (snapshot) {
            this.tracks.clear();
            this.events = [];
            this.threat = undefined;
          }
          const tracks = snapshot ? message.tracks : message.upsert;
          for (const track of tracks) {
            const previous = this.tracks.get(track.id);
            this.tracks.set(track.id, {
              track,
              from: previous ? this.position(previous, now) : track,
              started: now,
              received: now,
              dataTime: message.t,
              history: previous ? [previous.track, ...previous.history].slice(0, 10) : [],
            });
          }
          for (const id of message.remove ?? []) this.tracks.delete(id);
          this.time = message.t;
          this.lastDataAt = now;
          this.frameHistory = [...this.frameHistory, {
            time: Date.parse(message.t),
            count: this.tracks.size,
          }].slice(-120);
          this.surfaceHistory = [...(snapshot ? [] : this.surfaceHistory), [...this.tracks.values()]
            .map(({ track }) => track)
            .filter((track) => track.layer !== 'subsurface')  // усе, що бачить РЛС
            .map(({ id, bearing_deg, aff }) => ({ id, bearing_deg, aff }))].slice(-120);  // id — для кліку по «Водоспаду»
          this.ready = true;
          this.status = '';  // на звʼязку: кнопка показує лише час
          break;
        }
        case 'event': {
          const event = {
            t: formatTime(message.t), kind: message.kind, obj: message.obj,
            sub: message.layer === 'subsurface', text: message.text,
          };
          this.events = [event, ...this.events].slice(0, 300);
          if (event.kind === 'threat') this.threat = { ...event, shownAt: now, expires: now + THREAT_TOAST_MS };
          break;
        }
        case 'status':
          if (message.paused && !this.paused) this.pausedAt = now;
          if (!message.paused && this.paused && this.pausedAt !== undefined) {
            for (const sample of this.tracks.values()) {
              sample.started += now - this.pausedAt;
              sample.received += now - this.pausedAt;
            }
            if (this.lastDataAt !== undefined) this.lastDataAt += now - this.pausedAt;
            this.pausedAt = undefined;
          }
          this.paused = message.paused;
          break;
        case 'btr':
          this.btr = [...this.btr, ...message.rows].slice(-120);
          break;
        case 'doppler':
        case 'lofar':
          if (message.id !== this.selectedId) return;
          this.signalType = message.type;
          this.signalVmax = message.vmax_ms;  // шкала доплерівської спектрограми цієї цілі, м/с
          this.signal = [...(message.history ? [] : this.signal), ...(message.cols ?? message.rows)].slice(-120);
          break;
        default:
          return;
      }
      this.charts.clear();
      this.onChange();
    }

    position({ track, from, started }, now) {
      const progress = this.smooth ? clamp((now - started) / 900) : 1;
      const arc = ((track.bearing_deg - from.bearing_deg + 540) % 360) - 180;
      return {
        bearing_deg: (from.bearing_deg + arc * progress + 360) % 360,
        range_km: from.range_km + (track.range_km - from.range_km) * progress,
      };
    }

    // Поточна позиція й вік цілі на момент now — для малювання на canvas щокадру, без перебудови списку.
    live(id, now = this.pausedAt ?? performance.now()) {
      const sample = this.tracks.get(id);
      if (!sample) return null;
      const position = this.position(sample, now);
      const updateAge = Math.max(0, (now - sample.received) / 1000);
      return {
        az: position.bearing_deg,
        km: position.range_km,
        updateAge,
        stale: updateAge >= STALE_AFTER_S,
        fading: updateAge >= STALE_AFTER_S && updateAge < STALE_AFTER_S + FADE_S,
        opacity: 1 - (1 - FADE_MIN) * clamp((updateAge - STALE_AFTER_S) / FADE_S),
      };
    }

    // Чи рухаються зараз знаки (плавний перехід між кадрами даних триває 900 мс).
    moving(now = performance.now()) {
      return this.smooth && !this.paused && this.lastDataAt !== undefined && now - this.lastDataAt < 900;
    }

    objects() {
      const now = this.pausedAt ?? performance.now();
      return [...this.tracks.values()].map((sample) => {
        const { track } = sample;
        const position = this.position(sample, now);
        const age = (Date.parse(this.time) - Date.parse(track.first_seen)) / 1000;
        const updateAge = Math.max(0, (now - sample.received) / 1000);
        return {
          id: track.id,
          aff: track.aff,
          type: track.kind_label,
          kind: track.kind,
          fr: { subsurface: 'sub', air: 'air', ground: 'ground' }[track.layer] ?? 'surface',
          alt: track.alt_m,
          az: position.bearing_deg,
          bearing: track.bearing_deg,
          updateAge,
          lastUpdate: formatTime(sample.dataTime),
          stale: updateAge >= STALE_AFTER_S,
          freshnessOpacity: 1 - (1 - FADE_MIN) * clamp((updateAge - STALE_AFTER_S) / FADE_S),
          km: position.range_km,
          hdg: track.hdg_deg,
          kn: track.spd_kn,
          ais: track.ais,
          depth: track.depth_m ? `${track.depth_m.join('–')} м` : undefined,
          label: `${track.id} · ${track.kind_label}`,
          mark: age >= 0 && age < 60 ? 'new' : undefined,
          history: sample.history,
          span: track.range_span_km,
          depthRange: track.depth_m,
          analysis: track.analysis,
        };
      });
    }

    togglePause() {
      if (this.socket.readyState === WebSocket.OPEN) {
        this.socket.send(JSON.stringify({ type: this.paused ? 'resume' : 'pause' }));
      }
    }

    select(id) {
      if (id === this.selectedId) return;
      this.selectedId = id;
      this.signal = [];
      this.signalType = undefined;
      this.signalVmax = undefined;
      this.charts.clear();
      if (this.socket.readyState === WebSocket.OPEN) {
        this.socket.send(JSON.stringify({ type: 'select', id }));
      }
    }

    close() {
      this.socket.close();
    }

    chart(tab, options) {
      const key = options ? `${tab}:${options.activeSector}:${options.showNeutral}` : tab;
      if (!this.charts.has(key)) this.charts.set(key, window.renderSeaChart(this, tab, options));
      return this.charts.get(key);
    }
  }

  window.SeaDemoFeed = SeaDemoFeed;
})();
