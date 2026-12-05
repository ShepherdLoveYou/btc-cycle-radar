/** 前端入口：i18n 加载/切换、页面渲染、持久化。 */

import { ApiError, STATIC, detailHref, getJson, postJson, showToast } from './api.js';
import { destroyChart, renderOverviewChart, renderSeries } from './charts.js';
import {
  formatDate,
  formatDateTime,
  formatNumber,
  formatPercentile,
  formatSigned,
  formatVote,
  formatWindow,
} from './format.js';

const LANGS = ['zh', 'en'];
const SIGNAL_ORDER = { undervalued: 0, neutral: 1, overvalued: 2, unknown: 3 };

const state = {
  lang: 'zh',
  dicts: { zh: {}, en: {} },
  snapshot: null,
  indicators: [],
  sort: 'category',
  range: 'all',
  spec: window.__SPEC__ || null,
  series: null,
  detail: null,
  overview: null,
  overviewRange: 'all',
  livePrice: null,
  liveTimer: null,
};

const LIVE_POLL_MS = 60000;

/* ------------------------------------------------------------------ i18n */

async function loadDict(lang) {
  if (!LANGS.includes(lang)) return;
  if (Object.keys(state.dicts[lang] || {}).length > 0) return;
  try {
    const payload = await getJson(`/api/v1/i18n/${lang}`);
    state.dicts[lang] = payload.data || {};
  } catch (error) {
    state.dicts[lang] = {};
  }
}

async function loadDicts(lang) {
  await loadDict('zh');
  if (lang !== 'zh') await loadDict(lang);
}

function t(key, params) {
  if (!key) return '';
  const primary = state.dicts[state.lang] && state.dicts[state.lang][key];
  const fallback = state.dicts.zh && state.dicts.zh[key];
  let text = primary !== undefined ? primary : fallback;
  if (text === undefined) return '';
  if (params) {
    Object.entries(params).forEach(([name, value]) => {
      text = text.split(`{${name}}`).join(String(value));
    });
  }
  return text;
}

function applyStaticTranslations() {
  document.querySelectorAll('[data-i18n]').forEach((node) => {
    const text = t(node.dataset.i18n);
    if (text) node.textContent = text;
  });
  document.querySelectorAll('[data-i18n-title]').forEach((node) => {
    const text = t(node.dataset.i18nTitle);
    if (text) node.title = text;
  });
  document.documentElement.lang = state.lang;
}

function setLanguage(lang) {
  if (!LANGS.includes(lang) || lang === state.lang) return;
  state.lang = lang;
  document.cookie = `lang=${lang};path=/;max-age=31536000;samesite=lax`;
  try {
    window.localStorage.setItem('btc-radar-lang', lang);
  } catch (error) {
    /* localStorage 不可用时仅本页生效 */
  }
  document.body.dataset.lang = lang;
  document.querySelectorAll('[data-lang-btn]').forEach((button) => {
    button.classList.toggle('is-active', button.dataset.langBtn === lang);
  });
  loadDicts(lang).then(() => {
    applyStaticTranslations();
    rerender();
  });
}

function bindLanguageButtons() {
  document.querySelectorAll('[data-lang-btn]').forEach((button) => {
    button.classList.toggle('is-active', button.dataset.langBtn === state.lang);
    button.addEventListener('click', () => setLanguage(button.dataset.langBtn));
  });
}

function rerender() {
  const page = document.body.dataset.page;
  if (page === 'index') {
    if (state.snapshot) {
      renderStage();
      renderCards();
      renderVotes();
    }
    renderOverview();
  } else if (page === 'indicator' && state.detail) {
    renderDetail(state.detail);
    if (state.series) renderChart(state.series);
  } else if (page === 'settings') {
    renderSettings();
  }
}

function setDataTime(value) {
  const node = document.getElementById('data-time');
  if (!node) return;
  node.textContent = value ? formatDate(value) : '—';
}

/** 取节点并写文本；节点缺失时静默跳过（各页面共用一个脚本）。 */
function setText(id, text) {
  const node = document.getElementById(id);
  if (node) node.textContent = text;
}

