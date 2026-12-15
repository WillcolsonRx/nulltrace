(() => {
  "use strict";

  // Copy buttons
  document.querySelectorAll(".copy-btn").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const text = btn.getAttribute("data-copy") || "";
      try {
        await navigator.clipboard.writeText(text);
        const orig = btn.textContent;
        btn.textContent = "Copied";
        setTimeout(() => (btn.textContent = orig), 1400);
      } catch {
        btn.textContent = "Select text";
      }
    });
  });

  // Tabs
  const tabs = document.querySelectorAll(".tab");
  const panels = document.querySelectorAll(".tab-panel");
  tabs.forEach((tab) => {
    tab.addEventListener("click", () => {
      const target = tab.getAttribute("data-tab");
      tabs.forEach((t) => {
        const active = t === tab;
        t.classList.toggle("active", active);
        t.setAttribute("aria-selected", String(active));
      });
      panels.forEach((p) => p.classList.toggle("active", p.id === `panel-${target}`));
    });
  });

  // 01: MNAR Cohort Bias Lab
  const slObs = document.getElementById("sl-obs");
  const slWith = document.getElementById("sl-with");
  const slLo = document.getElementById("sl-lo");
  const slHi = document.getElementById("sl-hi");
  const slNa = document.getElementById("sl-na");

  function updateMnar() {
    const obs = Number(slObs.value);
    const w = Number(slWith.value);
    let lo = Number(slLo.value);
    let hi = Number(slHi.value);
    if (lo > hi) {
      hi = lo;
      slHi.value = String(hi);
    }
    const na = Number(slNa.value);

    document.getElementById("lbl-obs").textContent = String(obs);
    document.getElementById("lbl-with").textContent = String(w);
    document.getElementById("lbl-lo").textContent = String(lo);
    document.getElementById("lbl-hi").textContent = String(hi);
    document.getElementById("lbl-na").textContent = String(na);

    const obsMean = 41.2;
    const obsSum = obs * obsMean;
    const eligible = obs + w;
    const meanLo = (obsSum + w * lo) / eligible;
    const meanHi = (obsSum + w * hi) / eligible;
    const biased = obsMean < meanLo || obsMean > meanHi;
    const maxErr = Math.max(Math.abs(obsMean - meanLo), Math.abs(meanHi - obsMean));
    const cov = (obs / eligible) * 100;

    document.getElementById("out-sql").textContent = obsMean.toFixed(2);
    document.getElementById("out-ieee").textContent = w > 0 ? "NaN" : obsMean.toFixed(2);
    document.getElementById("out-nt").textContent =
      w > 0 ? `[${meanLo.toFixed(2)}, ${meanHi.toFixed(2)}]` : obsMean.toFixed(2);
    document.getElementById("out-bias").textContent = `bias_detected = ${biased ? "True" : "False"}`;

    const clampPct = (v) => Math.max(0, Math.min(100, (v / 120) * 100));
    const ivEl = document.getElementById("vis-interval");
    const leftPct = clampPct(meanLo);
    const rightPct = clampPct(meanHi);
    ivEl.style.left = `${leftPct}%`;
    ivEl.style.width = `${Math.max(1.2, rightPct - leftPct)}%`;
    document.getElementById("vis-sql").style.left = `${clampPct(obsMean)}%`;

    document.getElementById("mnar-console").textContent =
      `[MEAN] result=${w > 0 ? `Neg(withheld, domain=Interval([${meanLo.toFixed(2)}, ${meanHi.toFixed(2)}]))` : `Known(${obsMean.toFixed(2)})`}\n` +
      `  counts: total=${eligible + na}, eligible=${eligible}, observed=${obs} (${cov.toFixed(1)}%), missing=${w}, inapplicable=${na}\n` +
      `  naive_observed_only=${obsMean.toFixed(2)}, max_possible_error=${maxErr.toFixed(2)}, bias_detected=${biased}`;
  }
  [slObs, slWith, slLo, slHi, slNa].forEach((el) => el.addEventListener("input", updateMnar));
  updateMnar();

  // 02: Supervaluation Sandbox
  const presets = [
    {
      expr: "0 * withheld(domain=Interval(10, 50))",
      naive: "SQL: NULL  |  IEEE-754: NaN",
      result: "Known(0)",
      trace: "Singleton collapse: 0 * x == 0 for every finite x in [10, 50]",
      why: "WITHHELD is existent-opaque: the underlying salary/age exists in R, so multiplication by 0 yields 0 across all possible worlds.",
    },
    {
      expr: "0 * inapplicable(source='ehr', field='pregnancy_weeks')",
      naive: "SQL: NULL  |  IEEE-754: NaN",
      result: "Neg(inapplicable, Unconstrained())",
      trace: "inapplicable@ehr.pregnancy_weeks[not_applicable]",
      why: "INAPPLICABLE is non-existent: fabricating 0 would corrupt domain semantics, so NullTrace preserves non-existence.",
    },
    {
      expr: "ep_min(5, withheld(domain=Interval(10, 50)))",
      naive: "SQL: 5 (drops null)  |  IEEE-754: NaN",
      result: "Known(5)",
      trace: "Exact collapse: min(5, [10, 50]) == [5, 5]",
      why: "Because 5 <= 10, every realization of the withheld operand is at least 10, proving min == 5 without seeing the hidden value.",
    },
    {
      expr: "Known(0) / withheld(domain=Interval(0, 10))",
      naive: "SQL: NULL  |  IEEE-754: NaN",
      result: "Neg(withheld, Interval([0.0, 0.0]))  [note=possible_zero_division]",
      trace: "/(withheld@unspecified[redacted]) [note=possible_zero_division]",
      why: "Because 0 is inside [0, 10], 0/0 is undefined in one possible world; NullTrace refuses false collapse and flags zero-division risk.",
    },
    {
      expr: "reconcile([withheld(Interval(10, 25)), lost(Interval(25, 40))])",
      naive: "Ad-hoc COALESCE picks first non-null or fails",
      result: "Known(25.0)",
      trace: "Domain intersection: [10, 25] ∩ [25, 40] == [25, 25]",
      why: "Intersecting two distinct partial constraints collapses the feasible region to a unique point Known(25.0).",
    },
    {
      expr: "reconcile([withheld(Interval(1, 5)), lost(Interval(10, 20))])",
      naive: "Silent overwrite or NULL",
      result: "Neg(withheld|lost|conflicted, Interval([1.0, 20.0]))",
      trace: "reconcile(...) [note=disjoint_intervals]",
      why: "Disjoint bounds prove two sources contradict each other even though neither revealed an exact scalar.",
    },
  ];

  const presetWrap = document.getElementById("algebra-presets");
  function selectPreset(idx) {
    const p = presets[idx];
    presetWrap.querySelectorAll(".preset-btn").forEach((b, i) => b.classList.toggle("active", i === idx));
    document.getElementById("alg-expr").textContent = p.expr;
    document.getElementById("alg-naive").textContent = p.naive;
    document.getElementById("alg-result").textContent = p.result;
    document.getElementById("alg-trace").textContent = p.trace;
    document.getElementById("alg-why").textContent = p.why;
  }
  presets.forEach((p, idx) => {
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = "preset-btn";
    btn.textContent = p.expr;
    btn.addEventListener("click", () => selectPreset(idx));
    presetWrap.appendChild(btn);
  });
  selectPreset(0);

  // 03: Heartbeat Blind-Spot Simulator
  const hbStates = ["obs", "missed", "blind", "horizon"];
  const hbLabels = { obs: "Known", missed: "CONFIRMED_ABS", blind: "UNOBSERVED", horizon: "UNOBSERVED" };
  const ticks = [
    "obs", "obs", "missed", "obs",
    "obs", "blind", "blind", "blind",
    "obs", "obs", "missed", "obs",
    "obs", "obs", "horizon", "horizon",
  ];
  const hbGrid = document.getElementById("hb-grid");

  function renderHeartbeat() {
    hbGrid.innerHTML = "";
    let naiveAlerts = 0;
    let ntConfirmed = 0;
    let unobserved = 0;

    ticks.forEach((st, i) => {
      if (st !== "obs") naiveAlerts++;
      if (st === "missed") ntConfirmed++;
      if (st === "blind" || st === "horizon") unobserved++;

      const cell = document.createElement("button");
      cell.type = "button";
      cell.className = `hb-tick state-${st}`;
      cell.innerHTML = `t=${i * 10}s<small>${hbLabels[st]}</small>`;
      cell.addEventListener("click", () => {
        const nextIdx = (hbStates.indexOf(ticks[i]) + 1) % hbStates.length;
        ticks[i] = hbStates[nextIdx];
        renderHeartbeat();
      });
      hbGrid.appendChild(cell);
    });

    const fp = naiveAlerts - ntConfirmed;
    document.getElementById("hb-naive").textContent = String(naiveAlerts);
    document.getElementById("hb-naive-fp").textContent = `${fp} false alert${fp === 1 ? "" : "s"}`;
    document.getElementById("hb-nt").textContent = String(ntConfirmed);
    document.getElementById("hb-unobs").textContent = String(unobserved);
  }
  renderHeartbeat();

  // 04: IEEE-754 64-Bit NaN Inspector
  const modDefs = [
    { name: "INAPPLICABLE", bit: 1 },
    { name: "CONFIRMED_ABSENT", bit: 2 },
    { name: "UNOBSERVED", bit: 4 },
    { name: "WITHHELD", bit: 8 },
    { name: "LOST", bit: 16 },
    { name: "CONFLICTED", bit: 32 },
  ];
  let modMask = 8; // WITHHELD default
  const nanMods = document.getElementById("nan-mods");
  const nanTagInput = document.getElementById("nan-tag");

  function updateNan64() {
    let tagVal = BigInt(Math.max(0, Math.min(137438953471, Math.floor(Number(nanTagInput.value) || 0))));
    const mask = modMask || 4;
    const prefix = 0x7FF8000000000000n;
    const magic = 0x4En << 43n;
    const modBits = BigInt(mask) << 37n;
    const packed = prefix | magic | modBits | tagVal;
    const hexStr = "0x" + packed.toString(16).toUpperCase().padStart(16, "0");

    const bf = document.getElementById("nan-bitfield");
    bf.innerHTML = [
      { lbl: "Sign [63]", val: "0", hi: false },
      { lbl: "Exponent [62:52]", val: "0x7FF", hi: false },
      { lbl: "Quiet Bit [51]", val: "1", hi: false },
      { lbl: "Magic [50:43]", val: "0x4E ('N')", hi: true },
      { lbl: "Modality [42:37]", val: `0b${mask.toString(2).padStart(6, "0")}`, hi: true },
      { lbl: "Tag [36:0]", val: tagVal.toString(), hi: true },
    ]
      .map((s) => `<div class="bf-seg ${s.hi ? "hi" : ""}"><span>${s.lbl}</span><strong>${s.val}</strong></div>`)
      .join("");

    const activeNames = modDefs.filter((m) => (mask & m.bit) !== 0).map((m) => m.name);
    document.getElementById("nan-console").textContent =
      `IEEE-754 uint64 : ${hexStr}  (8 bytes in array('d'))\n` +
      `math.isnan(val) : True\n` +
      `modality        : ${activeNames.join(" | ")} (mask=${mask})\n` +
      `tag             : ${tagVal.toString()}`;
  }

  modDefs.forEach((m) => {
    const lbl = document.createElement("label");
    lbl.className = "mod-chk";
    const cb = document.createElement("input");
    cb.type = "checkbox";
    cb.checked = (modMask & m.bit) !== 0;
    cb.addEventListener("change", () => {
      if (cb.checked) {
        modMask |= m.bit;
      } else if ((modMask & ~m.bit) !== 0) {
        modMask &= ~m.bit;
      } else {
        cb.checked = true;
      }
      updateNan64();
    });
    lbl.appendChild(cb);
    lbl.appendChild(document.createTextNode(m.name));
    nanMods.appendChild(lbl);
  });
  nanTagInput.addEventListener("input", updateNan64);
  updateNan64();
})();
