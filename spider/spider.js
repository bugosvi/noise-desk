/* Noise Desk spider dashboard — visualizes 8 gates; never places orders. */
(() => {
  const GATES = [
    { id: "00", name: "SCAN", title: "00 SCAN: first candle direction?" },
    { id: "01", name: "NEWS", title: "01 NEWS: high-impact calendar?" },
    { id: "02", name: "NOISE", title: "02 NOISE: outside 14-day band?" },
    { id: "03", name: "AGREE", title: "03 AGREE: papers agree / override?" },
    { id: "04", name: "COST", title: "04 COST: fees under 10% of 1R?" },
    { id: "05", name: "STRESS", title: "05 STRESS: doubled fees ok?" },
    { id: "06", name: "RECORD", title: "06 RECORD: under daily trade cap?" },
    { id: "07", name: "TICKET", title: "07 TICKET: exact paper order" },
  ];

  const COLORS = { PASS: "#5eead4", FAIL: "#f472b6", WAIT: "#f59e0b", SKIP: "#9ca3af" };
  const reduceMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;

  const example = {
    mode: "CHECK",
    symbol: "MES",
    time: "2026-10-22 11:00",
    check: "3/12",
    market: {
      price: 5842.5, upper: 5838.2, lower: 5811.4, vwap: 5825.1,
      sigma_pct: 0.21, or_high: 5820.0, or_low: 5812.25, bias: "SHORT",
    },
    gates: GATES.map((g, i) => ({
      id: g.id, name: g.name,
      detail: ["RED bias SHORT", "clear", "BELOW 5811.40", "papers agree", "fees 6% of 1R", "stress ok", "0/5 used", "SELL 1 @ 5842.50"][i],
      state: i < 8 ? "PASS" : "PASS",
    })),
    score: { passed: 8, total: 8 },
    verdict: "TRADE",
    why: "SHORT 1 MES — papers agree at 11:00 check",
    ticket: {
      side: "SELL", qty: 1, type: "MARKET", entry: 5842.5, stop: 5820.0,
      target: 5617.5, breakeven_at: 5775.0, risk_pts: 22.5, fees_pct_of_r: 0.033,
    },
    position: { open_r: 0, breakeven_armed: false },
    challenge: { balance: 10, rung: 0, next_rung: 20, status: "LIVE" },
    wire: [{ headline: "Example data only", source: "spider", effect: "none" }],
    log: ["11:00 example check rendered"],
    rule_change: null,
  };
  // Fix example: gate 2 should be PASS for below — actually price 5842 > upper for SHORT? Use consistent short breakout
  example.market.price = 5805.0;
  example.ticket.entry = 5805.0;
  example.gates[2].detail = "BELOW 5811.40";
  example.gates[7].detail = "SELL 1 @ 5805.00 stop 5820.00 tgt 5580.00";
  example.why = "SHORT 1 MES — papers agree at 11:00 check (example)";

  let data = structuredClone(example);
  let crawl = { i: 0, t: 0, playing: false };
  let raf = 0;

  const $ = (id) => document.getElementById(id);
  const canvas = $("spider");
  const ctx = canvas.getContext("2d");

  function ladderHtml(rung) {
    const steps = [];
    let v = 10;
    for (let i = 0; i < 12; i++) {
      steps.push(`<span class="${i === rung ? "on" : ""}">$${v.toLocaleString()}</span>`);
      v *= 2;
    }
    return steps.join("");
  }

  function parsePaste(text) {
    const m = text.match(/\{[\s\S]*\}/);
    if (!m) throw new Error("No JSON object found in paste");
    return JSON.parse(m[0]);
  }

  function verdictWord(v) {
    if (v === "TRADE") return data.ticket?.side === "BUY" ? "BUY" : "SELL";
    if (v === "NO_TRADE") return "WAIT";
    if (v === "MOVE_STOP") return "HOLD";
    return v || "WAIT";
  }

  function renderUI() {
    const bal = Number($("bal").value) || data.challenge?.balance || 10;
    const rung = Number($("rung").value) || data.challenge?.rung || 0;
    $("statusbar").textContent =
      `noise-desk ▸ MES ▸ ${data.time || "—"} ET ▸ check ${data.check || "—"} ▸ $${bal.toFixed(2)} · rung ${rung}`;
    const w = verdictWord(data.verdict);
    const word = $("sigWord");
    word.textContent = w;
    word.className = "word " + (w === "BUY" ? "buy" : w === "SELL" ? "sell" : w === "HOLD" || w === "EXIT" ? "hold" : "wait");
    const t = data.ticket;
    $("sigTicket").textContent = t
      ? `${t.side} ${t.qty} · entry ${t.entry} · stop ${t.stop} · tgt ${t.target}`
      : "entry — · stop — · target —";
    $("sigNews").textContent = (data.wire && data.wire[0]?.headline) || data.why || "";
    $("sigWhy").textContent = data.why || "";
    $("gates").innerHTML = (data.gates || []).map(
      (g) => `<div class="gate-bar"><i class="${g.state}"></i> ${g.id} ${g.name} — ${g.detail || ""} <span class="muted">${g.state}</span></div>`
    ).join("");
    $("score").textContent = `${data.score?.passed ?? 0}/8`;
    $("ladder").innerHTML = ladderHtml(rung);
    $("log").innerHTML = (data.log || []).map((l) => `<div>${l}</div>`).join("") || '<div class="muted">—</div>';
    if (t && data.verdict === "TRADE") {
      $("ticket").textContent = `${t.side} ${t.qty} MES market\nSL ${t.stop}  TP ${t.target}\nrisk ${t.risk_pts} pts`;
      $("copyOrder").disabled = false;
      $("copyOrder").dataset.order =
        `${t.side} ${t.qty} MES1! at market, Stop Loss ${t.stop}, Take Profit ${t.target}`;
    } else {
      $("ticket").textContent = "—";
      $("copyOrder").disabled = true;
    }
    drawMini();
    $("tabs").innerHTML = GATES.map((g, i) =>
      `<span class="${crawl.i === i ? "on" : ""}">${g.id} ${g.name}</span>`
    ).join("");
    const readout = [
      `noise-desk ▸ MES ▸ ${data.time} ET ▸ check ${data.check} ▸ $${bal} · rung ${rung}`,
      ...(data.gates || []).map((g) => `${g.id} ${g.name.padEnd(8)} ${(g.detail || "").padEnd(40)} ${g.state}`),
      `SPEC SCORE  ${data.score?.passed}/8`,
      `VERDICT     ► ${data.verdict}`,
      `WHY         ${data.why}`,
    ].join("\n");
    $("out").textContent = readout;
  }

  function drawMini() {
    const c = $("mini").getContext("2d");
    const w = c.canvas.width, h = c.canvas.height;
    c.clearRect(0, 0, w, h);
    c.fillStyle = "#05070a"; c.fillRect(0, 0, w, h);
    const m = data.market || {};
    const vals = [m.lower, m.vwap, m.price, m.upper].filter((x) => typeof x === "number");
    if (vals.length < 4) return;
    const min = Math.min(...vals) - 2, max = Math.max(...vals) + 2;
    const y = (v) => h - 10 - ((v - min) / (max - min)) * (h - 20);
    c.strokeStyle = "#5eead4"; c.beginPath(); c.moveTo(20, y(m.upper)); c.lineTo(w - 20, y(m.upper)); c.stroke();
    c.strokeStyle = "#f472b6"; c.beginPath(); c.moveTo(20, y(m.lower)); c.lineTo(w - 20, y(m.lower)); c.stroke();
    c.strokeStyle = "#e5e7eb55"; c.beginPath(); c.moveTo(20, y(m.vwap)); c.lineTo(w - 20, y(m.vwap)); c.stroke();
    c.fillStyle = "#e5e7eb"; c.beginPath(); c.arc(w / 2, y(m.price), 4, 0, Math.PI * 2); c.fill();
  }

  // --- spider clusters ---
  const clusters = GATES.map((g, i) => {
    const ang = -Math.PI / 2 + (i / GATES.length) * Math.PI * 2;
    const cx = 600 + Math.cos(ang) * 190;
    const cy = 260 + Math.sin(ang) * 170;
    const dots = [];
    for (let n = 0; n < 180; n++) {
      const a = Math.random() * Math.PI * 2;
      const r = 18 + Math.random() * 42;
      dots.push({ x: cx + Math.cos(a) * r, y: cy + Math.sin(a) * r });
    }
    return { ...g, cx, cy, dots };
  });

  function gateColor(i) {
    const st = data.gates?.[i]?.state || "SKIP";
    return COLORS[st] || COLORS.SKIP;
  }

  function drawSpiderFrame(progressGate) {
    const w = canvas.width, h = canvas.height;
    ctx.clearRect(0, 0, w, h);
    ctx.fillStyle = "#05070a";
    ctx.fillRect(0, 0, w, h);

    // silk between clusters
    ctx.strokeStyle = "#1f2a33";
    ctx.lineWidth = 1;
    for (let i = 0; i < clusters.length; i++) {
      const a = clusters[i], b = clusters[(i + 1) % clusters.length];
      ctx.beginPath(); ctx.moveTo(a.cx, a.cy); ctx.lineTo(b.cx, b.cy); ctx.stroke();
    }

    clusters.forEach((cl, i) => {
      const col = gateColor(i);
      const active = i === Math.floor(progressGate);
      cl.dots.forEach((d, di) => {
        ctx.fillStyle = active && di % 7 === 0 ? col : "#1a2430";
        ctx.globalAlpha = active ? 0.9 : 0.45;
        ctx.fillRect(d.x, d.y, 1.6, 1.6);
      });
      ctx.globalAlpha = 1;
      ctx.fillStyle = active ? col : "#6b7a88";
      ctx.font = "12px ui-monospace, monospace";
      ctx.fillText(cl.id + " " + cl.name, cl.cx - 28, cl.cy + 60);
    });

    // center
    ctx.fillStyle = "#5eead4";
    ctx.font = "13px ui-monospace, monospace";
    ctx.fillText("NOISE DESK", 560, 255);
    ctx.fillStyle = "#6b7a88";
    ctx.fillText("8 gates", 575, 275);

    const gi = Math.min(clusters.length - 1, Math.floor(progressGate));
    const cl = clusters[gi];
    const title = GATES[gi].title;
    ctx.fillStyle = "#e5e7eb";
    ctx.font = "14px ui-monospace, monospace";
    ctx.fillText(title, 24, 28);
    const verdict = data.verdict === "TRADE" ? "► TRADE — awaiting approval" : `► ${data.verdict}`;
    ctx.fillStyle = data.verdict === "TRADE" ? "#5eead4" : "#f8fafc";
    ctx.fillText(verdict, w - 320, 28);

    // spider body
    const phase = progressGate - gi;
    const dot = cl.dots[Math.floor(phase * cl.dots.length) % cl.dots.length];
    const sx = dot.x, sy = dot.y;
    ctx.strokeStyle = "#5eead4";
    ctx.lineWidth = 1.2;
    for (let leg = 0; leg < 8; leg++) {
      const a = (leg / 8) * Math.PI * 2 + phase * 2;
      ctx.beginPath();
      ctx.moveTo(sx, sy);
      ctx.quadraticCurveTo(
        sx + Math.cos(a) * 18,
        sy + Math.sin(a) * 18,
        sx + Math.cos(a) * 28 + Math.sin(phase * 6 + leg) * 4,
        sy + Math.sin(a) * 28
      );
      ctx.stroke();
    }
    ctx.fillStyle = "#e5e7eb";
    ctx.beginPath(); ctx.arc(sx, sy, 3.2, 0, Math.PI * 2); ctx.fill();
  }

  function tick() {
    if (!crawl.playing) return;
    crawl.t += reduceMotion ? 0.2 : 0.035;
    crawl.i = Math.min(GATES.length - 0.001, crawl.t);
    drawSpiderFrame(crawl.i);
    $("tabs").innerHTML = GATES.map((g, i) =>
      `<span class="${Math.floor(crawl.i) === i ? "on" : ""}">${g.id} ${g.name}</span>`
    ).join("");
    if (crawl.i >= GATES.length - 0.01) {
      if ($("loop").checked) {
        crawl.t = 0; crawl.i = 0;
      } else {
        crawl.playing = false;
        drawSpiderFrame(GATES.length - 0.001);
        return;
      }
    }
    raf = requestAnimationFrame(tick);
  }

  function startCrawl() {
    cancelAnimationFrame(raf);
    crawl = { i: 0, t: 0, playing: true };
    if (reduceMotion) {
      drawSpiderFrame(GATES.length - 0.001);
      crawl.playing = false;
      return;
    }
    tick();
  }

  $("replay").onclick = startCrawl;
  $("loadExample").onclick = () => {
    data = structuredClone(example);
    $("exTag").style.display = "";
    $("bal").value = 10; $("rung").value = 0;
    renderUI(); startCrawl();
  };
  $("render").onclick = () => {
    try {
      data = parsePaste($("paste").value);
      $("exTag").style.display = "none";
      if (data.challenge?.balance != null) $("bal").value = data.challenge.balance;
      if (data.challenge?.rung != null) $("rung").value = data.challenge.rung;
      renderUI(); startCrawl();
    } catch (e) {
      $("out").textContent = "Parse error: " + e.message;
    }
  };
  $("copyOrder").onclick = () => {
    const o = $("copyOrder").dataset.order;
    if (o) navigator.clipboard.writeText(o);
  };
  $("copyPrompt").onclick = () => {
    navigator.clipboard.writeText(window.DESK_PROMPT || "");
  };

  renderUI();
  startCrawl();
})();