/* ------------------------------------------------------------------ 总览 */

function stageConfidenceText(stage) {
  const label = t(`confidence.${stage.confidence}`);
  const reasons = (stage.confidence_reasons || [])
    .map((reason) => t(`reason.${reason}`))
    .filter(Boolean);
  return reasons.length ? `${label} · ${reasons.join(' / ')}` : label;
}

/** hero 无数据态：h1 与标签常驻，只把数字/阶段/置信度置 "—"（设计 §12-4）。 */
function renderHeroNoData() {
  const panel = document.getElementById('stage-panel');
  if (panel) {
    panel.hidden = false;
    panel.dataset.stage = '';
  }
  setText('stage-score', '—');
  setText('stage-name', '—');
  setText('stage-coverage', '—');
  setText('stage-window', '—');
  const confidenceNode = document.getElementById('stage-confidence');
  if (confidenceNode) {
    confidenceNode.textContent = '';
    delete confidenceNode.dataset.confidence;
  }
  setText('stage-hint', '');
  const noDataNode = document.getElementById('hero-no-data');
  if (noDataNode) noDataNode.hidden = false;
  const lowNode = document.getElementById('low-confidence');
  if (lowNode) lowNode.hidden = true;
}

function renderStage() {
  const stage = state.snapshot && state.snapshot.data ? state.snapshot.data.stage : null;
  const empty = document.getElementById('empty-state');
  const cards = document.getElementById('cards');
  if (!stage) {
    renderHeroNoData();
    if (cards) cards.hidden = true;
    if (empty) empty.hidden = false;
    return;
  }
  const noDataNode = document.getElementById('hero-no-data');
  if (noDataNode) noDataNode.hidden = true;
  if (empty) empty.hidden = true;
  if (cards) cards.hidden = false;
  const panel = document.getElementById('stage-panel');
  if (panel) {
    panel.hidden = false;
    panel.dataset.stage = stage.id;
  }
  const nameNode = document.getElementById('stage-name');
  if (nameNode) nameNode.textContent = t(`stage.${stage.id}.name`);
  const hintNode = document.getElementById('stage-hint');
  if (hintNode) hintNode.textContent = t(`stage.${stage.id}.hint`);
  const confidenceNode = document.getElementById('stage-confidence');
  if (confidenceNode) {
    confidenceNode.textContent = stageConfidenceText(stage);
    confidenceNode.dataset.confidence = stage.confidence;
  }
  const scoreNode = document.getElementById('stage-score');
  if (scoreNode) scoreNode.textContent = formatSigned(stage.score, 2);
  const coverageNode = document.getElementById('stage-coverage');
  if (coverageNode) coverageNode.textContent = formatPercentile(stage.coverage);
  const windowNode = document.getElementById('stage-window');
  if (windowNode) windowNode.textContent = formatWindow(stage.window, t('common.days'));
  const lowNode = document.getElementById('low-confidence');
  if (lowNode) lowNode.hidden = stage.confidence !== 'low';
}

