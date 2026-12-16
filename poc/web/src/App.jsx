import { useEffect, useLayoutEffect, useRef, useState } from "react";
import { MEDICINES } from "./medicines.js";

// Design: poc/medscheck-minimal-circle.html
const API_URL = "/api/evaluate";
const MIN_MEDICINES = 2; // interactions need at least two medicines
const MAX_MEDICINES = 15;
const MAX_SUGGESTIONS = 8;
// Pill list to the right of the circle: 8 per column, then a new column.
const PILL_GAP = 5, HALO = 14, ROWS = 8, COL_GAP = 8;

const key = (s) => s.trim().toLowerCase();
const byName = (a, b) => a.localeCompare(b, undefined, { sensitivity: "base" });

function localSearch(text) {
  const t = key(text);
  const starts = MEDICINES.filter((m) => key(m).startsWith(t));
  const contains = MEDICINES.filter((m) => !key(m).startsWith(t) && key(m).includes(t));
  return [...starts, ...contains];
}

// RxTerms names look like "metFORMIN XR (Oral Pill)": drop the form and fix the capitals.
function tidy(s) {
  const base = s.replace(/\s*\([^)]*\)\s*$/, "").toLowerCase();
  return base.replace(/(^|[/\s-])([a-z])/g, (_, p, c) => p + c.toUpperCase());
}

async function nlmSearch(text) {
  const url = "https://clinicaltables.nlm.nih.gov/api/rxterms/v3/search?maxList=20&terms=" + encodeURIComponent(text);
  const res = await fetch(url);
  if (!res.ok) throw new Error(`Lookup failed (${res.status})`);
  const data = await res.json();
  return [...new Set((data[1] || []).map(tidy))];
}

// RxTerms lists only medicines sold in the US now. When it finds nothing, ask RxNav's
// approximate search, which also knows older brand names (Coumadin) and near spellings.
// Only plain names are offered: brand names and ingredients, not "Coumadin Pill".
const RXNAV = "https://rxnav.nlm.nih.gov/REST";
const NAME_TYPES = new Set(["BN", "IN", "MIN", "PIN"]);
const FALLBACK_MIN = 4;
const FALLBACK_NOTE = "Not on the current US list. These close matches from RxNorm may be older or discontinued names.";

async function rxnavSearch(text) {
  const res = await fetch(`${RXNAV}/approximateTerm.json?maxEntries=10&option=1&term=` + encodeURIComponent(text));
  if (!res.ok) throw new Error(`Lookup failed (${res.status})`);
  const data = await res.json();
  const ids = [];
  for (const c of data.approximateGroup?.candidate || []) {
    if (c.source === "RXNORM" && c.name && !ids.includes(c.rxcui)) ids.push(c.rxcui);
  }
  const props = await Promise.all(
    ids.slice(0, 5).map((id) =>
      fetch(`${RXNAV}/rxcui/${encodeURIComponent(id)}/properties.json`)
        .then((r) => (r.ok ? r.json() : null))
        .catch(() => null),
    ),
  );
  const names = props.map((p) => p?.properties).filter((p) => p && NAME_TYPES.has(p.tty));
  return [...new Set(names.map((p) => (p.tty === "BN" ? p.name : tidy(p.name))))];
}

// "A", "A and B", "A, B and C"
const listNames = (names) =>
  names.length < 2 ? names.join("") : `${names.slice(0, -1).join(", ")} and ${names[names.length - 1]}`;

// "20261110" -> "2026-11-10"
const labelDate = (d) => (d && d.length === 8 ? `${d.slice(0, 4)}-${d.slice(4, 6)}-${d.slice(6)}` : d);

// A passage from a third medicine's label, used as evidence about one of the two (D23).
const isThirdLabel = (p) => p.match === "shared risk" && p.about && p.about !== p.label_of;

