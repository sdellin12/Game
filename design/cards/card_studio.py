"""Local Card Creator & ComfyUI Studio for The Crucible (v3).

Runs a lightweight local web server (Python stdlib only) that lets you create
or edit custom cards in fixtures.json, trigger local ComfyUI art generation,
import PNGs into design/cards/art/, run render.py, and interactively pan/zoom/
flip artwork in real time across Standard + Full-Art SVGs.
"""
import argparse
import http.server
import json
import re
import socketserver
import subprocess
import sys
import threading
import urllib.parse
import uuid
import webbrowser
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import batch_art  # noqa: E402

HTML_PAGE = r"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width,initial-scale=1" />
  <title>The Crucible — Local Card Studio</title>
  <style>
    * { box-sizing: border-box; }
    body { margin: 0; font-family: 'Segoe UI', system-ui, sans-serif; background: #0b1118; color: #e2e8f0; }
    header { padding: 14px 24px; background: #101926; border-bottom: 1px solid #243447; display: flex; flex-wrap: wrap; gap: 12px; justify-content: space-between; align-items: center; }
    h1 { margin: 0; font-size: 18px; color: #fff4d8; }
    .sub { font-size: 12px; color: #94a3b8; }
    main { max-width: 1320px; margin: 0 auto; padding: 20px; display: grid; grid-template-columns: 430px 1fr; gap: 24px; align-items: start; }
    @media (max-width: 960px) { main { grid-template-columns: 1fr; } }
    .panel { background: #111c2b; border: 1px solid #243447; border-radius: 12px; padding: 16px; }
    .grid2 { display: grid; grid-template-columns: 1fr 1fr; gap: 10px; }
    .grid3 { display: grid; grid-template-columns: 1fr 1fr 1fr; gap: 8px; }
    label { display: block; font-size: 11px; color: #94a3b8; margin: 10px 0 4px; text-transform: uppercase; letter-spacing: .5px; }
    input, select, textarea { width: 100%; padding: 8px 10px; border-radius: 8px; border: 1px solid #334155; background: #09101a; color: #f8fafc; font: inherit; font-size: 13px; }
    input[type="range"] { padding: 0; accent-color: #38bdf8; cursor: pointer; }
    textarea { resize: vertical; }
    .btns { display: grid; grid-template-columns: 1fr 1fr; gap: 10px; margin-top: 14px; }
    button { cursor: pointer; border: 0; border-radius: 8px; padding: 9px 12px; font-weight: 700; font-size: 13px; }
    .btn-accent { background: #059669; color: #fff; }
    .btn-accent:hover { background: #047857; }
    .btn-sec { background: #1e293b; color: #e2e8f0; border: 1px solid #334155; }
    .btn-sec:hover { background: #334155; }
    .btn-active { background: #2563eb; color: #fff; border: 1px solid #60a5fa; }
    button:disabled { opacity: 0.5; cursor: wait; }
    .status { margin-top: 12px; padding: 10px; border-radius: 8px; background: #09101a; border: 1px solid #243447; font-size: 12px; color: #cbd5e1; min-height: 38px; }
    .pair { display: grid; grid-template-columns: 1fr 1fr; gap: 20px; }
    @media (max-width: 680px) { .pair { grid-template-columns: 1fr; } }
    figure { margin: 0; }
    figcaption { font-size: 11px; text-transform: uppercase; letter-spacing: 1.5px; color: #d6b86b; margin-bottom: 8px; font-weight: 700; display: flex; justify-content: space-between; }
    .svg-host { width: 100%; border-radius: 16px; overflow: hidden; box-shadow: 0 14px 35px rgba(0,0,0,0.55); background: #132f3c; cursor: grab; touch-action: none; }
    .svg-host:active { cursor: grabbing; }
    .svg-host svg { display: block; width: 100%; height: auto; }
    .status { white-space: pre-wrap; overflow-wrap: anywhere; }
  </style>
</head>
<body>
  <header>
    <div>
      <h1>The Crucible — Local Card Studio</h1>
      <div class="sub">Drag or scroll directly on cards to pan/zoom art in real time • Auto-syncs to fixtures.json &amp; SVGs</div>
    </div>
    <div style="display:flex;gap:8px;align-items:center;">
      <label style="margin:0;">ComfyUI URL</label>
      <input id="serverUrl" value="http://127.0.0.1:8188" style="width:185px;" />
      <button id="btnBatch" class="btn-sec">Batch Missing Art (Selected Style)</button>
    </div>
  </header>

  <main>
    <section class="panel">
      <label style="margin-top:0;">Load Existing Card or Start New</label>
      <div style="display:flex;gap:8px;">
        <select id="cardSelect"></select>
        <button id="btnNew" class="btn-sec" style="white-space:nowrap;">+ New</button>
      </div>

      <div class="grid2">
        <div>
          <label>Card ID (slug)</label>
          <input id="fId" placeholder="spark-hound" />
        </div>
        <div>
          <label>Color Spark</label>
          <select id="fColor">
            <option>Generic</option><option>Red</option><option>Orange</option><option>White</option>
            <option>Green</option><option>Gold</option><option>Blue</option><option>Purple</option>
            <option>Black</option><option>Silver</option><option>Teal</option>
          </select>
        </div>
      </div>

      <label>Card Name</label>
      <input id="fName" placeholder="Clockwork Pup" />

      <div class="grid2">
        <div>
          <label>Card Type / Role</label>
          <input id="fType" value="Creature" />
        </div>
        <div>
          <label>Traits (comma-separated, 0–2)</label>
          <input id="fTraits" placeholder="Construct, Guardian" />
        </div>
      </div>

      <div class="grid2">
        <div>
          <label>Access Label</label>
          <select id="fAccessLabel">
            <option>PLAY</option><option>SUMMON</option><option>COMBINE</option><option>ACCESS</option>
          </select>
        </div>
        <div>
          <label>Cost / Access</label>
          <input id="fAccess" value="2" />
        </div>
      </div>

      <div class="grid2">
        <div>
          <label>Attack (blank if non-creature)</label>
          <input id="fAtk" value="2" />
        </div>
        <div>
          <label>Health (blank if non-creature)</label>
          <input id="fHp" value="3" />
        </div>
      </div>

      <label>Ability / Rules Text</label>
      <textarea id="fAbility" rows="2" placeholder="Optional ability text (leave blank for ability-free creature)"></textarea>

      <label>Optional Flavor Text</label>
      <input id="fFlavor" placeholder="Small paws. Big courage." />

      <div class="grid2">
        <div>
          <label>Art Style Preset</label>
          <select id="fStyle"></select>
        </div>
        <div>
          <label>Checkpoint Override</label>
          <select id="fCheckpoint"><option value="">Preset Default</option></select>
        </div>
      </div>

      <label>Visual Art Description (sent to ComfyUI)</label>
      <textarea id="fArt" rows="2" placeholder="Mechanical brass-and-steel puppy with a large wind-up key on its back"></textarea>

      <!-- Real-Time Interactive Art Framing -->
      <div style="margin-top:10px;padding:10px;border-radius:10px;background:#09101a;border:1px solid #243447;">
        <div style="display:flex;justify-content:space-between;align-items:center;">
          <span style="font-size:11px;font-weight:700;color:#d6b86b;text-transform:uppercase;letter-spacing:.6px;">Live Art Framing (Drag / Wheel on Card)</span>
          <div style="display:flex;gap:6px;">
            <button id="btnFlipX" type="button" class="btn-sec" style="padding:3px 8px;font-size:11px;">Flip H</button>
            <button id="btnResetFrame" type="button" class="btn-sec" style="padding:3px 8px;font-size:11px;">Reset</button>
          </div>
        </div>
        <div class="grid3" style="margin-top:6px;">
          <div>
            <label style="margin-top:4px;">Pan X (<span id="lblFocusX">50</span>%)</label>
            <input id="fFocusX" type="range" min="0" max="100" value="50" />
          </div>
          <div>
            <label style="margin-top:4px;">Pan Y (<span id="lblFocusY">0</span>%)</label>
            <input id="fFocusY" type="range" min="0" max="100" value="0" />
          </div>
          <div>
            <label style="margin-top:4px;">Zoom (<span id="lblZoom">1.00</span>x)</label>
            <input id="fZoom" type="range" min="1.0" max="2.5" step="0.05" value="1.0" />
          </div>
        </div>
      </div>

      <div class="grid2">
        <div>
          <label>Seed (blank = random)</label>
          <input id="fSeed" type="number" placeholder="Random" />
        </div>
        <div></div>
      </div>

      <div class="btns">
        <button id="btnSaveOnly" class="btn-sec">Save &amp; Render SVG</button>
        <button id="btnPrompt" class="btn-sec">Review Art Prompt</button>
        <button id="btnGenerate" class="btn-accent">Generate Art &amp; Save</button>
      </div>
      <div style="margin-top:8px;">
        <button id="btnDelete" class="btn-sec" style="width:100%;border-color:#7f1d1d;color:#fca5a5;">Delete Selected Card</button>
      </div>
      <div id="statusBox" class="status">Ready. Edit a card or click "+ New" to create a custom card.</div>
    </section>

    <section class="panel">
      <div class="pair">
        <figure>
          <figcaption><span>Standard</span><span style="color:#64748b;font-weight:400;">Drag to pan • Scroll to zoom</span></figcaption>
          <div id="svgStd" class="svg-host"></div>
        </figure>
        <figure>
          <figcaption><span>Full-Art</span><span style="color:#64748b;font-weight:400;">Drag to pan • Scroll to zoom</span></figcaption>
          <div id="svgFull" class="svg-host"></div>
        </figure>
      </div>
    </section>
  </main>

  <script>
    const MAX_ZOOM = 2.5;
    let DATA = { cards: [], styles: {} };
    let flipX = false;
    let loadedAbilityText = '';

    function ensureSelectOption(sel, value) {
      if (!value) return;
      const exists = Array.from(sel.options).some(opt => opt.value === value);
      if (!exists) {
        const opt = document.createElement('option');
        opt.value = value;
        opt.textContent = `${value} (unresolved)`;
        sel.appendChild(opt);
      }
    }

    function setStatus(msg) {
      document.getElementById('statusBox').textContent = msg;
    }

    function applyLiveArtTransform() {
      const fx = Number(document.getElementById('fFocusX').value) / 100;
      const fy = Number(document.getElementById('fFocusY').value) / 100;
      const zm = Number(document.getElementById('fZoom').value);
      document.getElementById('lblFocusX').textContent = Math.round(fx * 100);
      document.getElementById('lblFocusY').textContent = Math.round(fy * 100);
      document.getElementById('lblZoom').textContent = zm.toFixed(2);
      document.getElementById('btnFlipX').className = flipX ? 'btn-active' : 'btn-sec';

      ['svgStd', 'svgFull'].forEach(hostId => {
        const host = document.getElementById(hostId);
        const svg = host.querySelector('svg');
        if (!svg) return;
        const img = svg.querySelector('#artwork-image');
        if (!img) return;
        // Both Standard and Full-Art place #artwork-image in 750x1050 space (Standard applies parent transform).
        const imgW = 750 * zm;
        const imgH = 1050 * zm;
        const ix = -(imgW - 750) * fx;
        const iy = -(imgH - 1050) * fy;
        img.setAttribute('x', ix.toFixed(2));
        img.setAttribute('y', iy.toFixed(2));
        img.setAttribute('width', imgW.toFixed(2));
        img.setAttribute('height', imgH.toFixed(2));
        if (flipX) {
          img.setAttribute('transform', `translate(${(2 * ix + imgW).toFixed(2)} 0) scale(-1 1)`);
        } else {
          img.removeAttribute('transform');
        }
      });
    }

    async function refreshImages(id) {
      if (!id) return;
      const t = Date.now();
      const [stdTxt, fullTxt] = await Promise.all([
        fetch(`/output/${id}-standard.svg?t=${t}`).then(r => r.ok ? r.text() : ''),
        fetch(`/output/${id}-full-art.svg?t=${t}`).then(r => r.ok ? r.text() : '')
      ]);
      document.getElementById('svgStd').innerHTML = stdTxt;
      document.getElementById('svgFull').innerHTML = fullTxt;
      applyLiveArtTransform();
    }

    function fillForm(card) {
      document.getElementById('fId').value = card.id || '';
      document.getElementById('fColor').value = card.color || 'Generic';
      document.getElementById('fName').value = card.name || '';
      document.getElementById('fType').value = card.type || 'Creature';
      document.getElementById('fTraits').value = (card.traits || []).join(', ');
      document.getElementById('fAccessLabel').value = card.access_label || 'PLAY';
      document.getElementById('fAccess').value = card.access || '2';
      document.getElementById('fAtk').value = card.attack !== undefined ? card.attack : '';
      document.getElementById('fHp').value = card.health !== undefined ? card.health : '';
      const ab = (card.abilities && card.abilities[0]) ? card.abilities[0].text : '';
      loadedAbilityText = ab;
      document.getElementById('fAbility').value = ab;
      document.getElementById('fFlavor').value = card.flavor || '';
      const stSel = document.getElementById('fStyle');
      const styleVal = card.art_style || DATA.default_style || 'saturday_cartoon';
      ensureSelectOption(stSel, styleVal);
      stSel.value = styleVal;
      const ckSel = document.getElementById('fCheckpoint');
      const ckVal = card.art_checkpoint || '';
      ensureSelectOption(ckSel, ckVal);
      ckSel.value = ckVal;
      document.getElementById('fArt').value = card.art || '';
      document.getElementById('fFocusX').value = Math.round((card.art_focus_x !== undefined ? card.art_focus_x : 0.5) * 100);
      document.getElementById('fFocusY').value = Math.round((card.art_focus_y !== undefined ? card.art_focus_y : 0.0) * 100);
      document.getElementById('fZoom').value = card.art_zoom !== undefined ? card.art_zoom : 1.0;
      flipX = Boolean(card.art_flip_x);
      refreshImages(card.id);
    }

    function readForm() {
      const name = document.getElementById('fName').value.trim() || 'New Card';
      let id = document.getElementById('fId').value.trim().toLowerCase().replace(/[^a-z0-9-]+/g, '-').replace(/^-|-$/g, '');
      if (!id) id = name.toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, '') || 'custom-card';
      document.getElementById('fId').value = id;

      const traits = document.getElementById('fTraits').value.split(',').map(s => s.trim()).filter(Boolean).slice(0, 2);
      const abilityText = document.getElementById('fAbility').value.trim();
      const existing = DATA.cards.find(c => c.id === id) || {};
      let abilities;
      if (existing.abilities && abilityText === loadedAbilityText) {
        abilities = existing.abilities;
      } else if (abilityText) {
        if (existing.abilities && existing.abilities.length > 0) {
          abilities = [{ ...existing.abilities[0], text: abilityText }, ...existing.abilities.slice(1)];
        } else {
          abilities = [{ text: abilityText }];
        }
      } else {
        abilities = existing.abilities ? existing.abilities.slice(1) : [];
      }

      const card = {
        ...existing,
        id,
        name,
        color: document.getElementById('fColor').value,
        type: document.getElementById('fType').value.trim() || 'Creature',
        access_label: document.getElementById('fAccessLabel').value,
        access: document.getElementById('fAccess').value.trim() || '0',
        traits,
        abilities,
        art_style: document.getElementById('fStyle').value,
        ...(document.getElementById('fCheckpoint').value ? { art_checkpoint: document.getElementById('fCheckpoint').value } : {}),
        art: document.getElementById('fArt').value.trim(),
        art_focus_x: Number(document.getElementById('fFocusX').value) / 100,
        art_focus_y: Number(document.getElementById('fFocusY').value) / 100,
        art_zoom: Number(document.getElementById('fZoom').value),
        art_flip_x: flipX
      };
      if (!document.getElementById('fCheckpoint').value) delete card.art_checkpoint;

      const atk = document.getElementById('fAtk').value.trim();
      const hp = document.getElementById('fHp').value.trim();
      if (atk !== '' && hp !== '') {
        card.attack = atk;
        card.health = hp;
      } else {
        delete card.attack;
        delete card.health;
      }
      const flavor = document.getElementById('fFlavor').value.trim();
      if (flavor) card.flavor = flavor; else delete card.flavor;
      return card;
    }

    async function loadCheckpoints() {
      const srv = encodeURIComponent(document.getElementById('serverUrl').value.trim());
      try {
        const res = await fetch(`/api/checkpoints?server=${srv}`);
        const data = await res.json();
        const ckSel = document.getElementById('fCheckpoint');
        const prev = ckSel.value;
        ckSel.innerHTML = '<option value="">Preset Default</option>' +
          (data.checkpoints || []).map(c => `<option value="${c}">${c}</option>`).join('');
        ensureSelectOption(ckSel, prev);
        ckSel.value = prev;
      } catch (_) {}
    }

    async function loadState(selectId) {
      const res = await fetch('/api/state');
      DATA = await res.json();
      const sel = document.getElementById('cardSelect');
      sel.innerHTML = DATA.cards.map(c => `<option value="${c.id}">${c.name} (${c.id})</option>`).join('');
      const stSel = document.getElementById('fStyle');
      stSel.innerHTML = Object.entries(DATA.styles).map(([k, v]) => `<option value="${k}">${v.label}</option>`).join('');
      await loadCheckpoints();
      const targetId = selectId || (DATA.cards[0] && DATA.cards[0].id);
      if (targetId) {
        sel.value = targetId;
        const found = DATA.cards.find(c => c.id === targetId);
        if (found) fillForm(found);
      }
    }

    async function postJson(url, payload) {
      const res = await fetch(url, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload)
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.error || 'Request failed');
      return data;
    }

    // Direct drag-to-pan and wheel-to-zoom on both card previews
    ['svgStd', 'svgFull'].forEach(hostId => {
      const el = document.getElementById(hostId);
      let dragging = false, startX = 0, startY = 0, origFX = 50, origFY = 0;

      el.addEventListener('pointerdown', e => {
        dragging = true;
        startX = e.clientX;
        startY = e.clientY;
        origFX = Number(document.getElementById('fFocusX').value);
        origFY = Number(document.getElementById('fFocusY').value);
        el.setPointerCapture(e.pointerId);
      });
      el.addEventListener('pointermove', e => {
        if (!dragging) return;
        const dx = (e.clientX - startX) * -0.45;
        const dy = (e.clientY - startY) * -0.45;
        document.getElementById('fFocusX').value = Math.max(0, Math.min(100, Math.round(origFX + dx)));
        document.getElementById('fFocusY').value = Math.max(0, Math.min(100, Math.round(origFY + dy)));
        applyLiveArtTransform();
      });
      el.addEventListener('pointerup', () => { dragging = false; });
      el.addEventListener('wheel', e => {
        e.preventDefault();
        const zEl = document.getElementById('fZoom');
        const next = Math.max(1.0, Math.min(MAX_ZOOM, Number(zEl.value) + (e.deltaY < 0 ? 0.05 : -0.05)));
        zEl.value = next.toFixed(2);
        applyLiveArtTransform();
      }, { passive: false });
    });

    document.getElementById('serverUrl').addEventListener('change', loadCheckpoints);
    ['fFocusX', 'fFocusY', 'fZoom'].forEach(id => {
      document.getElementById(id).addEventListener('input', applyLiveArtTransform);
    });
    document.getElementById('btnFlipX').addEventListener('click', () => {
      flipX = !flipX;
      applyLiveArtTransform();
    });
    document.getElementById('btnResetFrame').addEventListener('click', () => {
      document.getElementById('fFocusX').value = 50;
      document.getElementById('fFocusY').value = 0;
      document.getElementById('fZoom').value = 1.0;
      flipX = false;
      applyLiveArtTransform();
    });

    document.getElementById('cardSelect').addEventListener('change', e => {
      const found = DATA.cards.find(c => c.id === e.target.value);
      if (found) fillForm(found);
    });

    document.getElementById('btnNew').addEventListener('click', () => {
      fillForm({ id: '', name: '', color: 'Gold', type: 'Creature', access_label: 'PLAY', access: '2', attack: '2', health: '3', traits: [], abilities: [], art: '' });
      setStatus('Editing a brand-new custom card. Fill in the fields and click "Generate Art & Save".');
    });

    document.getElementById('btnSaveOnly').addEventListener('click', async () => {
      const card = readForm();
      setStatus('Saving to fixtures.json and rendering SVGs...');
      try {
        await postJson('/api/save', { card });
        await loadState(card.id);
        setStatus(`Saved "${card.name}" and updated Standard + Full-Art SVGs.`);
      } catch (err) { setStatus('Error: ' + err.message); }
    });

    document.getElementById('btnPrompt').addEventListener('click', async () => {
      const seedVal = document.getElementById('fSeed').value.trim();
      try {
        const plan = await postJson('/api/art-plan', {card: readForm(), seed: seedVal ? Number(seedVal) : null});
        setStatus(JSON.stringify(plan, null, 2));
      } catch (err) { setStatus('Error: ' + err.message); }
    });

    document.getElementById('btnGenerate').addEventListener('click', async () => {
      const card = readForm();
      const seedVal = document.getElementById('fSeed').value.trim();
      const btn = document.getElementById('btnGenerate');
      const started = performance.now();
      btn.disabled = true;
      setStatus(`Sending "${card.name}" to ComfyUI... timing this run.`);
      try {
        const res = await postJson('/api/generate', {
          card,
          server: document.getElementById('serverUrl').value.trim(),
          seed: seedVal ? Number(seedVal) : null
        });
        await loadState(card.id);
        setStatus(`Generated art/${card.id}.png (seed ${res.seed}) and updated card SVGs. End-to-end: ${((performance.now()-started)/1000).toFixed(1)} seconds. Review BOTH crops before accepting.`);
      } catch (err) { setStatus('Error: ' + err.message); }
      finally { btn.disabled = false; }
    });

    document.getElementById('btnBatch').addEventListener('click', async () => {
      const btn = document.getElementById('btnBatch');
      const started = performance.now();
      btn.disabled = true;
      setStatus('Running batch generation for all cards missing art...');
      try {
        const res = await postJson('/api/batch', {
          server: document.getElementById('serverUrl').value.trim(),
          style: document.getElementById('fStyle').value
        });
        await loadState(document.getElementById('cardSelect').value);
        const elapsed = (performance.now()-started)/1000;
        const forecast = res.count ? ` Average ${(elapsed/res.count).toFixed(1)}s/card; 40-card estimate with 20% retries + 2min setup: ${((elapsed/res.count*48+120)/60).toFixed(1)}min (estimate only).` : '';
        setStatus(`Batch complete: generated ${res.count} card(s).${forecast}`);
      } catch (err) { setStatus('Error: ' + err.message); }
      finally { btn.disabled = false; }
    });

    let pendingDeleteId = null;
    document.getElementById('btnDelete').addEventListener('click', async () => {
      const id = document.getElementById('cardSelect').value;
      if (!id) return;
      const btn = document.getElementById('btnDelete');
      if (pendingDeleteId !== id) {
        pendingDeleteId = id;
        btn.textContent = `Confirm Delete "${id}"? (Click again)`;
        setTimeout(() => {
          if (pendingDeleteId === id) {
            pendingDeleteId = null;
            btn.textContent = 'Delete Selected Card';
          }
        }, 4000);
        return;
      }
      pendingDeleteId = null;
      btn.textContent = 'Delete Selected Card';
      try {
        await postJson('/api/delete', { id });
        await loadState();
        setStatus(`Deleted card "${id}" and cleaned up its art/SVG files.`);
      } catch (err) { setStatus('Error: ' + err.message); }
    });

    loadState();
  </script>
</body>
</html>
"""


def delete_card(card_id: str) -> None:
    if not re.fullmatch(r"[a-z][a-z0-9-]*", card_id):
        raise ValueError("Invalid card ID.")
    fixtures_path = ROOT / "fixtures.json"
    fixtures = json.loads(fixtures_path.read_text(encoding="utf-8"))
    before = len(fixtures["cards"])
    fixtures["cards"] = [c for c in fixtures["cards"] if c["id"] != card_id]
    if len(fixtures["cards"]) == before:
        raise ValueError(f"Card '{card_id}' not found.")
    fixtures_path.write_text(json.dumps(fixtures, indent=2) + "\n", encoding="utf-8")
    for rel in (
        f"art/{card_id}.png",
        f"output/{card_id}-standard.svg",
        f"output/{card_id}-full-art.svg",
    ):
        target = ROOT / rel
        if target.exists():
            target.unlink()
    subprocess.run([sys.executable, str(ROOT / "render.py")], check=True)


def upsert_card(card: dict, fixtures_path: Path | None = None) -> None:
    if not re.fullmatch(r"[a-z][a-z0-9-]*", card["id"]):
        raise ValueError("Card ID must start with a letter and use lowercase letters, numbers, or hyphens.")
    import render as card_render
    # Validate prospective card against the shared renderer before persisting fixtures.json.
    for style in ("standard", "full-art"):
        card_render.render(card, style)
    target_path = (ROOT / "fixtures.json") if fixtures_path is None else Path(fixtures_path)
    fixtures = json.loads(target_path.read_text(encoding="utf-8"))
    cards = fixtures["cards"]
    for i, existing in enumerate(cards):
        if existing["id"] == card["id"]:
            cards[i] = card
            break
    else:
        cards.append(card)
    tmp = target_path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(fixtures, indent=2) + "\n", encoding="utf-8")
    tmp.replace(target_path)
    if fixtures_path is None:
        subprocess.run([sys.executable, str(ROOT / "render.py")], check=True)


def generate_card_art(card: dict, server: str, seed: int | None) -> int:
    presets_doc = json.loads((ROOT / "style_presets.json").read_text(encoding="utf-8"))
    use_seed = seed if seed is not None else (uuid.uuid4().int % 2_000_000_000)
    plan = batch_art.describe_generation(card, presets_doc, seed=use_seed)

    workflow = batch_art.build_api_workflow(
        checkpoint=plan["checkpoint"],
        positive=plan["positive"],
        negative=plan["negative"],
        width=plan["dimensions"]["width"],
        height=plan["dimensions"]["height"],
        seed=use_seed,
        preset=plan["sampling"],
        prefix=f"crucible_{card['id']}",
    )
    server = server.rstrip("/")
    res = batch_art.api_json(f"{server}/prompt", {"prompt": workflow, "client_id": str(uuid.uuid4())})
    image_meta = batch_art.wait_for_image(server, res["prompt_id"])
    image_bytes = batch_art.fetch_image_bytes(server, image_meta)
    prov = batch_art.save_art_with_provenance(
        card["id"], image_bytes, plan, art_dir=ROOT / "art", source_tool="card_studio",
    )
    card["art_image"] = prov["output_file"]
    card["art_style"] = plan["style"]
    upsert_card(card)
    return use_seed


class StudioHandler(http.server.SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(ROOT), **kwargs)

    def send_json(self, code: int, obj: dict) -> None:
        body = json.dumps(obj).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        parsed = urllib.parse.urlparse(self.path)
        if parsed.path == "/":
            body = HTML_PAGE.encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        if parsed.path == "/api/checkpoints":
            qs = urllib.parse.parse_qs(parsed.query)
            srv = (qs.get("server") or ["http://127.0.0.1:8188"])[0].rstrip("/")
            presets = json.loads((ROOT / "style_presets.json").read_text(encoding="utf-8"))
            fallback = sorted({v["checkpoint"] for v in presets["styles"].values()})
            try:
                info = batch_art.api_json(f"{srv}/object_info/CheckpointLoaderSimple")
                ckpts = info["CheckpointLoaderSimple"]["input"]["required"]["ckpt_name"][0]
            except Exception:
                ckpts = fallback
            self.send_json(200, {"checkpoints": ckpts})
            return
        if parsed.path == "/api/state":
            fixtures = json.loads((ROOT / "fixtures.json").read_text(encoding="utf-8"))
            presets = json.loads((ROOT / "style_presets.json").read_text(encoding="utf-8"))
            self.send_json(200, {
                "cards": fixtures["cards"],
                "styles": presets["styles"],
                "default_style": presets["default_style"],
            })
            return
        super().do_GET()

    def do_POST(self):
        length = int(self.headers.get("Content-Length", "0"))
        payload = json.loads(self.rfile.read(length).decode("utf-8"))
        try:
            if self.path == "/api/art-plan":
                presets_doc = json.loads((ROOT / "style_presets.json").read_text(encoding="utf-8"))
                self.send_json(200, batch_art.describe_generation(payload["card"], presets_doc, payload.get("seed")))
            elif self.path == "/api/save":
                upsert_card(payload["card"])
                self.send_json(200, {"ok": True})
            elif self.path == "/api/delete":
                delete_card(payload["id"])
                self.send_json(200, {"ok": True})
            elif self.path == "/api/generate":
                used_seed = generate_card_art(payload["card"], payload["server"], payload.get("seed"))
                self.send_json(200, {"ok": True, "seed": used_seed})
            elif self.path == "/api/batch":
                fixtures = json.loads((ROOT / "fixtures.json").read_text(encoding="utf-8"))
                # Validate the whole missing-art batch before submitting its first job.
                presets_doc = json.loads((ROOT / "style_presets.json").read_text(encoding="utf-8"))
                for c in fixtures["cards"]:
                    if c.get("art_image") and (ROOT / c["art_image"]).exists():
                        continue
                    candidate = dict(c, art_style=payload.get("style") or c.get("art_style"))
                    batch_art.resolve_profile(candidate, presets_doc)
                    batch_art.describe_generation(candidate, presets_doc)
                count = 0
                for idx, c in enumerate(fixtures["cards"]):
                    if c.get("art_image") and (ROOT / c["art_image"]).exists():
                        continue
                    c["art_style"] = payload.get("style") or c.get("art_style")
                    generate_card_art(c, payload["server"], 42000 + idx)
                    count += 1
                self.send_json(200, {"ok": True, "count": count})
            else:
                self.send_json(404, {"error": "Not found"})
        except Exception as exc:
            self.send_json(400, {"error": str(exc)})


def main() -> None:
    parser = argparse.ArgumentParser(description="Launch The Crucible Local Card Studio.")
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()
    socketserver.TCPServer.allow_reuse_address = True
    with socketserver.TCPServer(("127.0.0.1", args.port), StudioHandler) as httpd:
        url = f"http://127.0.0.1:{args.port}/"
        print(f"The Crucible Card Studio running at {url} (Ctrl+C to stop)")
        threading.Timer(0.6, lambda: webbrowser.open(url)).start()
        httpd.serve_forever()


if __name__ == "__main__":
    main()