function cardElement(card) {
  const link = document.createElement('a');
  link.className = `card card--${card.signal}`;
  link.href = detailHref(card.id);
  link.setAttribute('aria-label', t(`indicator.${card.id}.name`));

  const head = document.createElement('div');
  head.className = 'card__head';
  const name = document.createElement('span');
  name.className = 'card__name';
  name.textContent = t(`indicator.${card.id}.name`) || card.id;
  const short = document.createElement('span');
  short.className = 'card__short';
  short.textContent = t(`indicator.${card.id}.short`);
  head.append(name, short);

  const value = document.createElement('div');
  value.className = `card__value${card.stale ? ' card__value--stale' : ''}`;
  value.textContent = formatNumber(card.value, card, state.lang, t('common.na'));

  // 分位细条：轨道固定，填充宽度由 inline style 指定（语义色由 CSS 按 card--{signal} 决定）。
  const bar = document.createElement('span');
  bar.className = 'card__bar';
  const barFill = document.createElement('i');
  barFill.className = 'card__bar-fill';
  const percentileValue = Number(card.percentile);
  const ratio = Number.isFinite(percentileValue)
    ? Math.min(Math.max(percentileValue, 0), 1)
    : 0;
  barFill.style.width = `${(ratio * 100).toFixed(1)}%`;
  bar.append(barFill);

  const meta = document.createElement('div');
  meta.className = 'card__meta';
  const percentile = document.createElement('span');
  percentile.textContent = `${t('common.percentile')} ${formatPercentile(card.percentile, t('common.na'))}`;
  const signal = document.createElement('span');
  signal.className = `card__signal card__signal--${card.signal}`;
  signal.textContent = t(`signal.${card.signal}`);
  meta.append(percentile, signal);

  const foot = document.createElement('div');
  foot.className = 'card__foot';
  const date = document.createElement('span');
  date.textContent = card.as_of ? formatDate(card.as_of) : '';
  foot.append(date);
  if (card.missing_reason) {
    const missing = document.createElement('span');
    missing.className = 'card__missing';
    missing.textContent = t(`reason.${card.missing_reason}`);
    foot.append(missing);
  } else {
    const vote = document.createElement('span');
    vote.textContent = `${t('common.vote')} ${formatVote(card.vote, '—')}`;
    foot.append(vote);
  }

  link.append(head, value, bar, meta, foot);
  return link;
}

function renderCards() {
  const container = document.getElementById('cards');
  if (!container) return;
  const cards = [...(state.snapshot.data.cards || [])];
  if (state.sort === 'signal') {
    cards.sort((a, b) => (SIGNAL_ORDER[a.signal] ?? 9) - (SIGNAL_ORDER[b.signal] ?? 9));
  }
  container.replaceChildren(...cards.map(cardElement));
}

function renderVotes() {
  const body = document.getElementById('votes-body');
  if (!body) return;
  const stage = state.snapshot.data.stage;
  const votes = stage ? stage.votes || [] : [];
  const rows = votes.map((vote) => {
    const row = document.createElement('tr');
    const cells = [
      t(`indicator.${vote.indicator_id}.name`) || vote.indicator_id,
      formatNumber(vote.value, { unit: vote.unit, precision: 2 }, state.lang, t('common.na')),
      formatPercentile(vote.percentile, t('common.na')),
      formatVote(vote.vote, t('common.na')),
      formatNumber(vote.weight, { unit: 'ratio', precision: 2 }, state.lang, t('common.na')),
      formatSigned(vote.contribution, 2, t('common.na')),
    ];
    cells.forEach((text, index) => {
      const cell = document.createElement('td');
      cell.textContent = text;
      if (index > 0) cell.className = 'num';
      row.append(cell);
    });
    return row;
  });
  body.replaceChildren(...rows);
}

function bindSortButtons() {
  document.querySelectorAll('[data-sort]').forEach((button) => {
    button.addEventListener('click', () => {
      state.sort = button.dataset.sort;
      document.querySelectorAll('[data-sort]').forEach((node) => {
        node.classList.toggle('is-active', node.dataset.sort === state.sort);
      });
      renderCards();
    });
  });
}

/* ------------------------------------------------------------------ 总览价格周期图 */

