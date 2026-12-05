/** Chart.js 封装：折线 + 阈值线 + 分位带（无日期适配器，使用 category 轴）。 */

const THRESHOLD_COLORS = ['#e5534b', '#f08a3c', '#8a97b5', '#3fae7a', '#1f8a5b'];
const BAND_COLOR = 'rgba(76, 141, 255, 0.35)';
const OVERVIEW_COLORS = {
  price: '#4c8dff',
  sth_rp: '#f08a3c',
  lth_rp: '#2fbf71',
  realized_price: '#e8b23a',
  ma200w: '#8a97b5',
  live: '#e5534b',
};

function labelForPoint(day, total) {
  const text = String(day);
  if (total > 900) return text.slice(0, 7);
  if (total > 180) return text.slice(5);
  return text;
}

function thresholdDatasets(labels, thresholds) {
  if (!thresholds || !Array.isArray(thresholds.bands)) return [];
  const boundaries = [];
  thresholds.bands.forEach((band, index) => {
    if (band.gte === null || band.gte === undefined) return;
    boundaries.push({ value: Number(band.gte), label: `+${band.vote}`, color: THRESHOLD_COLORS[index % THRESHOLD_COLORS.length] });
  });
  return boundaries.map((boundary) => ({
    label: boundary.label,
    data: labels.map(() => boundary.value),
    borderColor: boundary.color,
    borderDash: [6, 4],
    borderWidth: 1,
    pointRadius: 0,
    tension: 0,
  }));
}

function percentileDatasets(labels, percentileBand) {
  if (!percentileBand) return [];
  return Object.entries(percentileBand)
    .filter(([, value]) => Number.isFinite(Number(value)))
    .map(([key, value]) => ({
      label: key.toUpperCase(),
      data: labels.map(() => Number(value)),
      borderColor: BAND_COLOR,
      borderDash: [2, 4],
      borderWidth: 1,
      pointRadius: 0,
      tension: 0,
    }));
}

export function renderSeries(canvas, series, { lang = 'zh', actualLabel = 'Actual' } = {}) {
  if (!canvas || typeof window.Chart === 'undefined') return null;
  const points = Array.isArray(series.points) ? series.points : [];
  const labels = points.map((point) => labelForPoint(point.d, points.length));
  const values = points.map((point) => Number(point.v));

  if (canvas._chart) {
    canvas._chart.destroy();
    canvas._chart = null;
  }
  if (points.length === 0) return null;

  const context = canvas.getContext('2d');
  const gradient = context.createLinearGradient(0, 0, 0, canvas.clientHeight || 360);
  gradient.addColorStop(0, 'rgba(76, 141, 255, 0.35)');
  gradient.addColorStop(1, 'rgba(76, 141, 255, 0.02)');

  const datasets = [
    {
      label: actualLabel,
      data: values,
      borderColor: '#4c8dff',
      backgroundColor: gradient,
      fill: true,
      borderWidth: 2,
      pointRadius: 0,
      tension: 0.25,
    },
    ...thresholdDatasets(labels, series.thresholds),
    ...percentileDatasets(labels, series.percentile_band),
  ];

  canvas._chart = new window.Chart(context, {
    type: 'line',
    data: { labels, datasets },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      animation: false,
      interaction: { mode: 'index', intersect: false },
      plugins: {
        legend: {
          labels: { color: '#93a2c4', boxWidth: 10, boxHeight: 2, font: { size: 11 } },
        },
        tooltip: {
          callbacks: {
            title: (items) => (items.length ? points[items[0].dataIndex].d : ''),
          },
        },
      },
      scales: {
        x: {
          grid: { color: 'rgba(36, 49, 79, 0.6)' },
          ticks: { color: '#93a2c4', maxTicksLimit: 10, font: { size: 10 } },
        },
        y: {
          grid: { color: 'rgba(36, 49, 79, 0.6)' },
          ticks: { color: '#93a2c4', font: { size: 10 } },
        },
      },
    },
  });
  return canvas._chart;
}

/** 总览价格周期图：多条序列叠加（价格 + 4 条基准线），按日期对齐后绘制。 */
export function renderOverviewChart(canvas, payload, { labelMap = {}, live = null } = {}) {
  if (!canvas || typeof window.Chart === 'undefined') return null;
  const series = Array.isArray(payload && payload.series) ? payload.series : [];
  if (canvas._chart) {
    canvas._chart.destroy();
    canvas._chart = null;
  }
  const main = series.find((item) => item.id === 'price') || series[0];
  const points = main && Array.isArray(main.points) ? main.points : [];
  if (series.length === 0 || points.length === 0) return null;

  const labels = points.map((point) => labelForPoint(point.d, points.length));
  const dateIndex = new Map(points.map((point, index) => [point.d, index]));
  const context = canvas.getContext('2d');
  const gradient = context.createLinearGradient(0, 0, 0, canvas.clientHeight || 360);
  gradient.addColorStop(0, 'rgba(76, 141, 255, 0.35)');
  gradient.addColorStop(1, 'rgba(76, 141, 255, 0.02)');

  const datasets = series.map((item) => {
    const values = new Array(labels.length).fill(null);
    (Array.isArray(item.points) ? item.points : []).forEach((point) => {
      const index = dateIndex.get(point.d);
      const value = Number(point.v);
      if (index !== undefined && Number.isFinite(value)) values[index] = value;
    });
    const isPrice = item.id === 'price';
    return {
      label: labelMap[item.id] || item.id,
      data: values,
      borderColor: OVERVIEW_COLORS[item.id] || '#8a97b5',
      backgroundColor: isPrice ? gradient : 'transparent',
      fill: isPrice,
      borderWidth: isPrice ? 2 : 1.5,
      borderDash: isPrice ? [] : [6, 4],
      pointRadius: 0,
      tension: 0.25,
      spanGaps: true,
    };
  });

  // 实时价：一条贯穿全图的水平参考线（取最后一点标注），与日线价格区分。
  const liveValue = Number(live && live.price);
  if (live && Number.isFinite(liveValue) && liveValue > 0) {
    datasets.push({
      label: labelMap.live || 'Live',
      data: labels.map(() => liveValue),
      borderColor: OVERVIEW_COLORS.live,
      borderDash: [2, 3],
      borderWidth: 1.25,
      pointRadius: 0,
      pointHitRadius: 0,
      tension: 0,
      fill: false,
      order: 1,
    });
  }

  canvas._chart = new window.Chart(context, {
    type: 'line',
    data: { labels, datasets },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      animation: false,
      interaction: { mode: 'index', intersect: false },
      plugins: {
        legend: {
          labels: { color: '#93a2c4', boxWidth: 10, boxHeight: 2, font: { size: 11 } },
        },
        tooltip: {
          callbacks: {
            title: (items) => (items.length ? points[items[0].dataIndex].d : ''),
            label: (item) =>
              `${item.dataset.label}: ${Number(item.parsed.y).toLocaleString('en-US', { maximumFractionDigits: 0 })}`,
          },
        },
      },
      scales: {
        x: {
          grid: { color: 'rgba(36, 49, 79, 0.6)' },
          ticks: { color: '#93a2c4', maxTicksLimit: 10, font: { size: 10 } },
        },
        y: {
          grid: { color: 'rgba(36, 49, 79, 0.6)' },
          ticks: { color: '#93a2c4', font: { size: 10 } },
        },
      },
    },
  });
  return canvas._chart;
}
