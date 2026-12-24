"use strict";

const AWARDS = {
  mvp: { short: "MVP", name: "Most Valuable Player" },
  dpoy: { short: "DPOY", name: "Defensive Player of the Year" },
  roy: { short: "ROTY", name: "Rookie of the Year" },
};
const TEAMS = {
  ATL: ["Hawks", "#c8102e"], BOS: ["Celtics", "#007a33"], BKN: ["Nets", "#4a4a4a"],
  CHA: ["Hornets", "#00788c"], CHI: ["Bulls", "#ce1141"], CLE: ["Cavaliers", "#860038"],
  DAL: ["Mavericks", "#00538c"], DEN: ["Nuggets", "#1d4a7a"], DET: ["Pistons", "#1d42ba"],
  GSW: ["Warriors", "#1d428a"], HOU: ["Rockets", "#ce1141"], IND: ["Pacers", "#1b3f7d"],
  LAC: ["Clippers", "#1d428a"], LAL: ["Lakers", "#552583"], MEM: ["Grizzlies", "#5d76a9"],
  MIA: ["Heat", "#98002e"], MIL: ["Bucks", "#00471b"], MIN: ["Timberwolves", "#236192"],
  NOP: ["Pelicans", "#1b3f6e"], NYK: ["Knicks", "#006bb6"], OKC: ["Thunder", "#007ac1"],
  ORL: ["Magic", "#0077c0"], PHI: ["76ers", "#006bb6"], PHX: ["Suns", "#4a2a86"],
  POR: ["Trail Blazers", "#b3282d"], SAC: ["Kings", "#5a2d81"], SAS: ["Spurs", "#5f666d"],
  TOR: ["Raptors", "#a80f2f"], UTA: ["Jazz", "#3b2a78"], WAS: ["Wizards", "#1b3f7d"],
};
const COLORS = ["#338ced", "#e76624", "#00a888", "#d28e05", "#e24d8b"]; // checked for colour blindness
const DAY = 864e5;

const $ = (id) => document.getElementById(id);
const teamName = (code) => TEAMS[code]?.[0] ?? code;
const parseDay = (text) => new Date(text + "T12:00:00");
const shortDay = (date) => date.toLocaleDateString("en-US", { month: "short", day: "numeric" });
const longDay = (text) => parseDay(text).toLocaleDateString("en-US", { month: "long", day: "numeric", year: "numeric" });

/** Make an element. Text always goes in as text, never as HTML. */
function el(tag, className, ...children) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  node.append(...children.filter((c) => c != null));
  return node;
}

function svg(tag, attributes, text) {
  const node = document.createElementNS("http://www.w3.org/2000/svg", tag);
  for (const [key, value] of Object.entries(attributes)) node.setAttribute(key, value);
  if (text != null) node.textContent = text;
  return node;
}

function photo(player) {
  const box = el("div", "photo");
  box.style.setProperty("--team", TEAMS[player.team]?.[1] ?? "#444");
  const img = el("img");
  img.alt = "";
  img.src = `photos/${player.id}.png`;
  img.onerror = () => {
    const initials = player.name.split(" ").slice(0, 2).map((word) => word[0]).join("");
    img.replaceWith(el("span", "initials", initials));
  };
  box.append(img);
  return box;
}

/** Arrow against last week's ranking; nothing in the season's first week. */
function movement(player, award) {
  if (award.history.length < 2) return null;
  if (player.previous_rank == null) return el("span", "move up", "New");
  const change = player.previous_rank - player.rank;
  if (!change) return el("span", "move same", "No change");
  const node = el("span", "move " + (change > 0 ? "up" : "down"), (change > 0 ? "▲ " : "▼ ") + Math.abs(change));
  node.setAttribute("aria-label", `${change > 0 ? "Up" : "Down"} ${Math.abs(change)} since last week`);
  return node;
}

function details(player, award) {
  const stats = el("dl", "stats", ...player.stats.map((s) => el("div", "", el("dt", "", s.label), el("dd", "", s.value))));
  const body = el("div", "body",
    el("h3", "", player.name),
    el("div", "sub", el("span", "", teamName(player.team)),
      el("b", "", player.label), movement(player, award)),
    stats);
  if (player.reasons.length) {
    body.append(el("p", "helped", "Helped most by ", el("b", "", player.reasons.map((r) => r.label.toLowerCase()).join(", "))));
  }
  if (!player.can_reach_65) body.append(el("p", "warn", "⚠ May not reach the 65 games needed to be eligible"));
  return el("div", "detail", photo(player), body);
}