function overviewPosition(data) {
  const node = document.getElementById('overview-chart-price');
  if (!node) return;
  const series = Array.isArray(data && data.series) ? data.series : [];
  const priceSeries = series.find((item) => item.id === 'price');
  const points = priceSeries && Array.isArray(priceSeries.points) ? priceSeries.points : [];
  const live = state.livePrice;
  const liveValue = Number(live && live.price);
  const hasLive = live && Number.isFinite(liveValue) && liveValue > 0;
  if (points.length === 0 && !hasLive) {
    node.hidden = true;
    node.textContent = '';
    return;
  }
  const parts = [];
  let liveText = '';
  if (hasLive) {
    const priceText = formatNumber(liveValue, { unit: 'usd', precision: 0 }, state.lang, t('common.na'));
    const change =
      live.change_p !== null && Number.isFinite(Number(live.change_p))
        ? ` ${formatSigned(Number(live.change_p), 2, t('common.na'))}%`
        : '';
    const asOf = live.as_of ? ` · ${formatDateTime(live.as_of, state.lang)} UTC` : '';
    const stale = live.stale ? ` · ${t('index.chart.live_stale')}` : '';
    liveText = t('index.chart.live', { price: `${priceText}${change}${asOf}${stale}` });
  }
  const dailyPrice = points.length > 0 ? Number(points[points.length - 1].v) : NaN;
  if (Number.isFinite(dailyPrice)) {
    const priceText = formatNumber(dailyPrice, { unit: 'usd', precision: 0 }, state.lang, t('common.na'));
    parts.push(t('index.chart.price', { price: priceText }));
  }
  // 与基准线的偏离：优先用实时价，无实时价时退回日线收盘价。
  const refPrice = hasLive ? liveValue : dailyPrice;
  [
    { id: 'realized_price', key: 'index.chart.series.realized_price' },
    { id: 'ma200w', key: 'index.chart.series.ma200w' },
  ].forEach(({ id, key }) => {
    const item = series.find((entry) => entry.id === id);
    const values = item && Array.isArray(item.points) ? item.points : [];
    if (values.length === 0) return;
    const base = Number(values[values.length - 1].v);
    if (!Number.isFinite(refPrice) || !Number.isFinite(base) || base <= 0) return;
    const pct = `${formatSigned((refPrice / base - 1) * 100, 1, t('common.na'))}%`;
    parts.push(t('index.chart.vs', { name: t(key), pct }));
  });
  node.replaceChildren();
  if (liveText) {
    const liveNode = document.createElement('span');
    liveNode.className = 'chart-price__live';
    liveNode.textContent = liveText;
    node.append(liveNode);
  }
  const rest = parts.filter(Boolean).join(' · ');
  if (rest) {
    if (liveText) node.append(document.createTextNode(' · '));
    node.append(document.createTextNode(rest));
  }
  node.hidden = false;
}

function updateOverviewRangeButtons() {
  document.querySelectorAll('[data-overview-range]').forEach((button) => {
    button.classList.toggle('is-active', button.dataset.overviewRange === state.overviewRange);
  });
}

function renderOverview() {
  const host = document.getElementById('overview-chart');
  if (!host) return;
  const empty = document.getElementById('overview-chart-empty');
  const data = state.overview;
  const series = data && Array.isArray(data.series) ? data.series : [];
  const priceSeries = series.find((item) => item.id === 'price');
  const hasData = Boolean(
    priceSeries && Array.isArray(priceSeries.points) && priceSeries.points.length > 0
  );
  if (empty) empty.hidden = hasData;
  updateOverviewRangeButtons();
  overviewPosition(data);
  destroyChart(host);
  if (!hasData) return;
  const labelMap = {
    price: t('index.chart.series.price'),
    sth_rp: t('index.chart.series.sth_rp'),
    lth_rp: t('index.chart.series.lth_rp'),
    realized_price: t('index.chart.series.realized_price'),
    ma200w: t('index.chart.series.ma200w'),
    live: t('index.chart.series.live'),
  };
  renderOverviewChart(host, data, {
    lang: state.lang,
    labelMap,
    live: state.livePrice,
    legendEl: document.getElementById('overview-chart-legend'),
    emptyEl: empty,
  });
}

async function loadLivePrice() {
  try {
    const payload = await getJson('/api/v1/live-price');
    state.livePrice = payload.data || null;
  } catch (error) {
    state.livePrice = null;
  }
  renderOverview();
}

async function loadOverview(range) {
  try {
    const payload = await getJson(`/api/v1/overview/chart?range=${range}`);
    state.overview = payload.data;
  } catch (error) {
    state.overview = null;
  }
  state.overviewRange = range;
  renderOverview();
}

function bindOverviewRangeButtons() {
  document.querySelectorAll('[data-overview-range]').forEach((button) => {
    button.addEventListener('click', () => loadOverview(button.dataset.overviewRange));
  });
}

