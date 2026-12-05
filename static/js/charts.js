/**
 * TradingView Lightweight Charts 封装：价格面积图 / 基准线 / 阈值线 / 分位带 / 自绘图例与 tooltip。
 *
 * 对外契约（与旧 Chart.js 版本保持一致，app.js 依赖）：
 *   - renderSeries(host, series, opts)        指标详情图（单线 + 阈值 priceLine + 分位带）
 *   - renderOverviewChart(host, payload, opts) 总览价格图（面积主图 + 4 条成本基准线）
 *   - destroyChart(host)                      主动销毁（range 切换 / 重绘前调用）
 *
 * 设计约束（见 docs/superpowers/specs/2026-12-04-btc-radar-redesign-design.md §7）：
 *   - 容器是 div（原 canvas 位置），LWC 自己往里塞 canvas；
 *   - 库缺失或数据为空时返回 null，不抛错，由调用方显示 .chart-empty 空态；
 *   - 重绘前必须 chart.remove()，句柄挂在 host._chart 上；
 *   - 尺寸由 ResizeObserver 驱动。
 */

/** 与 CSS token 对齐的序列色（图表库不认识 CSS 变量）。 */
const COLORS = {
  price: '#f2f2f2',
  sth_rp: '#c98a5f',
  lth_rp: '#6fae8f',
  realized_price: '#c9a961',
  ma200w: '#6b6b6b',
  live: '#c25b52',
  band: 'rgba(160,160,160,.35)',
  threshold: ['#c25b52', '#c9a961', '#8a8a8a', '#9ec4a8', '#6fae8f'],
};

const FONT =
  '-apple-system, BlinkMacSystemFont, "SF Pro Display", "SF Pro Text", ' +
  '"Helvetica Neue", "PingFang SC", "Hiragino Sans GB", "Noto Sans SC", ' +
  '"Segoe UI", Roboto, Arial, sans-serif';

const GRID_COLOR = '#1a1a1a';
const LINE_COLOR = '#232323';
const TEXT_DIM = '#a0a0a0';

/** 库是否可用（defer 脚本可能尚未执行完，缺库时静默降级）。 */
function lib() {
  return typeof window !== 'undefined' ? window.LightweightCharts : undefined;
}

/** 兼容传入 canvas 或 div：图表就画在这个元素内部。 */
function resolveHost(target) {
  if (!target) return null;
  if (typeof target === 'object' && typeof target.appendChild === 'function') return target;
  return null;
}

/**
 * 后端点位 → LWC 数据：`{d,v}` → `{time,value}`，升序、去重、过滤非有限值。
 *
 * 纯函数，无 DOM / 无库依赖（`tests/integration/test_chart_data_contract.py` 用 node 直测）。
 *
 * @param {Array<{d: string, v: number|string|null}>|undefined} points 后端点位。
 * @returns {Array<{time: string, value: number}>} 可直接喂给 series.setData 的数组。
 */
export function toChartData(points) {
  if (!Array.isArray(points) || points.length === 0) return [];
  const seen = new Set();
  const rows = [];
  points.forEach((point) => {
    if (!point) return;
    const raw = point.v;
    if (raw === null || raw === undefined || raw === '') return;
    const time = String(point.d || '').slice(0, 10);
    const value = Number(raw);
    if (time.length !== 10 || !Number.isFinite(value) || seen.has(time)) return;
    seen.add(time);
    rows.push({ time, value });
  });
  rows.sort((a, b) => (a.time < b.time ? -1 : a.time > b.time ? 1 : 0));
  return rows;
}

/** 数值格式化：usd 取整并加千分位，其余按 precision。 */
function formatValue(value, { unit = 'ratio', precision = 2 } = {}, lang = 'zh') {
  const number = Number(value);
  if (!Number.isFinite(number)) return '—';
  const digits = unit === 'usd' ? 0 : Number.isInteger(precision) ? precision : 2;
  try {
    return new Intl.NumberFormat(lang === 'zh' ? 'zh-CN' : 'en-US', {
      minimumFractionDigits: digits,
      maximumFractionDigits: digits,
    }).format(number);
  } catch (error) {
    return number.toFixed(digits);
  }
}

/** 图表基础配置（§7 已实测字段）。 */
function chartOptions(width, height, lang) {
  const L = lib();
  return {
    width,
    height,
    layout: {
      background: { type: 'solid', color: 'transparent' },
      textColor: TEXT_DIM,
      fontFamily: FONT,
      fontSize: 11,
      attributionLogo: false,
    },
    grid: {
      vertLines: { color: GRID_COLOR },
      horzLines: { color: GRID_COLOR },
    },
    rightPriceScale: {
      borderColor: LINE_COLOR,
      scaleMargins: { top: 0.12, bottom: 0.08 },
    },
    timeScale: {
      borderColor: LINE_COLOR,
      fixLeftEdge: true,
      rightOffset: 2,
    },
    crosshair: { mode: L.CrosshairMode.Magnet },
    handleScroll: true,
    handleScale: true,
    localization: { locale: lang === 'zh' ? 'zh-CN' : 'en-US' },
  };
}