/* ---------- Pop-up on hover or focus; a bottom sheet on phones ---------- */

const pop = $("pop"), sheet = $("sheet");
const canHover = matchMedia("(hover: hover) and (min-width: 761px)");
let timer, openCard;

function hidePop() {
  clearTimeout(timer);
  pop.hidden = true;
  openCard = null;
}

function showPop(card, player, award) {
  if (openCard === card) return;
  openCard = card;
  pop.replaceChildren(details(player, award));
  pop.hidden = true;
  pop.hidden = false; // restarts the animation
  const poster = card.querySelector(".photo").getBoundingClientRect();
  const { offsetWidth: w, offsetHeight: h } = pop;
  const clamp = (value, low, high) => Math.max(low, Math.min(value, high));
  const left = clamp(poster.left + poster.width / 2 - w / 2, 12, document.documentElement.clientWidth - w - 12);
  const top = clamp(poster.top + poster.height / 2 - h / 2, 72, Math.max(72, innerHeight - h - 12));
  pop.style.left = left + scrollX + "px";
  pop.style.top = top + scrollY + "px";
}

function showSheet(player, award) {
  const close = el("button", "close", "×");
  close.setAttribute("aria-label", "Close");
  close.onclick = () => sheet.close();
  sheet.replaceChildren(close, details(player, award));
  sheet.showModal();
}

function bind(card, player, award) {
  const later = () => { clearTimeout(timer); timer = setTimeout(() => showPop(card, player, award), 280); };
  card.addEventListener("pointerenter", (e) => { if (canHover.matches && e.pointerType === "mouse") later(); });
  card.addEventListener("pointerleave", (e) => {
    clearTimeout(timer);
    if (openCard && !pop.contains(e.relatedTarget)) hidePop();
  });
  card.addEventListener("focus", () => { if (canHover.matches && card.matches(":focus-visible")) showPop(card, player, award); });
  card.addEventListener("blur", hidePop);
  card.addEventListener("click", () => (canHover.matches ? showPop(card, player, award) : showSheet(player, award)));
}
pop.addEventListener("pointerleave", hidePop);
sheet.addEventListener("click", (e) => { if (e.target === sheet) sheet.close(); });
addEventListener("keydown", (e) => { if (e.key === "Escape") hidePop(); });
addEventListener("resize", hidePop);

/* ---------- Page sections ---------- */

function hero(data) {
  const award = data.awards.mvp, leader = award.players[0];
  const stat = (label) => leader.stats.find((s) => s.label === label)?.value;
  const button = (text, href, className) => { const a = el("a", className, text); a.href = href; return a; };
  $("hero").append(photo(leader), el("div", "hero-text",
    el("p", "kicker", "Leading the MVP race"),
    el("h1", leader.name.split(/[\s-]/).some((word) => word.length > 11) ? "long" : "", leader.name),
    el("p", "line", `${stat("PPG")} points, ${stat("RPG")} rebounds and ${stat("APG")} assists a game for the ${teamName(leader.team)}. ` +
      `${leader.label}, ahead of ${award.players[1].name}.`),
    el("div", "buttons", button("See the top five", "#mvp", "btn"), button("How much to trust it", "#trust", "btn alt"))));
}

function row(key, award) {
  const cards = award.players.map((player) => {
    const poster = photo(player);
    poster.append(el("span", "num", String(player.rank)), el("span", "label", player.label));
    const card = el("button", "card", poster,
      el("div", "meta", el("div", "name", player.name),
        el("div", "sub", el("span", "", teamName(player.team)), movement(player, award))));
    card.type = "button";
    bind(card, player, award);
    return el("li", "", card);
  });
  const section = el("section", "row",
    el("div", "row-head", el("h2", "", `Top 5 for ${AWARDS[key].short}`), el("p", "", AWARDS[key].name)),
    el("ol", "posters", ...cards));
  section.id = key;
  return section;
}

function why(award) {
  const longest = Math.max(...award.players.flatMap((p) => p.reasons.map((r) => r.weight)));
  $("why").replaceChildren(...award.players.map((player) => el("li", "",
    el("span", "n", String(player.rank)),
    el("div", "", el("b", "", player.name), ...player.reasons.map((r) => {
      const bar = el("i");
      bar.style.width = Math.max(2, (r.weight / longest) * 100) + "%";
      return el("div", "reason", el("span", "", r.label, el("span", "", ": " + r.detail)), bar);
    })))));
}