async function initIndex() {
  bindSortButtons();
  bindOverviewRangeButtons();
  loadOverview(state.overviewRange);
  loadLivePrice();
  if (state.liveTimer) window.clearInterval(state.liveTimer);
  state.liveTimer = window.setInterval(loadLivePrice, LIVE_POLL_MS);
  try {
    const [indicators, snapshot] = await Promise.all([
      getJson('/api/v1/indicators'),
      getJson('/api/v1/snapshot'),
    ]);
    state.indicators = indicators.data || [];
    state.snapshot = snapshot;
    setDataTime(snapshot.meta.as_of);
    renderStage();
    renderCards();
    renderVotes();
  } catch (error) {
    // 无数据态：hero 常驻（数字置 "—" + no_data 提示），卡片区显示空态。
    state.snapshot = null;
    renderStage();
    if (!(error instanceof ApiError && error.status === 503)) {
      showToast(t('app.error'), true);
    }
  }
}

/* ------------------------------------------------------------------ 详情页 */

function renderDetail(detail) {
  const card = detail.card || {};
  const spec = detail.indicator || state.spec || {};
  const valueNode = document.getElementById('detail-value');
  if (valueNode) valueNode.textContent = formatNumber(card.value, spec, state.lang, t('common.na'));
  const percentileNode = document.getElementById('detail-percentile');
  if (percentileNode) percentileNode.textContent = formatPercentile(card.percentile, t('common.na'));
  const voteNode = document.getElementById('detail-vote');
  if (voteNode) {
    const label = card.signal ? t(`signal.${card.signal}`) : '';
    voteNode.textContent = `${formatVote(card.vote, t('common.na'))}${label ? ` (${label})` : ''}`;
  }
  const weightNode = document.getElementById('detail-weight');
  if (weightNode) weightNode.textContent = formatNumber(card.weight, { unit: 'ratio', precision: 2 }, state.lang, '—');
  const sourceNode = document.getElementById('detail-source');
  if (sourceNode) sourceNode.textContent = spec.primary_source || '—';
  const windowNode = document.getElementById('detail-window');
  if (windowNode && state.series) {
    windowNode.textContent = formatWindow(state.series.window, t('common.days'));
  }
  const updatedNode = document.getElementById('detail-updated');
  if (updatedNode) updatedNode.textContent = formatDate(card.as_of);
  const statusNode = document.getElementById('detail-status');
  if (statusNode) statusNode.textContent = card.stale ? t('settings.status.stale') : t('settings.status.ok');
}

function updateRangeButtons(series) {
  const days = series && series.window ? Number(series.window.days) || 0 : 0;
  document.querySelectorAll('[data-range]').forEach((button) => {
    const range = button.dataset.range;
    const required = range === '1y' ? 365 : range === '3y' ? 1095 : 0;
    button.disabled = days < required;
    button.classList.toggle('is-active', range === state.range);
  });
}

function renderChart(series) {
  const host = document.getElementById('series-chart');
  const empty = document.getElementById('chart-empty');
  if (!host) return;
  const hasData = series && Array.isArray(series.points) && series.points.length > 0;
  if (empty) empty.hidden = hasData;
  if (!hasData) {
    destroyChart(host);
    return;
  }
  renderSeries(host, series, {
    lang: state.lang,
    actualLabel: t('chart.actual'),
    legendEl: document.getElementById('series-chart-legend'),
    emptyEl: empty,
  });

  const shortWindow = document.getElementById('short-window');
  if (shortWindow) {
    const days = Number(series.window && series.window.days) || 0;
    if (days > 0 && days < 730) {
      shortWindow.textContent = t('detail.short_window', { days });
      shortWindow.hidden = false;
    } else {
      shortWindow.hidden = true;
    }
  }
}

async function loadSeries(range) {
  const spec = state.spec;
  if (!spec) return;
  try {
    const payload = await getJson(`/api/v1/indicators/${encodeURIComponent(spec.id)}/series?range=${range}`);
    state.series = payload.data;
    state.range = range;
    renderChart(state.series);
    updateRangeButtons(state.series);
    const windowNode = document.getElementById('detail-window');
    if (windowNode) windowNode.textContent = formatWindow(state.series.window, t('common.days'));
  } catch (error) {
    showToast(t('app.error'), true);
  }
}