/** 容器尺寸（div 尚未布局时给保守默认值，避免 LWC 拿到 0）。 */
function hostSize(el) {
  const width = el.clientWidth || 320;
  const height = el.clientHeight || 240;
  return { width, height };
}

/** 销毁图表并解绑观察者；可重复调用。 */
export function destroyChart(target) {
  const el = resolveHost(target);
  if (!el) return;
  if (el._chartObserver) {
    el._chartObserver.disconnect();
    el._chartObserver = null;
  }
  if (el._chart) {
    try {
      el._chart.remove();
    } catch (error) {
      /* 图表已处于不可用状态：忽略 */
    }
    el._chart = null;
  }
  el._chartEntries = null;
  const wrap = el.parentElement;
  if (wrap) {
    const tooltip = wrap.querySelector(':scope > .chart-tooltip');
    if (tooltip) tooltip.remove();
  }
  // 图例由本模块维护：销毁时一并清空，避免残留指向已销毁序列的按钮。
  if (el.id && typeof document !== 'undefined') {
    const legend = document.getElementById(`${el.id}-legend`);
    if (legend) {
      legend.replaceChildren();
      legend.hidden = true;
    }
  }
}

/** 空态节点开关：库缺失或数据为空时由本模块兜底显示，避免图表区一片空白。 */
function setEmptyState(node, empty) {
  if (node && typeof node === 'object' && 'hidden' in node) node.hidden = !empty;
}

/** 图例容器：优先 opts.legendEl，否则按 `<hostId>-legend` 约定查找。 */
function resolveLegend(el, opts) {
  if (opts.legendEl && typeof opts.legendEl.replaceChildren === 'function') return opts.legendEl;
  if (!el.id || typeof document === 'undefined') return null;
  return document.getElementById(`${el.id}-legend`);
}

/**
 * 自绘 HTML 图例：色块 + 名称，点击切换 series 可见性。
 *
 * @param {HTMLElement|null} container 图例容器。
 * @param {Array<object>} entries 序列描述（api / label / color / dashed）。
 * @returns {void}
 */
function renderLegend(container, entries) {
  if (!container) return;
  if (entries.length === 0) {
    container.replaceChildren();
    container.hidden = true;
    return;
  }
  const buttons = entries.map((entry) => {
    const button = document.createElement('button');
    button.type = 'button';
    button.className = 'chart-legend__item';
    button.setAttribute('aria-pressed', String(entry.visible));
    const swatch = document.createElement('span');
    swatch.className = `chart-legend__swatch${entry.dashed ? ' chart-legend__swatch--dashed' : ''}`;
    swatch.style.color = entry.color;
    const label = document.createElement('span');
    label.textContent = entry.label;
    button.append(swatch, label);
    button.addEventListener('click', () => {
      entry.visible = !entry.visible;
      button.setAttribute('aria-pressed', String(entry.visible));
      try {
        entry.api.applyOptions({ visible: entry.visible });
      } catch (error) {
        /* 序列已销毁（重绘竞态）：忽略 */
      }
    });
    return button;
  });
  container.replaceChildren(...buttons);
  container.hidden = false;
}

/** 十字光标 tooltip 容器（挂在 .chart-wrap 上，position:relative 由 CSS 提供）。 */
function ensureTooltip(wrap) {
  if (!wrap) return null;
  let tooltip = wrap.querySelector(':scope > .chart-tooltip');
  if (!tooltip) {
    tooltip = document.createElement('div');
    tooltip.className = 'chart-tooltip';
    tooltip.hidden = true;
    wrap.append(tooltip);
  }
  return tooltip;
}

/** tooltip 定位：默认在光标右侧，越界翻转到左侧，纵向夹在容器内。 */
function placeTooltip(tooltip, point, wrap) {
  if (!tooltip || !wrap) return;
  const pad = 12;
  const width = tooltip.offsetWidth || 160;
  const height = tooltip.offsetHeight || 72;
  let left = point.x + pad;
  if (left + width > wrap.clientWidth - pad) left = Math.max(pad, point.x - width - pad);
  let top = point.y + pad;
  if (top + height > wrap.clientHeight - pad) top = Math.max(pad, wrap.clientHeight - height - pad);
  tooltip.style.transform = `translate(${Math.round(left)}px, ${Math.round(top)}px)`;
}

