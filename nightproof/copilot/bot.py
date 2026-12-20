"""Officer copilot (feature 13).

Answers only from the hazard ledger and the rules file, cites what it used
([H12] for hazard 12, [CMVR-104] for a rule) and says "no data" rather than
guess. Two engines:
  - offline: deterministic intent matching (always available, used in tests),
  - Claude: when Anthropic credentials are available, Claude writes the answer
    from the same retrieved context, in English, Tamil or Hindi.
"""
from __future__ import annotations

import json
import os
import re
import time

from .. import config
from ..speed import compute_stretches

MODEL = "claude-opus-5-5"


def load_rules() -> dict:
    text = (config.RULES / "rules.md").read_text(encoding="utf-8")
    rules = {}
    for block in re.split(r"\n## ", text)[1:]:
        head, _, body = block.partition("\n")
        code = head.split()[0]
        rules[code] = {"code": code, "title": head[len(code):].strip(), "text": " ".join(body.split("Check:")[0].split())}
    return rules


def _age(ts):
    h = (time.time() - ts) / 3600
    return f"{h:.0f} h" if h < 48 else f"{h / 24:.0f} days"


def draft_notice(h: dict, rules: dict) -> str:
    kind = h["kind"]
    a = h.get("attrs", {})
    owner = h.get("owner", {}).get("primary", "the road authority")
    where = f"{h['lat']:.5f}, {h['lon']:.5f}" + (f" (chainage {h['chainage_m'] / 1000:.2f} km)" if h.get("chainage_m") else "")
    ev = len(h.get("evidence", []))
    if kind == "dark_vehicle":
        return (f"To: {owner}; copy: {', '.join(h.get('owner', {}).get('also', []))}\n"
                f"Subject: Heavy vehicle stopped without visible marking on the highway shoulder [H{h['id']}]\n\n"
                f"A heavy vehicle was recorded stopped on the {a.get('side', 'left')} shoulder at {where}. It returned "
                f"{a.get('conspicuity', 0):.0%} of the light a compliant rear returns, so approaching drivers on low "
                f"beam see it late. The Supreme Court's order of 13 April 2026 bars heavy vehicles from stopping on "
                f"national-highway shoulders except in emergencies [SC-PHALODI-2026]. Please move the vehicle or "
                f"protect it with cones and a warning triangle, and record the action. Evidence: {ev} item(s) in "
                f"the NightProof ledger.")
    if kind == "tape_fail":
        return (f"To: {owner}\nSubject: Owner notice: rear reflective marking fails the night check [H{h['id']}]\n\n"
                f"The rear marking of the vehicle recorded at {where} scored {a.get('score', '?')}/100 "
                f"({a.get('verdict', 'FAIL')}) against its own number plate. Rule 104 requires approved conspicuity "
                f"tape [CMVR-104]. The owner is asked to fit AIS-090 tape and present the vehicle for a re-check "
                f"within 15 days. Automatic challans are not proposed until Rule 167A coverage is confirmed [CMVR-167A].")
    if kind == "hump":
        return (f"To: {owner}\nSubject: Work order: speed breaker needs marking and advance sign [H{h['id']}]\n\n"
                f"A speed breaker at {where} was found from vehicle vibration"
                f"{' and is harsher than an IRC:99 hump for its crossing speed' if a.get('harsh') else ''}. "
                f"IRC:99 requires marking and an advance warning sign [IRC-99]. Please paint it with retro-reflective "
                f"marking and sign it, or remove it if it is not authorised. NightProof will close this item only "
                f"when a later night check sees the marking.")
    if kind in ("pothole", "surface", "damaged_road"):
        extra = ""
        also = h.get("owner", {}).get("also", [])
        if any("Contractor" in x for x in also):
            extra = " The road is within its PMGSY maintenance period, so the repair falls to the contractor [PMGSY-MAINT]."
        return (f"To: {owner}; copy: {', '.join(also)}\nSubject: Repair needed: {h['title'].lower()} [H{h['id']}]\n\n"
                f"Road damage at {where} is confirmed by {h.get('reports', 1)} report(s).{extra} NightProof will close "
                f"this item when vibration from passing vehicles shows the surface fixed.")
    return (f"To: {owner}\nSubject: {h['title']} [H{h['id']}]\n\nPlease inspect the hazard at {where}. "
            f"Evidence: {ev} item(s) in the NightProof ledger.")