async function initIndicator() {
  const spec = state.spec;
  if (!spec) return;
  document.querySelectorAll('[data-range]').forEach((button) => {
    button.addEventListener('click', () => loadSeries(button.dataset.range));
  });
  try {
    const [detail, series] = await Promise.all([
      getJson(`/api/v1/indicators/${encodeURIComponent(spec.id)}`),
      getJson(`/api/v1/indicators/${encodeURIComponent(spec.id)}/series?range=all`),
    ]);
    state.detail = detail.data;
    state.series = series.data;
    state.range = 'all';
    setDataTime(detail.meta.as_of);
    renderDetail(state.detail);
    renderChart(state.series);
    updateRangeButtons(state.series);
  } catch (error) {
    showToast(t('app.error'), true);
  }
}

/* ------------------------------------------------------------------ 设置页 */

function renderSettings() {
  const data = state.settings;
  if (!data) return;
  const body = document.getElementById('sources-body');
  if (body) {
    const rows = (data.sources || []).map((source) => {
      const row = document.createElement('tr');
      const name = document.createElement('td');
      name.textContent = source.name;
      const capabilities = document.createElement('td');
      capabilities.textContent = (source.capabilities || []).map((cap) => t(`settings.capability.${cap}`)).join(' / ');
      const requiresKey = document.createElement('td');
      requiresKey.textContent = source.requires_key ? t('settings.requires_key.yes') : t('settings.requires_key.no');
      const status = document.createElement('td');
      status.textContent = t(`settings.status.${source.health}`);
      const lastSuccess = document.createElement('td');
      lastSuccess.textContent = source.last_success_at ? formatDateTime(source.last_success_at, state.lang) : '—';
      const note = document.createElement('td');
      note.textContent = source.note || '';
      row.append(name, capabilities, requiresKey, status, lastSuccess, note);
      return row;
    });
    body.replaceChildren(...rows);
  }
  const config = data.config || {};
  const weights = document.getElementById('config-weights');
  if (weights) weights.textContent = config.weights_path || '—';
  const count = document.getElementById('config-count');
  if (count) count.textContent = config.indicator_count ?? '—';
  const schema = document.getElementById('config-schema');
  if (schema) schema.textContent = config.schema_version ?? '—';
  const demoNotice = document.getElementById('demo-readonly');
  const reload = document.getElementById('reload-config');
  const demo = document.body.dataset.demo === '1';
  if (demoNotice) demoNotice.hidden = !demo;
  if (reload) reload.hidden = demo;
  // 静态快照只读：隐藏配置重载按钮（demo.yml 的只读契约断言依赖上一行）。
  if (reload && STATIC) reload.hidden = true;
}

async function reloadConfig() {
  const button = document.getElementById('reload-config');
  if (button) button.disabled = true;
  try {
    await postJson('/api/v1/config/reload');
    showToast(t('settings.config.reload_ok'));
    await initSettings();
  } catch (error) {
    showToast(t('settings.config.reload_failed'), true);
  } finally {
    if (button) button.disabled = false;
  }
}

async function initSettings() {
  const reload = document.getElementById('reload-config');
  if (reload) reload.addEventListener('click', reloadConfig);
  try {
    const [sources, config] = await Promise.all([getJson('/api/v1/sources'), getJson('/api/v1/config')]);
    state.settings = { sources: sources.data || [], config: config.data || {} };
    renderSettings();
  } catch (error) {
    showToast(t('app.error'), true);
  }
}

/* ------------------------------------------------------------------ 启动 */

async function boot() {
  state.lang = LANGS.includes(document.body.dataset.lang) ? document.body.dataset.lang : 'zh';
  await loadDicts(state.lang);
  let stored = null;
  try {
    stored = window.localStorage.getItem('btc-radar-lang');
  } catch (error) {
    stored = null;
  }
  if (stored && LANGS.includes(stored) && stored !== state.lang) {
    state.lang = stored;
    document.body.dataset.lang = stored;
    await loadDicts(stored);
  }
  applyStaticTranslations();
  bindLanguageButtons();

  const page = document.body.dataset.page;
  if (page === 'index') await initIndex();
  else if (page === 'indicator') await initIndicator();
  else if (page === 'settings') await initSettings();
}

boot();