/** 绑定十字光标 → 自绘 tooltip（日期一行 + 各可见序列值逐行）。 */
function bindCrosshair(chart, el, entries, options) {
  const wrap = el.parentElement;
  const tooltip = ensureTooltip(wrap);
  if (!tooltip) return;

  chart.subscribeCrosshairMove((param) => {
    if (!param || !param.time || !param.point || !wrap) {
      tooltip.hidden = true;
      return;
    }
    if (param.point.x < 0 || param.point.y < 0) {
      tooltip.hidden = true;
      return;
    }
    const rows = [];
    entries.forEach((entry) => {
      if (!entry.visible) return;
      const point = param.seriesData ? param.seriesData.get(entry.api) : null;
      const value = point && point.value !== undefined ? point.value : point && point.close;
      if (!Number.isFinite(Number(value))) return;
      rows.push({
        name: entry.label,
        value: formatValue(value, entry.format, options.lang),
      });
    });
    if (rows.length === 0) {
      tooltip.hidden = true;
      return;
    }
    const date = document.createElement('div');
    date.className = 'chart-tooltip__date';
    date.textContent = String(param.time);
    const body = rows.map((row) => {
      const line = document.createElement('div');
      line.className = 'chart-tooltip__row';
      const name = document.createElement('span');
      name.className = 'chart-tooltip__name';
      name.textContent = row.name;
      const value = document.createElement('span');
      value.className = 'chart-tooltip__value';
      value.textContent = row.value;
      line.append(name, value);
      return line;
    });
    tooltip.replaceChildren(date, ...body);
    tooltip.hidden = false;
    placeTooltip(tooltip, param.point, wrap);
  });
}

/** ResizeObserver → chart.applyOptions({width, height})。 */
function observeSize(chart, el) {
  if (typeof ResizeObserver === 'undefined') return null;
  const observer = new ResizeObserver(() => {
    const { width, height } = hostSize(el);
    try {
      chart.applyOptions({ width, height });
    } catch (error) {
      /* 图表已销毁：忽略 */
    }
  });
  observer.observe(el);
  return observer;
}

/**
 * 指标详情图：单条 LineSeries + 阈值 priceLine + 分位带 priceLine。
 *
 * @param {HTMLElement} host 图表容器（div）。
 * @param {object} series `/api/v1/indicators/{id}/series` 的 data 载荷。
 * @param {{lang?: string, actualLabel?: string, legendEl?: HTMLElement}} opts 选项。
 * @returns {object|null} LWC chart 实例；库缺失或数据为空时返回 null。
 */
export function renderSeries(host, series, opts = {}) {
  const L = lib();
  const el = resolveHost(host);
  if (!el) return null;
  destroyChart(el);

  const options = {
    lang: opts.lang === 'en' ? 'en' : 'zh',
    actualLabel: opts.actualLabel || 'Actual',
    legendEl: opts.legendEl || null,
    emptyEl: opts.emptyEl || null,
  };
  const points = toChartData(series && series.points);
  if (!L || points.length === 0) {
    setEmptyState(options.emptyEl, true);
    return null;
  }
  setEmptyState(options.emptyEl, false);

  const unit = (series && series.unit) || 'ratio';
  const precision = Number.isInteger(series && series.precision) ? series.precision : 2;
  const { width, height } = hostSize(el);

  const chart = L.createChart(el, chartOptions(width, height, options.lang));
  const lineSeries = chart.addSeries(L.LineSeries, {
    color: COLORS.price,
    lineWidth: 2,
    priceLineVisible: false,
    lastValueVisible: true,
    crosshairMarkerVisible: true,
    priceFormat: { type: 'price', precision, minMove: 10 ** -precision },
  });
  lineSeries.setData(points);

  // 阈值线：来自 series.thresholds.bands[].gte（仅绝对阈值型指标有）。
  const bands = series && series.thresholds && Array.isArray(series.thresholds.bands)
    ? series.thresholds.bands
    : [];
  bands.forEach((band) => {
    const price = Number(band && band.gte);
    const vote = Number(band && band.vote);
    if (!Number.isFinite(price) || !Number.isFinite(vote)) return;
    // 颜色按票值映射：负票（便宜）→ 绿，正票（贵）→ 红。
    // 不能按数组下标取色：gte 为 null 的首档会被跳过，下标会整体错位，
    // 导致 -1 档被涂成金色、+1 档被涂成浅绿。
    const colorIndex = Math.min(Math.max(2 - vote, 0), COLORS.threshold.length - 1);
    try {
      lineSeries.createPriceLine({
        price,
        color: COLORS.threshold[colorIndex],
        lineWidth: 1,
        lineStyle: L.LineStyle.Dashed,
        axisLabelVisible: true,
        title: vote > 0 ? `+${vote}` : String(vote),
      });
    } catch (error) {
      /* 阈值线绘制失败不影响主图 */
    }
  });

  // 分位带：p10 / p90 各一条 dotted priceLine。
  const bandData = (series && series.percentile_band) || null;
  ['p10', 'p90'].forEach((key) => {
    const price = bandData ? Number(bandData[key]) : NaN;
    if (!Number.isFinite(price)) return;
    try {
      lineSeries.createPriceLine({
        price,
        color: COLORS.band,
        lineWidth: 1,
        lineStyle: L.LineStyle.Dotted,
        axisLabelVisible: true,
        title: key.toUpperCase(),
      });
    } catch (error) {
      /* 分位带绘制失败不影响主图 */
    }
  });

  const entries = [
    {
      api: lineSeries,
      label: options.actualLabel,
      color: COLORS.price,
      visible: true,
      dashed: false,
      format: { unit, precision },
    },
  ];
  renderLegend(resolveLegend(el, options), entries);
  bindCrosshair(chart, el, entries, options);
  chart.timeScale().fitContent();

  el._chart = chart;
  el._chartEntries = entries;
  el._chartObserver = observeSize(chart, el);
  return chart;
}