function chartTable(award) {
  const head = el("tr", "", el("th", "", "Games through"), ...award.players.map((p) => el("th", "", p.name)));
  const rows = award.history.map((week) => el("tr", "", el("td", "", shortDay(parseDay(week.date))),
    ...week.ranks.map((rank) => el("td", "", rank == null ? "–" : String(rank)))));
  $("chart-table").replaceChildren(el("table", "", el("thead", "", head), el("tbody", "", ...rows)));
}

function chart(award) {
  const box = $("chart"), width = box.clientWidth, height = box.clientHeight;
  const weeks = award.history.map((w) => ({ ...w, time: parseDay(w.date).getTime() }));
  const first = weeks[0].time, last = weeks.at(-1).time;
  const end = Math.max(last, first + 28 * DAY); // leave room to grow in the first weeks
  const small = width < 520;
  const label = (p) => (small ? p.name.split(" ").slice(1).join(" ") : p.name);
  const room = Math.max(...award.players.map((p) => label(p).length)) * 7.8 + 28;
  const pad = { top: 22, right: room, bottom: 48, left: 42 };
  const worst = Math.max(...weeks.flatMap((w) => w.ranks));
  const lowest = Math.min(10, Math.max(5, worst)); // anyone below 10th sits on the last line
  const x = (time) => pad.left + 10 + ((time - first) / (end - first)) * (width - pad.left - pad.right - 10);
  const y = (rank) => pad.top + ((Math.min(rank, lowest) - 1) / (lowest - 1)) * (height - pad.top - pad.bottom);
  const root = svg("svg", { viewBox: `0 0 ${width} ${height}`, role: "img", "aria-label": "Rank by week. The table below has the same numbers." });

  for (let rank = 1; rank <= lowest; rank++) {
    root.append(svg("line", { x1: pad.left, x2: width - pad.right, y1: y(rank), y2: y(rank), stroke: "#333" }),
      svg("text", { x: pad.left - 10, y: y(rank) + 4, "text-anchor": "end" }, rank + (rank === 10 && worst > 10 ? "+" : ordinal(rank))));
  }
  const every = Math.ceil(weeks.length / (small ? 3 : 6));
  weeks.forEach((w, i) => {
    if ((weeks.length - 1 - i) % every === 0) root.append(svg("text", { x: x(w.time), y: height - 10, "text-anchor": "middle" }, shortDay(new Date(w.time))));
  });
  const hair = svg("line", { y1: pad.top, y2: height - pad.bottom, stroke: "#888", visibility: "hidden" });
  root.append(hair);

  award.players.forEach((player, i) => {
    let path = "", pen = "M";
    weeks.forEach((w) => {
      if (w.ranks[i] == null) { pen = "M"; return; }
      path += `${pen}${x(w.time)},${y(w.ranks[i])}`;
      pen = "L";
    });
    root.append(svg("path", { d: path, fill: "none", stroke: COLORS[i], "stroke-width": 3, "stroke-linejoin": "round" }));
  });
  award.players.forEach((player, i) => {
    root.append(svg("circle", { cx: x(last), cy: y(player.rank), r: 6, fill: COLORS[i], stroke: "#161514", "stroke-width": 2 }),
      svg("text", { x: x(last) + 14, y: y(player.rank) + 5, class: "label" }, label(player)));
  });

  const tip = el("div", "tip");
  tip.hidden = true;
  root.addEventListener("pointermove", (e) => {
    const at = e.clientX - box.getBoundingClientRect().left;
    const week = weeks.reduce((a, b) => (Math.abs(x(b.time) - at) < Math.abs(x(a.time) - at) ? b : a));
    hair.setAttribute("x1", x(week.time));
    hair.setAttribute("x2", x(week.time));
    hair.setAttribute("visibility", "visible");
    const order = award.players.map((p, i) => ({ p, i, rank: week.ranks[i] })).sort((a, b) => (a.rank ?? 999) - (b.rank ?? 999));
    tip.replaceChildren(el("p", "", "Games through " + shortDay(new Date(week.time))), el("ul", "", ...order.map(({ p, i, rank }) => {
      const key = el("i");
      key.style.background = COLORS[i];
      return el("li", "", key, el("b", "", rank == null ? "–" : rank + ordinal(rank)), p.name);
    })));
    tip.hidden = false;
    const beside = x(week.time) + 14;
    tip.style.left = Math.max(0, beside + tip.offsetWidth > width ? x(week.time) - tip.offsetWidth - 14 : beside) + "px";
  });
  root.addEventListener("pointerleave", () => { tip.hidden = true; hair.setAttribute("visibility", "hidden"); });
  box.replaceChildren(root, tip);
  $("chart-note").textContent = weeks.length > 1
    ? "Each player's rank after every Sunday update."
    : "This is the first weekly ranking. The lines start with the next Sunday update.";
}

