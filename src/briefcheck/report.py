"""JSON report export and self-contained static HTML dashboard generator."""

from __future__ import annotations

from collections import defaultdict
from pathlib import Path
from typing import Any

from jinja2 import Environment, select_autoescape

from briefcheck.compare import post_overall_verdict
from briefcheck.models import (
    DeliverableValue,
    DisclosureValue,
    Evidence,
    FieldRef,
    Finding,
    PostRecord,
    Requirement,
    RunReport,
    Verdict,
)
from briefcheck.post_art import post_thumbnail_data_uri

_VERDICT_BADGE: dict[Verdict, tuple[str, str, str]] = {
    Verdict.PASS: ("✓", "PASS", "badge-pass"),
    Verdict.VIOLATION: ("✕", "VIOLATION", "badge-violation"),
    Verdict.UNKNOWN: ("?", "UNKNOWN", "badge-unknown"),
    Verdict.CONFLICT: ("⚡", "CONFLICT", "badge-conflict"),
}

_DASHBOARD_TEMPLATE = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width, initial-scale=1" />
<title>briefcheck — Compliance Dashboard ({{ report.run_id }})</title>
<script src="https://cdn.tailwindcss.com"></script>
<script defer src="https://cdn.jsdelivr.net/npm/alpinejs@3.x.x/dist/cdn.min.js"></script>
<style>
  /* Graceful fallback CSS + theme variables (works even if Tailwind/Alpine CDNs are blocked) */
  :root {
    --bg: #f8fafc;
    --surface: #ffffff;
    --surface-alt: #f1f5f9;
    --border: #cbd5e1;
    --text: #0f172a;
    --muted: #475569;
    --accent: #2563eb;
    --pass-bg: #dcfce7; --pass-fg: #166534; --pass-bd: #86efac;
    --viol-bg: #fee2e2; --viol-fg: #991b1b; --viol-bd: #fca5a5;
    /* UNKNOWN uses cool slate-sky dashed styling — visually distinct from VIOLATION crimson */
    --unk-bg: #e0f2fe; --unk-fg: #075985; --unk-bd: #7dd3fc;
    --conf-bg: #ede9fe; --conf-fg: #5b21b6; --conf-bd: #c4b5fd;
  }
  @media (prefers-color-scheme: dark) {
    :root {
      --bg: #0b1120;
      --surface: #111827;
      --surface-alt: #1e293b;
      --border: #334155;
      --text: #f1f5f9;
      --muted: #94a3b8;
      --accent: #60a5fa;
      --pass-bg: #052e16; --pass-fg: #86efac; --pass-bd: #166534;
      --viol-bg: #450a0a; --viol-fg: #fca5a5; --viol-bd: #991b1b;
      --unk-bg: #082f49; --unk-fg: #7dd3fc; --unk-bd: #0369a1;
      --conf-bg: #2e1065; --conf-fg: #ddd6fe; --conf-bd: #6d28d9;
    }
  }
  * { box-sizing: border-box; }
  body {
    margin: 0;
    background: var(--bg);
    color: var(--text);
    font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
    line-height: 1.5;
  }
  .wrap { max-width: 1240px; margin: 0 auto; padding: 24px 20px 64px; }
  .card {
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: 12px;
    padding: 16px;
    margin-bottom: 20px;
  }
  .header-bar {
    display: flex; flex-wrap: wrap; justify-content: space-between; align-items: center; gap: 12px;
    border-bottom: 1px solid var(--border); padding-bottom: 14px; margin-bottom: 18px;
  }
  .tiles-grid {
    display: grid; grid-template-columns: repeat(auto-fit, minmax(180px, 1fr));
    gap: 12px; margin-bottom: 20px;
  }
  .tile-btn {
    width: 100%; text-align: left; cursor: pointer;
    background: var(--surface); color: var(--text);
    border: 2px solid var(--border); border-radius: 12px; padding: 14px 16px;
    transition: transform 0.18s ease, border-color 0.18s ease, box-shadow 0.18s ease;
  }
  .tile-btn:hover { transform: translateY(-2px); border-color: var(--accent); }
  .tile-btn[aria-pressed="true"] { border-color: var(--accent); box-shadow: 0 0 0 3px rgba(37, 99, 235, 0.2); }
  .tile-num { font-size: 1.8rem; font-weight: 800; margin-top: 6px; }
  .banner-degraded {
    background: #fff7ed; color: #9a3412; border: 2px solid #fb923c;
    border-radius: 10px; padding: 12px 16px; margin-bottom: 18px;
  }
  .badge {
    display: inline-flex; align-items: center; gap: 5px;
    padding: 3px 9px; border-radius: 999px; font-size: 0.75rem; font-weight: 700;
    border: 1px solid transparent; white-space: nowrap;
  }
  .badge-pass { background: var(--pass-bg); color: var(--pass-fg); border-color: var(--pass-bd); }
  .badge-violation { background: var(--viol-bg); color: var(--viol-fg); border-color: var(--viol-bd); }
  .badge-unknown { background: var(--unk-bg); color: var(--unk-fg); border-color: var(--unk-bd); border-style: dashed; }
  .badge-conflict { background: var(--conf-bg); color: var(--conf-fg); border-color: var(--conf-bd); }
  .cell-btn {
    background: transparent; border: 1px solid transparent; border-radius: 8px;
    padding: 4px 6px; cursor: pointer; display: inline-flex; align-items: center; gap: 4px;
    color: inherit; transition: border-color 0.15s ease, transform 0.15s ease;
  }
  .cell-btn:hover { border-color: var(--accent); transform: scale(1.03); }
  .cell-btn:focus-visible, .tile-btn:focus-visible, button:focus-visible, a:focus-visible {
    outline: 3px solid var(--accent); outline-offset: 2px;
  }
  table { width: 100%; border-collapse: collapse; font-size: 0.86rem; }
  th, td { border-bottom: 1px solid var(--border); padding: 9px 10px; text-align: left; vertical-align: middle; }
  th { background: var(--surface-alt); font-weight: 700; font-size: 0.78rem; text-transform: uppercase; letter-spacing: 0.03em; }
  code {
    background: var(--surface-alt); border: 1px solid var(--border);
    padding: 1px 5px; border-radius: 5px; font-size: 0.82em;
  }
  .post-mini { display: flex; align-items: center; gap: 10px; }
  .post-mini img { width: 56px; height: 38px; border-radius: 6px; object-fit: cover; border: 1px solid var(--border); }
  /* Side Drawer */
  .drawer-backdrop {
    position: fixed; inset: 0; background: rgba(15, 23, 42, 0.55); z-index: 60;
    display: flex; justify-content: flex-end;
  }
  .drawer-panel {
    width: min(500px, 100vw); height: 100%; overflow-y: auto;
    background: var(--surface); color: var(--text);
    border-left: 1px solid var(--border); padding: 22px;
    box-shadow: -12px 0 32px rgba(0, 0, 0, 0.25);
  }
  .drawer-hidden { display: none !important; }
  .row-hidden { display: none !important; }
  @media print {
    .no-print, .drawer-backdrop { display: none !important; }
    body { background: #ffffff !important; color: #000000 !important; }
    .card, table, th, td { border-color: #94a3b8 !important; background: #ffffff !important; color: #000000 !important; }
    .card { break-inside: avoid; }
  }
</style>
</head>
<body x-data="briefcheckApp()" @keydown.escape.window="closeDrawer()">
<div class="wrap">
  <header class="header-bar">
    <div>
      <h1 class="text-2xl font-extrabold tracking-tight" style="margin:0;">briefcheck Compliance Audit</h1>
      <p class="text-sm" style="margin:4px 0 0; color: var(--muted);">
        Run <code>{{ report.run_id }}</code> · Generated <code>{{ generated_at_str }}</code> · Extractor <code>{{ report.extractor_mode }}</code>
      </p>
    </div>
    <div class="no-print flex items-center gap-2">
      <span class="text-xs font-semibold px-2.5 py-1 rounded-full" style="border: 1px solid var(--border); background: var(--surface);">
        Degraded: <strong>{{ "true" if report.degraded else "false" }}</strong>
      </span>
      <button type="button"
              @click="setFilter('ALL')"
              class="px-3 py-1.5 rounded-lg text-xs font-semibold"
              style="border: 1px solid var(--border); background: var(--surface); cursor: pointer;">
        Reset Filter
      </button>
    </div>
  </header>

  {% if report.degraded %}
  <div class="banner-degraded" role="alert">
    <strong>⚠ DEGRADED EXTRACTION MODE ({{ report.extractor_mode }}):</strong>
    LLM extraction fell back to deterministic rules. Potential violations on degraded or low-confidence data are held as <strong>UNKNOWN</strong>.
    {% if report.errors %}
    <ul style="margin:6px 0 0 18px;">
      {% for err in report.errors %}
      <li><code>{{ err }}</code></li>
      {% endfor %}
    </ul>
    {% endif %}
  </div>
  {% endif %}

  <div class="card" style="border-left: 4px solid var(--accent);">
    <strong>Verdict Semantics:</strong>
    <strong>VIOLATION</strong> = positive proof of non-compliance on complete data.
    <strong>UNKNOWN</strong> = incomplete, truncated, null timestamp, ambiguous clause, degraded extraction, or conflict-blocked (never styled or counted as a violation).
  </div>

  <!-- 4 Summary Tiles acting as keyboard-accessible filters -->
  <section aria-label="Summary Verdict Filters" class="tiles-grid">
    {% for v, desc in [
      ("PASS", "Positively satisfied"),
      ("VIOLATION", "Confirmed non-compliance"),
      ("UNKNOWN", "Incomplete / ambiguous"),
      ("CONFLICT", "Contradicting clauses")
    ] %}
    {% set enum_v = Verdict(v) %}
    {% set icon, label, cls = badge_for(enum_v) %}
    <button type="button"
            class="tile-btn"
            data-tile-verdict="{{ v }}"
            :aria-pressed="activeVerdict === '{{ v }}' ? 'true' : 'false'"
            aria-pressed="false"
            @click="toggleFilter('{{ v }}')">
      <span class="badge {{ cls }}">{{ icon }} {{ label }}</span>
      <div class="tile-num">{{ report.summary.get(v, 0) }}</div>
      <div style="font-size: 0.78rem; color: var(--muted);">{{ desc }} (click to filter)</div>
    </button>
    {% endfor %}
  </section>

  <!-- Per-Brief Sections -->
  {% for brief in brief_sections %}
  <section class="card" aria-labelledby="heading-{{ brief.brief_id }}">
    <div style="display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:8px; margin-bottom:12px;">
      <h2 id="heading-{{ brief.brief_id }}" class="text-lg font-bold" style="margin:0;">
        Brief <code>{{ brief.brief_id }}</code>
      </h2>
      <div style="display:flex; gap:6px; flex-wrap:wrap;">
        {% for bf in brief.brief_findings %}
        {% set icon, label, cls = badge_for(bf.verdict) %}
        <button type="button"
                class="cell-btn"
                data-finding-idx="{{ bf._idx }}"
                data-verdict="{{ bf.verdict.value }}"
                @click="openFinding({{ bf._idx }})"
                aria-label="Inspect {{ brief.brief_id }} {{ bf.verdict.value }} {{ bf.reason_code.value }}">
          <span class="badge {{ cls }}">{{ icon }} {{ label }}</span>
          <code>{{ bf.reason_code.value }}</code>
        </button>
        {% endfor %}
      </div>
    </div>

    <h3 class="text-sm font-bold uppercase tracking-wider" style="margin:0 0 8px; color: var(--muted);">Requirements</h3>
    <div style="overflow-x:auto; margin-bottom:18px;">
      <table>
        <thead>
          <tr>
            <th>ID</th><th>Type</th><th>Value</th><th>Mandatory</th><th>Confidence</th><th>Ambiguity</th>
          </tr>
        </thead>
        <tbody>
          {% for req in brief.requirements %}
          <tr>
            <td><code>{{ req.id }}</code></td>
            <td>{{ req.type.value }}</td>
            <td>{{ format_req_value(req) }}</td>
            <td>{{ "Yes" if req.mandatory else "No" }} {% if req.forbidden %}(Forbidden){% endif %}</td>
            <td>{{ "%.2f"|format(req.confidence) }}</td>
            <td>
              {% if req.ambiguous %}
              <span class="badge badge-unknown">? AMBIGUOUS</span>
              {% else %}
              <span class="badge badge-pass">✓ CLEAR</span>
              {% endif %}
            </td>
          </tr>
          {% endfor %}
        </tbody>
      </table>
    </div>

    <h3 class="text-sm font-bold uppercase tracking-wider" style="margin:0 0 8px; color: var(--muted);">
      Posts × Requirements Matrix <span class="no-print" style="font-weight:400;">(click any cell to inspect evidence)</span>
    </h3>
    <div style="overflow-x:auto;">
      <table>
        <thead>
          <tr>
            <th>Post</th>
            {% for col in brief.matrix_cols %}
            <th><code>{{ col.label }}</code><br/><span style="font-weight:400; font-size:0.7rem;">{{ col.sub }}</span></th>
            {% endfor %}
          </tr>
        </thead>
        <tbody>
          {% for row in brief.matrix_rows %}
          <tr data-matrix-row data-row-verdicts="{{ row.verdict_set }}">
            <td>
              <div class="post-mini">
                <img src="{{ row.thumb_uri }}" alt="Post {{ row.post_id }} preview" />
                <div>
                  <div><strong>{{ row.post_id }}</strong> · @{{ row.creator }}</div>
                  <div style="font-size:0.75rem; color: var(--muted);">{{ row.platform }} {{ row.format }}</div>
                </div>
              </div>
            </td>
            {% for cell in row.cells %}
            <td>
              {% if cell %}
              {% set icon, label, cls = badge_for(cell.verdict) %}
              <button type="button"
                      class="cell-btn"
                      data-cell-verdict="{{ cell.verdict.value }}"
                      data-finding-idx="{{ cell.idx }}"
                      :class="activeVerdict !== 'ALL' && activeVerdict !== '{{ cell.verdict.value }}' ? 'opacity-25' : ''"
                      @click="openFinding({{ cell.idx }})"
                      aria-label="Inspect {{ row.post_id }} {{ cell.verdict.value }} {{ cell.reason_code }}">
                <span class="badge {{ cls }}">{{ icon }} {{ label }}</span>
              </button>
              {% else %}
              <span style="color: var(--muted);">—</span>
              {% endif %}
            </td>
            {% endfor %}
          </tr>
          {% endfor %}
        </tbody>
      </table>
    </div>
  </section>
  {% endfor %}
</div>

<!-- Accessible Side Drawer -->
<div id="evidence-drawer"
     class="drawer-backdrop drawer-hidden no-print"
     :class="selectedFinding ? '' : 'drawer-hidden'"
     role="dialog"
     aria-modal="true"
     aria-labelledby="drawer-title"
     @click.self="closeDrawer()">
  <div class="drawer-panel">
    <div style="display:flex; justify-content:space-between; align-items:center; gap:12px; border-bottom:1px solid var(--border); padding-bottom:12px; margin-bottom:14px;">
      <h2 id="drawer-title" class="text-lg font-bold" style="margin:0;">Finding Evidence Details</h2>
      <button type="button"
              id="drawer-close-btn"
              @click="closeDrawer()"
              class="px-3 py-1 rounded-lg text-sm font-semibold"
              style="border:1px solid var(--border); background:var(--surface-alt); cursor:pointer;">
        ✕ Close (Esc)
      </button>
    </div>

    <div id="drawer-body" x-show="selectedFinding">
      <template x-if="selectedFinding">
        <div style="display:flex; flex-direction:column; gap:14px;">
          <div style="display:flex; flex-wrap:wrap; align-items:center; gap:8px;">
            <span class="badge" :class="badgeClass(selectedFinding.verdict)" x-text="badgeLabel(selectedFinding.verdict)"></span>
            <code x-text="selectedFinding.reason_code"></code>
            <span style="font-size:0.82rem; color: var(--muted);">
              Brief <code x-text="selectedFinding.brief_id"></code>
              <span x-show="selectedFinding.post_id"> · Post <code x-text="selectedFinding.post_id"></code></span>
            </span>
          </div>

          <div>
            <div class="text-xs font-bold uppercase" style="color: var(--muted); margin-bottom:4px;">Explanation</div>
            <p style="margin:0; font-size:0.9rem;" x-text="selectedFinding.explanation"></p>
          </div>

          <div>
            <div class="text-xs font-bold uppercase" style="color: var(--muted); margin-bottom:6px;">Brief Evidence Quotes</div>
            <template x-for="ev in selectedFinding.requirement_evidence" :key="ev.doc_id + '-' + ev.start + '-' + ev.end">
              <div style="padding:8px 10px; border:1px solid var(--border); border-radius:8px; background:var(--surface-alt); margin-bottom:6px; font-size:0.84rem;">
                <code x-text="ev.doc_id + ' [' + ev.start + ':' + ev.end + ']'"></code>
                <div style="margin-top:4px;" x-text="'&quot;' + ev.quote + '&quot;'"></div>
              </div>
            </template>
            <p x-show="!selectedFinding.requirement_evidence.length" style="font-size:0.82rem; color: var(--muted); margin:0;">
              No verified brief span (dropped or ungrounded).
            </p>
          </div>

          <div>
            <div class="text-xs font-bold uppercase" style="color: var(--muted); margin-bottom:6px;">Post Field / Evidence Compared</div>
            <template x-for="(pev, idx) in selectedFinding.post_evidence" :key="idx">
              <div style="padding:8px 10px; border:1px solid var(--border); border-radius:8px; background:var(--surface-alt); margin-bottom:6px; font-size:0.84rem;">
                <template x-if="pev.quote !== undefined">
                  <div>
                    <code x-text="pev.doc_id + ' [' + pev.start + ':' + pev.end + ']'"></code>
                    <div style="margin-top:4px;" x-text="'&quot;' + pev.quote + '&quot;'"></div>
                  </div>
                </template>
                <template x-if="pev.field !== undefined">
                  <div>
                    <code x-text="pev.post_id + '.' + pev.field"></code>
                    <pre style="margin:6px 0 0; white-space:pre-wrap; font-size:0.8rem;" x-text="JSON.stringify(pev.value)"></pre>
                  </div>
                </template>
              </div>
            </template>
            <p x-show="!selectedFinding.post_evidence.length" style="font-size:0.82rem; color: var(--muted); margin:0;">
              No post field attached (brief-level check).
            </p>
          </div>
        </div>
      </template>
    </div>
  </div>
</div>

<script id="briefcheck-data" type="application/json">{{ embedded_report_json|safe }}</script>
<script>
(function () {
  var rawEl = document.getElementById("briefcheck-data");
  var reportData = rawEl ? JSON.parse(rawEl.textContent) : { findings: [] };

  function badgeClass(v) {
    if (v === "PASS") return "badge-pass";
    if (v === "VIOLATION") return "badge-violation";
    if (v === "UNKNOWN") return "badge-unknown";
    return "badge-conflict";
  }
  function badgeLabel(v) {
    if (v === "PASS") return "✓ PASS";
    if (v === "VIOLATION") return "✕ VIOLATION";
    if (v === "UNKNOWN") return "? UNKNOWN";
    return "⚡ CONFLICT";
  }

  window.briefcheckApp = function () {
    return {
      activeVerdict: "ALL",
      selectedFinding: null,
      badgeClass: badgeClass,
      badgeLabel: badgeLabel,
      toggleFilter: function (v) {
        this.setFilter(this.activeVerdict === v ? "ALL" : v);
      },
      setFilter: function (v) {
        this.activeVerdict = v;
        document.querySelectorAll("[data-matrix-row]").forEach(function (tr) {
          var set = (tr.getAttribute("data-row-verdicts") || "").split(",");
          tr.classList.toggle("row-hidden", v !== "ALL" && set.indexOf(v) === -1);
        });
      },
      openFinding: function (idx) {
        this.selectedFinding = reportData.findings[idx] || null;
      },
      closeDrawer: function () {
        this.selectedFinding = null;
      }
    };
  };

  // Progressive fallback when Alpine.js CDN is blocked offline
  window.addEventListener("DOMContentLoaded", function () {
    setTimeout(function () {
      if (window.Alpine) return;
      var active = "ALL";
      var drawer = document.getElementById("evidence-drawer");
      var body = document.getElementById("drawer-body");
      var closeBtn = document.getElementById("drawer-close-btn");

      function escapeHtml(s) {
        return String(s).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
      }

      document.querySelectorAll("[data-tile-verdict]").forEach(function (btn) {
        btn.addEventListener("click", function () {
          var v = btn.getAttribute("data-tile-verdict");
          active = active === v ? "ALL" : v;
          document.querySelectorAll("[data-tile-verdict]").forEach(function (b) {
            b.setAttribute("aria-pressed", b.getAttribute("data-tile-verdict") === active ? "true" : "false");
          });
          document.querySelectorAll("[data-matrix-row]").forEach(function (tr) {
            var set = (tr.getAttribute("data-row-verdicts") || "").split(",");
            tr.classList.toggle("row-hidden", active !== "ALL" && set.indexOf(active) === -1);
          });
        });
      });

      document.querySelectorAll("[data-finding-idx]").forEach(function (btn) {
        btn.addEventListener("click", function () {
          var idx = parseInt(btn.getAttribute("data-finding-idx"), 10);
          var f = reportData.findings[idx];
          if (!f || !drawer || !body) return;
          var reqEv = (f.requirement_evidence || []).map(function (ev) {
            return "<p><code>" + escapeHtml(ev.doc_id) + " [" + ev.start + ":" + ev.end + "]</code> — \"" + escapeHtml(ev.quote) + "\"</p>";
          }).join("") || "<p>No verified brief span.</p>";
          var postEv = (f.post_evidence || []).map(function (pev) {
            if (pev.quote !== undefined) {
              return "<p><code>" + escapeHtml(pev.doc_id) + " [" + pev.start + ":" + pev.end + "]</code> — \"" + escapeHtml(pev.quote) + "\"</p>";
            }
            return "<p><code>" + escapeHtml(pev.post_id + "." + pev.field) + "</code> = " + escapeHtml(JSON.stringify(pev.value)) + "</p>";
          }).join("") || "<p>No post field attached.</p>";
          body.innerHTML = "<p><span class='badge " + badgeClass(f.verdict) + "'>" + badgeLabel(f.verdict) +
            "</span> <code>" + escapeHtml(f.reason_code) + "</code></p>" +
            "<p>" + escapeHtml(f.explanation) + "</p>" +
            "<h4>Brief Evidence</h4>" + reqEv +
            "<h4>Post Field / Evidence</h4>" + postEv;
          drawer.classList.remove("drawer-hidden");
        });
      });

      if (closeBtn && drawer) {
        closeBtn.addEventListener("click", function () { drawer.classList.add("drawer-hidden"); });
        drawer.addEventListener("click", function (e) {
          if (e.target === drawer) drawer.classList.add("drawer-hidden");
        });
      }
      window.addEventListener("keydown", function (e) {
        if (e.key === "Escape" && drawer) drawer.classList.add("drawer-hidden");
      });
    }, 300);
  });
})();
</script>
</body>
</html>
"""


def _format_req_value(req: Requirement) -> str:
    val = req.value
    if isinstance(val, DisclosureValue):
        return f"tags={val.accepted_tags}, placement={val.placement}"
    if isinstance(val, DeliverableValue):
        ended = "ENDED" if val.period_ended else "OPEN"
        return f"{val.count}x {val.platform} {val.format} ({ended})"
    if val is None:
        return "unspecified / ambiguous"
    return str(val)


def _build_brief_sections(
    report: RunReport,
    post_map: dict[str, PostRecord],
) -> list[dict[str, Any]]:
    """Build per-brief requirement tables and posts x requirements matrix."""
    reqs_by_brief: dict[str, list[Requirement]] = defaultdict(list)
    for req in report.requirements:
        reqs_by_brief[req.brief_id].append(req)

    indexed_findings: list[tuple[int, Finding]] = list(enumerate(report.findings))
    brief_ids = sorted(
        set(reqs_by_brief.keys()) | {f.brief_id for _, f in indexed_findings}
    )

    sections: list[dict[str, Any]] = []
    for brief_id in brief_ids:
        reqs = reqs_by_brief[brief_id]
        brief_findings: list[dict[str, Any]] = []
        posts_findings: dict[str, list[tuple[int, Finding]]] = defaultdict(list)

        for idx, f in indexed_findings:
            if f.brief_id != brief_id:
                continue
            if f.post_id is None:
                brief_findings.append(
                    {
                        "_idx": idx,
                        "verdict": f.verdict,
                        "reason_code": f.reason_code,
                    }
                )
            else:
                posts_findings[f.post_id].append((idx, f))

        # Matrix columns: one per non-deliverable requirement (conflict groups collapsed)
        per_post_reqs = [r for r in reqs if r.type != "DELIVERABLE"]
        matrix_cols: list[dict[str, Any]] = []
        handled_conflict_groups: set[tuple[str, ...]] = set()

        # Map each req_id to the finding cell per post
        for req in per_post_reqs:
            # Check if req participates in a multi-req post finding (conflict group)
            group_ids: tuple[str, ...] | None = None
            for _, plist in posts_findings.items():
                for _, pf in plist:
                    if req.id in pf.requirement_ids and len(pf.requirement_ids) > 1:
                        group_ids = tuple(pf.requirement_ids)
                        break
                if group_ids:
                    break

            if group_ids is not None:
                if group_ids in handled_conflict_groups:
                    continue
                handled_conflict_groups.add(group_ids)
                matrix_cols.append(
                    {
                        "req_ids": set(group_ids),
                        "label": " / ".join(group_ids),
                        "sub": f"{req.type.value} (CONFLICT)",
                    }
                )
            else:
                matrix_cols.append(
                    {
                        "req_ids": {req.id},
                        "label": req.id,
                        "sub": req.type.value,
                    }
                )

        matrix_rows: list[dict[str, Any]] = []
        for post_id, plist in posts_findings.items():
            post = post_map.get(post_id)
            creator = post.creator if post else "creator"
            platform = post.platform if post else "instagram"
            fmt = post.format if post else "post"

            cells: list[dict[str, Any] | None] = []
            verdicts_in_row: set[str] = set()
            for col in matrix_cols:
                matched: tuple[int, Finding] | None = None
                for idx, pf in plist:
                    if any(rid in col["req_ids"] for rid in pf.requirement_ids):
                        matched = (idx, pf)
                        break
                if matched:
                    m_idx, m_f = matched
                    verdicts_in_row.add(m_f.verdict.value)
                    cells.append(
                        {
                            "idx": m_idx,
                            "verdict": m_f.verdict,
                            "reason_code": m_f.reason_code.value,
                        }
                    )
                else:
                    cells.append(None)

            overall = post_overall_verdict(report.findings, post_id)
            verdicts_in_row.add(overall.value)
            matrix_rows.append(
                {
                    "post_id": post_id,
                    "creator": creator,
                    "platform": platform,
                    "format": fmt,
                    "thumb_uri": post_thumbnail_data_uri(brief_id, post_id, fmt),
                    "cells": cells,
                    "verdict_set": ",".join(sorted(verdicts_in_row)),
                }
            )

        sections.append(
            {
                "brief_id": brief_id,
                "requirements": reqs,
                "brief_findings": brief_findings,
                "matrix_cols": matrix_cols,
                "matrix_rows": matrix_rows,
            }
        )
    return sections


def render_dashboard(
    report: RunReport,
    posts: list[PostRecord] | None = None,
) -> str:
    """Render a self-contained static HTML dashboard from a RunReport."""
    env = Environment(autoescape=select_autoescape(["html", "xml"]))
    template = env.from_string(_DASHBOARD_TEMPLATE)

    post_map = {p.post_id: p for p in (posts or [])}
    brief_sections = _build_brief_sections(report, post_map)

    # Escape '</' inside <script type="application/json"> to prevent premature script termination
    safe_json = report.model_dump_json().replace("</", "<\\/")

    def _badge_for(v: Verdict) -> tuple[str, str, str]:
        return _VERDICT_BADGE[v]

    ctx: dict[str, Any] = {
        "report": report,
        "generated_at_str": report.generated_at.isoformat(),
        "brief_sections": brief_sections,
        "embedded_report_json": safe_json,
        "Verdict": Verdict,
        "badge_for": _badge_for,
        "format_req_value": _format_req_value,
    }
    return template.render(**ctx)


def export_json(report: RunReport, path: Path) -> Path:
    """Write validated RunReport JSON to disk."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(report.model_dump_json(indent=2), encoding="utf-8")
    return path


def export_html(
    report: RunReport,
    path: Path,
    posts: list[PostRecord] | None = None,
) -> Path:
    """Write self-contained static HTML dashboard to disk."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(render_dashboard(report, posts=posts), encoding="utf-8")
    return path