class Copilot:
    def __init__(self, ledger):
        self.ledger = ledger
        self.rules = load_rules()

    # --------------------------------------------------------- retrieval
    def context(self, question: str) -> dict:
        L = self.ledger
        ids = [int(x) for x in re.findall(r"\b(?:h|hazard\s*#?|#)\s*(\d+)\b", question, re.I)]
        hazards = [L.hazard(i) for i in ids]
        hazards = [h for h in hazards if h]
        active = L.hazards(active_only=True, limit=30)
        stretches = []
        for r in L.routes():
            hz = L.hazards(route_id=r["id"], active_only=True)
            st = compute_stretches(r, hz, vehicle="goods", night=True)
            bad = sorted([s for s in st if s["safe_kmh"] is not None], key=lambda s: s["safe_kmh"])[:5]
            stretches += [{"id": s["id"], "route": r["name"], "km": f"{s['start_m'] / 1000:.1f}-{s['end_m'] / 1000:.1f}",
                           "posted": s["posted_kmh"], "safe_night": s["safe_kmh"],
                           "binding": s["binding"]["text"] if s["binding"] else None,
                           "binding_hazard": s["binding"]["hazard_id"] if s["binding"] else None} for s in bad]
        return {"asked_hazards": hazards, "active": active, "worst_stretches": stretches, "stats": L.stats()}

    # ----------------------------------------------------------- offline
    def offline(self, q: str, ctx: dict) -> dict:
        ql = q.lower()
        cites = []
        if ctx["asked_hazards"] and any(w in ql for w in ("draft", "notice", "letter", "order", "challan")):
            h = ctx["asked_hazards"][0]
            txt = draft_notice(h, self.rules)
            return {"answer": txt, "citations": sorted(set(re.findall(r"\[([A-Z0-9-]+)\]", txt))), "engine": "offline"}
        if ctx["asked_hazards"]:
            h = ctx["asked_hazards"][0]
            a = h["attrs"]
            lines = [f"[H{h['id']}] {h['title']}: status {h['status']}, priority {h['priority']}, "
                     f"{h['reports']} report(s), opened {_age(h['created_at'])} ago.",
                     f"Owner: {h['owner'].get('primary')}" + (f"; also {', '.join(h['owner'].get('also', []))}" if h['owner'].get('also') else "") + "."]
            if a:
                lines.append("Measured: " + ", ".join(f"{k} {v}" for k, v in a.items() if k != "side") + ".")
            lines.append(f"Evidence items: {len(h['evidence'])}. Last event: {h['events'][-1]['action'] if h['events'] else 'none'}.")
            return {"answer": "\n".join(lines), "citations": [f"H{h['id']}"], "engine": "offline"}
        if any(w in ql for w in ("dark", "parked", "stopped", "truck")):
            dv = [h for h in ctx["active"] if h["kind"] == "dark_vehicle"]
            if not dv:
                return {"answer": "No data: no dark stopped vehicles are open in the ledger.", "citations": [], "engine": "offline"}
            lines = [f"{len(dv)} dark stopped heavy vehicle(s) open, most urgent first:"]
            for h in dv[:5]:
                lines.append(f"- [H{h['id']}] {h['attrs'].get('side', '')} shoulder at {h['lat']:.4f}, {h['lon']:.4f}: "
                             f"returns {h['attrs'].get('conspicuity', 0):.0%} of a compliant rear, priority {h['priority']}, {h['status']}.")
                cites.append(f"H{h['id']}")
            lines.append("They should not stop on the shoulder under the Supreme Court's April 2026 order [SC-PHALODI-2026].")
            return {"answer": "\n".join(lines), "citations": cites + ["SC-PHALODI-2026"], "engine": "offline"}
        if any(w in ql for w in ("stretch", "safe speed", "speed", "worst", "dangerous", "limit")):
            st = ctx["worst_stretches"]
            if not st:
                return {"answer": "No data: no stretch has a measured hazard yet.", "citations": [], "engine": "offline"}
            lines = ["Lowest night safe speeds for a goods vehicle:"]
            for s in st:
                ref = f" [H{s['binding_hazard']}]" if s["binding_hazard"] else ""
                lines.append(f"- {s['route']} km {s['km']}: posted {s['posted']}, safe {s['safe_night']:.0f} km/h. {s['binding']}{ref}")
                if s["binding_hazard"]:
                    cites.append(f"H{s['binding_hazard']}")
            lines.append("Safe speed is the speed you can stop from within the measured seeing distance [IRC-SP23].")
            return {"answer": "\n".join(lines), "citations": cites + ["IRC-SP23"], "engine": "offline"}
        if any(w in ql for w in ("hump", "breaker", "pothole", "rough", "road")):
            kinds = ("hump",) if ("hump" in ql or "breaker" in ql) else ("pothole", "surface", "damaged_road")
            hs = [h for h in ctx["active"] if h["kind"] in kinds]
            if not hs:
                return {"answer": "No data: none open in the ledger.", "citations": [], "engine": "offline"}
            lines = [f"{len(hs)} open:"] + [f"- [H{h['id']}] {h['title']} at {h['lat']:.4f}, {h['lon']:.4f}, {h['status']}, "
                                            f"owner {h['owner'].get('primary')}." for h in hs[:6]]
            return {"answer": "\n".join(lines), "citations": [f"H{h['id']}" for h in hs[:6]], "engine": "offline"}
        for code, r in self.rules.items():
            if any(w in ql for w in (code.lower(), r["title"].lower().split()[0].lower())) or \
                    (code.startswith("CMVR-104") and "tape" in ql) or (code.startswith("SO-1522") and "legal" in ql):
                return {"answer": f"{r['title']}. {r['text']} (Our summary of the rule.)", "citations": [code], "engine": "offline"}
        s = ctx["stats"]
        return {"answer": "I answer only from the NightProof ledger and the rules file. Open items by kind: "
                          + (", ".join(f"{k} {v}" for k, v in s["active_by_kind"].items()) or "none")
                          + ". Ask about dark trucks, a stretch's safe speed, humps, potholes, a hazard number "
                            "(\"H12\") or \"draft notice for H12\".", "citations": [], "engine": "offline"}

    # ------------------------------------------------------------ Claude
    def llm_available(self) -> bool:
        if os.environ.get("NIGHTPROOF_LLM", "1") == "0":
            return False
        try:
            import anthropic  # noqa: F401
        except ImportError:
            return False
        return bool(os.environ.get("ANTHROPIC_API_KEY") or os.environ.get("ANTHROPIC_AUTH_TOKEN")
                    or os.environ.get("ANTHROPIC_PROFILE") or os.path.exists(os.path.expanduser("~/.config/anthropic")))

    def llm(self, q: str, ctx: dict, lang: str) -> dict:
        import anthropic
        slim = {
            "asked_hazards": [{k: h[k] for k in ("id", "kind", "title", "status", "priority", "lat", "lon", "attrs",
                                                 "owner", "reports")} | {"drafted_notice": draft_notice(h, self.rules),
                                                                         "evidence_count": len(h["evidence"])}
                              for h in ctx["asked_hazards"]],
            "active_hazards": [{k: h[k] for k in ("id", "kind", "title", "status", "priority", "lat", "lon", "attrs")}
                               for h in ctx["active"][:25]],
            "worst_stretches": ctx["worst_stretches"], "stats": ctx["stats"],
        }
        rules = "\n".join(f"[{c}] {r['title']}: {r['text']}" for c, r in self.rules.items())
        system = ("You are NightProof's copilot for road-safety officers in India (NHAI, police, RTO, PWD). "
                  "Answer ONLY from the ledger data and rules given in the user message. Cite hazards as [H<id>] and "
                  "rules by their code in brackets, e.g. [CMVR-104]. If the data does not answer the question, say "
                  "'No data' and what would be needed; never invent numbers, places or rules. When asked to draft a "
                  "notice, challan, work order or report, write it ready to send, using the drafted_notice as a base. "
                  "Rules marked 'Check' must be described as needing verification. Keep answers short and practical. "
                  f"Reply in {lang}.")
        user = f"<ledger>\n{json.dumps(slim, default=str)}\n</ledger>\n<rules>\n{rules}\n</rules>\n\nQuestion: {q}"
        client = anthropic.Anthropic()
        kwargs = dict(model=MODEL, max_tokens=4000, system=system, messages=[{"role": "user", "content": user}],
                      output_config={"effort": "low"})
        try:
            resp = client.beta.messages.create(betas=["server-side-fallback-2026-07-01"], fallbacks="default", **kwargs)
        except TypeError:
            resp = client.messages.create(**kwargs)
        if resp.stop_reason == "refusal":
            raise RuntimeError("declined")
        text = "".join(b.text for b in resp.content if b.type == "text").strip()
        return {"answer": text, "citations": sorted(set(re.findall(r"\[([A-Z0-9-]+)\]", text))), "engine": MODEL}

    def ask(self, q: str, lang: str = "English", engine: str = "auto") -> dict:
        ctx = self.context(q)
        if engine != "offline" and self.llm_available():
            try:
                return self.llm(q, ctx, lang)
            except Exception as e:  # network, auth, refusal: fall back, say so
                out = self.offline(q, ctx)
                out["note"] = f"Claude unavailable ({type(e).__name__}); answered offline."
                return out
        out = self.offline(q, ctx)
        if lang.lower() not in ("english", "en"):
            out["note"] = "Offline mode answers in English; Tamil and Hindi need the Claude engine."
        return out