/**
 * 总览价格图：AreaSeries 主图 + 4 条成本基准线（STH / LTH / 实现价 / 200W MA）+ 实时价 priceLine。
 *
 * @param {HTMLElement} host 图表容器（div）。
 * @param {{series: Array<object>}} payload `/api/v1/overview/chart` 的 data 载荷。
 * @param {{lang?: string, labelMap?: Record<string,string>, live?: object|null, legendEl?: HTMLElement}} opts 选项。
 * @returns {object|null} LWC chart 实例；库缺失或价格序列为空时返回 null。
 */
export function renderOverviewChart(host, payload, opts = {}) {
  const L = lib();
  const el = resolveHost(host);
  if (!el) return null;
  destroyChart(el);

  const options = {
    lang: opts.lang === 'en' ? 'en' : 'zh',
    labelMap: opts.labelMap || {},
    live: opts.live || null,
    legendEl: opts.legendEl || null,
    emptyEl: opts.emptyEl || null,
  };
  const seriesList = Array.isArray(payload && payload.series) ? payload.series : [];
  const priceSeries = seriesList.find((item) => item && item.id === 'price') || seriesList[0];
  const pricePoints = toChartData(priceSeries && priceSeries.points);
  if (!L || seriesList.length === 0 || pricePoints.length === 0) {
    setEmptyState(options.emptyEl, true);
    return null;
  }
  setEmptyState(options.emptyEl, false);

  const { width, height } = hostSize(el);
  const chart = L.createChart(el, chartOptions(width, height, options.lang));

  const priceApi = chart.addSeries(L.AreaSeries, {
    lineColor: COLORS.price,
    topColor: 'rgba(242,242,242,.18)',
    bottomColor: 'rgba(242,242,242,0)',
    lineWidth: 2,
    priceLineVisible: false,
    lastValueVisible: true,
    crosshairMarkerVisible: true,
    priceFormat: { type: 'price', precision: 0, minMove: 1 },
  });
  priceApi.setData(pricePoints);

  const entries = [
    {
      api: priceApi,
      label: options.labelMap[priceSeries.id] || priceSeries.id,
      color: COLORS.price,
      visible: true,
      dashed: false,
      format: { unit: 'usd', precision: 0 },
    },
  ];

  // 成本基准线：1px LineSeries，无面积，颜色来自 token。
  seriesList
    .filter((item) => item && item !== priceSeries && item.id !== 'live')
    .forEach((item) => {
      const points = toChartData(item.points);
      if (points.length === 0) return;
      const color = COLORS[item.id] || COLORS.ma200w;
      const api = chart.addSeries(L.LineSeries, {
        color,
        lineWidth: 1,
        priceLineVisible: false,
        lastValueVisible: false,
        crosshairMarkerVisible: false,
        priceFormat: { type: 'price', precision: 0, minMove: 1 },
      });
      api.setData(points);
      entries.push({
        api,
        label: options.labelMap[item.id] || item.id,
        color,
        visible: true,
        dashed: true,
        format: { unit: 'usd', precision: 0 },
      });
    });

  // 实时价：仅动态模式（静态导出时 live 为 null）画一条贯穿的虚线 priceLine。
  const livePrice = Number(options.live && options.live.price);
  if (Number.isFinite(livePrice) && livePrice > 0) {
    try {
      priceApi.createPriceLine({
        price: livePrice,
        color: COLORS.live,
        lineWidth: 1,
        lineStyle: L.LineStyle.Dashed,
        axisLabelVisible: true,
        title: options.labelMap.live || 'Live',
      });
    } catch (error) {
      /* 实时价线绘制失败不影响主图 */
    }
  }

  renderLegend(resolveLegend(el, options), entries);
  bindCrosshair(chart, el, entries, options);
  chart.timeScale().fitContent();

  el._chart = chart;
  el._chartEntries = entries;
  el._chartObserver = observeSize(chart, el);
  return chart;
}
