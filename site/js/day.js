// The card that opens for one day: its 24 hours, the day-ahead forecasts for it from the 2026 backtest and
// how far each one missed, and a link to the day's AI brief if there is one. Shared by the 3D year at the
// top of the page (js/year.js) and the 2026 calendar (js/calendar.js).
const year = JSON.parse(document.getElementById("site-data").textContent).year;
let backtest = null;  // every 2026 day's forecasts (data/days.json), fetched the first time a day is opened
let drivers = null;   // and what drove each of Loadline's forecasts (data/drivers.json)
const load = (name) => fetch(`data/${name}.json`).then((r) => (r.ok ? r.json() : {})).catch(() => ({}));

export function dayIndex(day) {
  return year.days.indexOf(day);
}

// Fill `card` (an element holding .day-title, .day-line, .day-chart, .day-score and .day-brief) for day
// number d of the year, and show it. Resolves false if another day was opened on the same card meanwhile.
export async function fillDayCard(card, d) {
  const part = (name) => card.querySelector(`.day-${name}`);
  card.dataset.day = String(d);
  const day = year.days[d];
  const [peak, hour] = year.peak[d];
  part("title").textContent = year.labels[d];
  part("line").textContent = `Peak ${peak.toFixed(1)} GW, ${hour}` + (hour.endsWith(".") ? "" : ".") +
    (d === year.record ? " The highest of the year." : "");
  part("score").textContent = "";
  part("brief").hidden = true;
  part("why").hidden = true;
  card.hidden = false;

  backtest = backtest || load("days");
  drivers = drivers || load("drivers");
  const [allScored, allDrivers] = await Promise.all([backtest, drivers]);
  const scored = allScored[day];
  const why = (allDrivers.days || {})[day];
  if (card.dataset.day !== String(d)) return false;
  const colors = year.colors;
  const series = [{ name: "What happened", short: "Actual", color: colors.actual, width: 2, dash: true,
    values: scored ? scored[0] : year.gw[d] }];
  if (scored) {
    series.push({ name: "ERCOT's forecast", short: "ERCOT", color: colors.ercot, values: scored[1] });
    series.push({ name: "Loadline's forecast", short: "Loadline", color: colors.loadline, width: 2.5, values: scored[2] });
  }
  const n = series[0].values.length;  // 23 or 25 on the days the clocks change
  const chart = part("chart");
  chart.replaceChildren();
  window.loadlineChart(chart, { unit: "GW", digits: 1, height: 190, series,
    labels: n === 24 ? year.axis : Array(n).fill(""),
    tips: n === 24 ? year.tips : series[0].values.map((_, i) => `Hour ${i + 1}`) });
  if (scored) {
    const miss = (k) => (scored[k].reduce((sum, v, i) => sum + Math.abs(v - scored[0][i]), 0) / n).toFixed(2);
    part("score").textContent = `Forecast as if at 10 a.m. the day before, Loadline missed by ${miss(2)} GW an hour ` +
      `on average; ERCOT's own forecast missed by ${miss(1)} GW.`;
  } else if (year.backtest && day > year.backtest[1]) {
    const last = new Date(year.backtest[1]).toLocaleDateString("en-US", { month: "long", day: "numeric", timeZone: "UTC" });
    part("score").textContent = `The 2026 backtest ends on ${last}, so there is no backtest forecast for this day. ` +
      "Live forecasts are scored in the track record below.";
  } else {
    part("score").textContent = "The 2026 backtest starts on January 1, so there is no forecast for this day to compare.";
  }
  if (scored && why) {  // what drove Loadline's forecast, hour by hour, following the pointer on the chart
    const loadline = scored[2];
    window.loadlineDrivers(part("why").querySelector(".drivers"), {
      groups: allDrivers.groups, hours: why, totals: loadline.map((v) => v * 1000),
      tips: n === 24 ? year.tips : loadline.map((_, i) => `hour ${i + 1}`),
      peak: loadline.indexOf(Math.max(...loadline)),
    }, chart);
    part("why").hidden = false;
  }
  const brief = year.briefs[day];
  if (brief) {
    const link = document.createElement("a");
    link.href = `#${brief}`;
    link.textContent = "Read the AI analyst's brief for this day";
    link.addEventListener("click", () => { document.getElementById(brief).open = true; });
    part("brief").replaceChildren(link);
    part("brief").hidden = false;
  }
  return true;
}