// Label passages are shown word for word. Titles and links come from our label records.
function Pair({ pair }) {
  return (
    <li>
      <strong>{pair.medicines.join(" + ")}</strong>
      {pair.passages.map((p, i) => (
        <figure key={i}>
          <blockquote>
            <Highlight name={p.text} text={p.term} />
          </blockquote>
          <figcaption>
            {p.title}, {p.section}.{" "}
            {p.match === "class" && <>Names {p.term}, a group that includes {p.mentions}. </>}
            {p.match === "shared risk" && (isThirdLabel(p)
              ? <>This is the label of another medicine, {p.label_of}. It names {p.about} where it states this risk: {p.risk}. It doesn't name {p.mentions}. </>
              : pair.passages.some((q) => isThirdLabel(q) && q.risk === p.risk && q.about === p.mentions)
              ? <>Doesn't name {p.mentions}. A label of another medicine links {p.mentions} to this risk: {p.risk}. </>
              : <>Doesn't name {p.mentions}. The labels of both medicines mention this risk: {p.risk}. </>)}
            <a href={p.url} target="_blank" rel="noreferrer">Source: DailyMed</a>
            {p.updated && <>, label updated {labelDate(p.updated)}</>}
          </figcaption>
        </figure>
      ))}
    </li>
  );
}

// A verified model explanation. Every quote was checked word for word against the label passage
// in code; titles and links come from our label records.
function Finding({ f }) {
  return (
    <li>
      <strong>{f.medicines.join(" + ")}</strong>
      <p>{f.explanation}</p>
      {f.severity && <p className="note">The label itself uses the word "{f.severity}".</p>}
      {f.evidence.map((e, i) => (
        <figure key={i}>
          <blockquote>{e.quote}</blockquote>
          <figcaption>
            {e.title}, {e.section}. <a href={e.url} target="_blank" rel="noreferrer">Source: DailyMed</a>
            {e.updated && <>, label updated {labelDate(e.updated)}</>}
          </figcaption>
        </figure>
      ))}
      {f.questions.length > 0 && (
        <>
          <p className="q-title">Questions to ask your doctor or pharmacist</p>
          <ul>
            {f.questions.map((q, i) => (
              <li key={i}>{q}</li>
            ))}
          </ul>
        </>
      )}
    </li>
  );
}

// All wording outside Finding is fixed in code. Ingredient links come from our RxNorm IDs.
function Results({ data }) {
  const checked = data.medicines.filter((m) => m.found);
  const withText = data.interactions.filter((p) => p.passages.length);
  const without = data.interactions.filter((p) => !p.passages.length);
  const ex = data.explanations || [];
  const findings = ex.filter((e) => e.status === "finding");
  const unable = ex.filter((e) => e.status === "unable");
  const noRisk = ex.filter((e) => e.status === "no_risk_described");
  const pairNames = (list) => listNames(list.map((e) => e.medicines.join(" + ")));
  return (
    <>
      {data.duplicates.length > 0 ? (
        <>
          <h2>Same ingredient in more than one medicine</h2>
          <ul>
            {data.duplicates.map((d) => (
              <li key={d.ingredient.rxcui}>
                <strong>{listNames(d.medicines)}</strong> {d.medicines.length > 2 ? "all" : "both"} contain <strong>{d.ingredient.name}</strong>. Taking them
                together can mean taking more {d.ingredient.name} than intended. Check with a doctor or pharmacist.{" "}
                <a href={d.source_url} target="_blank" rel="noreferrer">Source: RxNorm</a>
              </li>
            ))}
          </ul>
        </>
      ) : (
        checked.length > 0 && <p>No shared ingredients were found in the medicines we could check.</p>
      )}

      {data.not_checked.length > 0 && (
        <p className="not-checked">
          <strong>Not checked:</strong> {listNames(data.not_checked)}. We couldn't find{" "}
          {data.not_checked.length > 1 ? "these" : "this"} in RxNorm, the US medicine list. Ask a pharmacist about{" "}
          {data.not_checked.length > 1 ? "them" : "it"}.
        </p>
      )}

      {findings.length > 0 && (
        <>
          <h2>What the drug labels warn about</h2>
          <p className="note">
            Written by an AI model from the label passages only. Every quote below was checked word for word against the
            label. No clinician has reviewed these explanations.
          </p>
          <ul className="pairs">
            {findings.map((f) => (
              <Finding key={f.medicines.join("+")} f={f} />
            ))}
          </ul>
        </>
      )}

      {unable.length > 0 && (
        <p className="not-checked">
          <strong>Unable to find the answer:</strong> {pairNames(unable)}. We couldn't produce an explanation backed by
          the label text. Ask a pharmacist about {unable.length > 1 ? "these pairs" : "this pair"}.
        </p>
      )}

      {noRisk.length > 0 && (
        <p className="not-checked">
          <strong>No risk described:</strong> {pairNames(noRisk)}. The labels mention{" "}
          {noRisk.length > 1 ? "these medicines" : "both medicines"} but don't describe a risk of taking them together.
          That doesn't rule out an interaction.
        </p>
      )}

      {data.explanations_error && <p className="not-checked">{data.explanations_error}</p>}

      {withText.length > 0 && (
        <details open={!data.explanations}>
          <summary>All label passages we found</summary>
          <p className="note">
            These passages from official US drug labels mention both medicines, or a serious risk that both labels
            mention. They are shown as written. A mention is not always a warning. Ask a doctor or pharmacist what they mean for you.
          </p>
          <ul className="pairs">
            {withText.map((p) => (
              <Pair key={p.medicines.join("+")} pair={p} />
            ))}
          </ul>
        </details>
      )}

      {without.length > 0 && (
        <p className="not-checked">
          <strong>No label text found:</strong> {listNames(without.map((p) => p.medicines.join(" + ")))}. The labels we
          checked don't mention {without.length > 1 ? "these pairs" : "this pair"} together. That doesn't rule out an
          interaction.
        </p>
      )}

      {checked.length > 0 && (
        <>
          <h2>Ingredients we checked</h2>
          <ul>
            {checked.map((m) => (
              <li key={m.name}>
                {m.name}: {m.ingredients.map((i) => i.name).join(", ")}
              </li>
            ))}
          </ul>
        </>
      )}

      <p className="scope">
        This prototype checks for shared ingredients, finds US drug label text about each pair, and explains it with an
        AI model that may use only that text.
      </p>
    </>
  );
}

function Highlight({ name, text }) {
  const t = text.trim();
  const i = key(name).indexOf(key(t));
  if (i < 0) return name;
  return (
    <>
      {name.slice(0, i)}
      <mark>{name.slice(i, i + t.length)}</mark>
      {name.slice(i + t.length)}
    </>
  );
}

// Positions are measured from the DOM, so they are set directly on the elements.
function layoutOrbit({ form, orbit, stage, orbWrap, pills }, pillEls, names) {
  const avail = orbit.clientWidth || 360;
  const D = Math.round(Math.max(190, Math.min(240, avail * 0.6)));
  const left = avail / 2 + D / 2 + 14; // left edge of the first column
  stage.style.setProperty("--D", D + "px");
  form.style.setProperty("--D", D + "px"); // the Evaluate button matches the circle

  const els = names.map((n) => pillEls.get(n));
  const h = els.length ? els[0].offsetHeight : 26;
  const colW = [];
  els.forEach((el, i) => {
    const c = Math.floor(i / ROWS);
    colW[c] = Math.max(colW[c] || 0, el.offsetWidth);
  });
  const colX = [];
  let x = 0;
  colW.forEach((w, c) => {
    colX[c] = x;
    x += w + COL_GAP;
  });
  const listW = Math.max(0, x - COL_GAP);

  // Shrink the list only if it would run past the right edge of the screen.
  const roomRight = document.documentElement.clientWidth - (orbit.getBoundingClientRect().left + left) - 10;
  const k = listW ? Math.max(0.5, Math.min(1, roomRight / listW)) : 1;
  pills.style.left = left + "px";
  pills.style.top = HALO + "px";
  pills.style.transform = `scale(${k})`;
  els.forEach((el, i) => {
    el.style.left = colX[Math.floor(i / ROWS)] + "px";
    el.style.top = (i % ROWS) * (h + PILL_GAP) + h / 2 + "px";
  });

  const rows = Math.min(els.length, ROWS);
  const listH = rows ? (rows * h + (rows - 1) * PILL_GAP) * k : 0;
  const H = Math.max(D + 2 * HALO, HALO + listH + 2);
  stage.style.height = H + "px";
  orbit.style.height = H + "px";
  orbWrap.style.left = avail / 2 - D / 2 + "px";
  orbWrap.style.top = HALO + "px";
}

export default function App() {
  const [selected, setSelected] = useState([]); // names, in the order added
  const [query, setQuery] = useState("");
  const [options, setOptions] = useState([]);
  const [active, setActive] = useState(-1);
  const [note, setNote] = useState("");
  const [useNlm, setUseNlm] = useState(true); // the "RxNorm" switch
  const [blink, setBlink] = useState(false);
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState(null); // {error?: string, data?: object}

  const form = useRef(null);
  const orbit = useRef(null);
  const stage = useRef(null);
  const orbWrap = useRef(null);
  const pills = useRef(null);
  const input = useRef(null);
  const suggestList = useRef(null);
  const pillEls = useRef(new Map());
  const seq = useRef(0); // guards against out-of-order async responses
  const blinkTimer = useRef(null);

  const full = selected.length >= MAX_MEDICINES;
  const tooFew = selected.length < MIN_MEDICINES;

  useLayoutEffect(() => {
    const els = { form: form.current, orbit: orbit.current, stage: stage.current, orbWrap: orbWrap.current, pills: pills.current };
    const layout = () => layoutOrbit(els, pillEls.current, [...selected].sort(byName));
    layout();
    window.addEventListener("resize", layout);
    return () => window.removeEventListener("resize", layout);
  }, [selected]);

  useEffect(() => {
    suggestList.current.children[active]?.scrollIntoView({ block: "nearest" });
  }, [active]);

  function closeSuggest() {
    seq.current++;
    setOptions([]);
    setActive(-1);
    setNote("");
  }

  async function search(value, nlm) {
    const text = value.trim();
    if (text.length < (nlm ? 3 : 1)) return closeSuggest();
    const mine = ++seq.current;
    let found;
    let fallback = false;
    try {
      found = nlm ? await nlmSearch(text) : localSearch(text);
      if (nlm && !found.length && text.length >= FALLBACK_MIN && mine === seq.current) {
        found = await rxnavSearch(text);
        fallback = found.length > 0;
      }
    } catch {
      if (mine !== seq.current) return;
      setOptions([]);
      setActive(-1);
      setNote("Could not look up medicines. Check your connection.");
      return;
    }
    if (mine !== seq.current) return; // a newer keystroke superseded this one
    const next = found.slice(0, MAX_SUGGESTIONS);
    setOptions(next);
    setActive(next.length ? 0 : -1);
    setNote(next.length ? (fallback ? FALLBACK_NOTE : "") : "No matching medicine found. Check the spelling.");
  }

  function changeList(next) {
    setSelected(next);
    setResult(null); // an earlier response no longer matches the list
  }

  function addMedicine(name) {
    if (!full && !selected.some((n) => key(n) === key(name))) changeList([...selected, name]);
    setQuery("");
    closeSuggest();
    input.current.focus();
  }

  function removeMedicine(name) {
    changeList(selected.filter((n) => n !== name));
    // The input may still be disabled (list was full), so focus after the update.
    setTimeout(() => input.current.focus());
  }

  // With too few medicines, touching the button blinks the text in the circle.
  function nudgeAdd() {
    if (!tooFew) return;
    setBlink(false);
    requestAnimationFrame(() => setBlink(true));
    clearTimeout(blinkTimer.current);
    blinkTimer.current = setTimeout(() => setBlink(false), 2000);
  }

  function onKeyDown(e) {
    if (e.key === "ArrowDown" || e.key === "ArrowUp") {
      if (!options.length) return;
      e.preventDefault();
      setActive((active + (e.key === "ArrowDown" ? 1 : -1) + options.length) % options.length);
    } else if (e.key === "Enter") {
      e.preventDefault(); // Enter never submits the form from the search box
      if (active >= 0) addMedicine(options[active]);
    } else if (e.key === "Escape") {
      closeSuggest();
    } else if (e.key === "Backspace" && !query && selected.length) {
      changeList(selected.slice(0, -1));
    }
  }

  async function evaluate(e) {
    e.preventDefault();
    if (tooFew) return nudgeAdd();
    setBusy(true);
    setResult(null);
    try {
      const res = await fetch(API_URL, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ medicines: [...selected].sort(byName).map((name) => ({ name })) }),
      });
      if (!res.ok) {
        const body = await res.json().catch(() => ({}));
        throw new Error(typeof body.detail === "string" ? body.detail : `Request failed (${res.status}).`);
      }
      setResult({ data: await res.json() });
    } catch (err) {
      setResult({ error: err instanceof TypeError ? "Could not reach the API." : err.message });
    } finally {
      setBusy(false);
    }
  }

  const open = options.length > 0 || !!note;

  return (
    <div className="wrap">
      <header>
        <div className="brand">Meds<span>Check</span></div>
        <span className="tag">Prototype</span>
      </header>

      <main>
        <h1>Check your medicines.</h1>

        <form ref={form} onSubmit={evaluate}>
          <div className="orbit" ref={orbit}>
            <div className="stage" ref={stage}>
              <div className="pills" ref={pills}>
                {selected.map((name) => (
                  <span
                    key={name}
                    className="pill"
                    title={name}
                    tabIndex={0}
                    ref={(el) => (el ? pillEls.current.set(name, el) : pillEls.current.delete(name))}
                  >
                    <span className="pill-text">{name}</span>
                    <button type="button" aria-label={`Remove ${name}`} onClick={() => removeMedicine(name)}>×</button>
                  </span>
                ))}
              </div>
              <div className="orb-wrap" ref={orbWrap}>
                <svg className="ring" viewBox="0 0 100 100" aria-hidden="true">
                  <circle className="ring-track" cx="50" cy="50" r="49" />
                  <circle
                    className="ring-fill"
                    cx="50"
                    cy="50"
                    r="49"
                    pathLength="100"
                    style={{ strokeDashoffset: 100 - (selected.length / MAX_MEDICINES) * 100 }}
                  />
                </svg>
                <div className="orb">
                  <div className="field">
                    <input
                      id="q"
                      ref={input}
                      type="text"
                      role="combobox"
                      aria-expanded={open}
                      aria-controls="suggest"
                      aria-autocomplete="list"
                      aria-activedescendant={active >= 0 ? `opt${active}` : undefined}
                      aria-label="Add your medicine"
                      placeholder={full ? "Limit reached. Remove one." : "Add your medicine"}
                      autoComplete="off"
                      spellCheck="false"
                      className={blink ? "blink" : ""}
                      disabled={full}
                      value={query}
                      onChange={(e) => {
                        setQuery(e.target.value);
                        search(e.target.value, useNlm);
                      }}
                      onFocus={() => query.trim() && search(query, useNlm)}
                      onBlur={closeSuggest}
                      onKeyDown={onKeyDown}
                    />
                    <ul id="suggest" role="listbox" ref={suggestList} style={{ display: open ? "block" : "none" }}>
                      {options.map((name, i) => (
                        <li
                          key={name}
                          id={`opt${i}`}
                          role="option"
                          aria-selected={i === active}
                          // mousedown so it fires before the input loses focus
                          onMouseDown={(e) => {
                            e.preventDefault();
                            addMedicine(name);
                          }}
                        >
                          <Highlight name={name} text={query} />
                        </li>
                      ))}
                      {note && <li className="note">{note}</li>}
                    </ul>
                  </div>
                  <div className="meta">
                    <span id="count" title="Medicines added">{selected.length}/{MAX_MEDICINES}</span>
                    {selected.length >= 2 && (
                      <button
                        type="button"
                        className="clear"
                        onClick={() => {
                          changeList([]);
                          setTimeout(() => input.current.focus());
                        }}
                      >
                        Clear all
                      </button>
                    )}
                  </div>
                </div>
              </div>
            </div>
          </div>
          <div className="sr" aria-live="polite">{selected.length} of {MAX_MEDICINES} medicines added</div>

          <div className="gap" />
          {/* aria-disabled, not disabled, so a hover, focus or tap can still nudge the user */}
          <button type="submit" className="go" disabled={busy} aria-disabled={tooFew} onPointerEnter={nudgeAdd} onFocus={nudgeAdd}>
            <span className="l">Evaluate</span>
            <span className="r">interactions</span>
          </button>

          <section className="sources" aria-labelledby="sources-title">
            <h2 id="sources-title">Sources</h2>
            <label className="toggle">
              <input
                type="checkbox"
                role="switch"
                checked={useNlm}
                onChange={(e) => {
                  setUseNlm(e.target.checked);
                  if (query.trim()) search(query, e.target.checked);
                  else closeSuggest();
                }}
              />
              <span className="track" aria-hidden="true" />
              <span className="toggle-text">
                <strong>RxNorm</strong>
                <small>
                  {useNlm
                    ? "Medicine suggestions come from the US National Library of Medicine. What you type (3+ letters) is sent to their RxTerms and RxNav services."
                    : "Using the built-in list of common medicines. Nothing you type is sent for suggestions."}
                </small>
              </span>
            </label>
          </section>
        </form>

        {(busy || result) && (
          <div id="results" className={result?.error ? "error" : ""} role="status" aria-live="polite">
            {busy && <p>Evaluating…</p>}
            {result?.error && <p>Unable to evaluate. {result.error}</p>}
            {result?.data && <Results data={result.data} />}
          </div>
        )}
      </main>

      <footer>
        <p><strong>Disclaimer</strong></p>
        <p>Medicine names alone may not be enough: strength, formulation, age and medical conditions can change the assessment.</p>
        <p>General information only, not a substitute for professional medical advice. Always ask a doctor or pharmacist.</p>
        <p>Your medicine list is not stored.</p>
        <p>
          Uses US drug information. This product uses publicly available data from the U.S. National Library of Medicine
          (NLM), National Institutes of Health, Department of Health and Human Services; NLM is not responsible for the
          product and does not endorse or recommend this or any other product. Drug label and drug class data provided by
          the U.S. Food and Drug Administration. The FDA has not reviewed or endorsed this product.
        </p>
      </footer>
    </div>
  );
}