/** What the leaders were called at each point: "Christmas leaders", "Final picks". */
const leaders = (point) => (point.name === "Season's end" ? "Final picks" : point.name + " leaders");

function trust(record) {
  const now = record.points[record.now];
  const wins = Object.values(now.awards).map((a) => a.won), fewest = Math.min(...wins);
  const alone = wins.filter((won) => won === fewest).length === 1;
  const total = now.awards.mvp.seasons.length;
  $("trust-lead").textContent = `We replayed the past ${total} seasons to see how often the player ranked first went on to win. ` +
    "The big numbers are for this point in the season, and they change as it goes on.";
  $("trust-grid").append(...Object.entries(now.awards).map(([key, { won, top3, seasons }]) => {
    const growth = record.points.map((point, i) => {
      const count = point.awards[key].won, bar = el("i");
      bar.style.width = (count / total) * 100 + "%";
      return el("li", i === record.now ? "now" : "", el("span", "", point.name), el("span", "track", bar), el("b", "", String(count)));
    });
    const rows = [...seasons].reverse().map((r) => el("tr", "", el("td", "", r.season), el("td", "", r.pick),
      el("td", "", r.winner_rank === 1 ? "✓ Won" : `✗ ${r.winner} won (${r.winner_rank ? "we had them " + r.winner_rank + ordinal(r.winner_rank) : "not in our list yet"})`)));
    return el("article", "record",
      el("h3", "", AWARDS[key].name),
      el("span", "badge" + (alone && won === fewest ? "" : " blank"), "Least reliable right now"),
      el("div", "big", `${won} of ${total}`),
      el("p", "", el("b", "", `${leaders(now)} who won the award. `), `The winner was in our top three in ${top3} of ${total} seasons.`),
      el("div", "full", el("p", "", el("b", "", "How it changes through the season")), el("ol", "growth", ...growth),
        el("details", "", el("summary", "", `${now.name}: see every season`), el("div", "scroll",
          el("table", "", el("thead", "", el("tr", "", el("th", "", "Season"), el("th", "", "Our pick"), el("th", "", "Result"))), el("tbody", "", ...rows))))));
  }));
}

function ordinal(n) {
  if (n % 100 > 10 && n % 100 < 14) return "th";
  return { 1: "st", 2: "nd", 3: "rd" }[n % 10] ?? "th";
}

function start(data) {
  hero(data);
  $("status").textContent = `${data.season} season, games through ${longDay(data.through)}. Updated every Sunday.`;
  $("rows").append(...Object.entries(data.awards).map(([key, award]) => row(key, award)));
  $("race").hidden = $("trust").hidden = false;
  trust(data.record);

  let shown = "mvp";
  const draw = () => chart(data.awards[shown]);
  const choose = (key) => {
    shown = key;
    for (const tab of $("tabs").children) tab.setAttribute("aria-pressed", tab.dataset.award === key);
    draw();
    chartTable(data.awards[key]);
    why(data.awards[key]);
  };
  $("tabs").append(...Object.keys(data.awards).map((key) => {
    const tab = el("button", "", AWARDS[key].short);
    tab.type = "button";
    tab.dataset.award = key;
    tab.onclick = () => choose(key);
    return tab;
  }));
  choose(shown);
  let width = $("chart").clientWidth;
  new ResizeObserver(() => {
    if ($("chart").clientWidth !== width) { width = $("chart").clientWidth; draw(); }
  }).observe($("chart"));
  if (location.hash) document.getElementById(location.hash.slice(1))?.scrollIntoView();
}

addEventListener("scroll", () => document.querySelector(".nav").classList.toggle("solid", scrollY > 40), { passive: true });

fetch("data/rankings.json", { cache: "no-cache" })
  .then((response) => { if (!response.ok) throw new Error(response.status); return response.json(); })
  .then(start)
  .catch((error) => {
    console.error(error);
    $("status").textContent = "The rankings could not be loaded. Please try again in a minute.";
  });
