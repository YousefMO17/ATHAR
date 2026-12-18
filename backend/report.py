"""Mission reports (ATH-403): one exploration run as JSON, CSV, HTML and PDF, in English or Arabic.

Deterministic: the report is built only from the saved exploration record (history.sqlite) and,
while the run is the current one, the saved map image. The same record gives the same JSON, CSV and
HTML, byte for byte. Keys are sorted, there is no generation time, and lists keep their recorded
order. A PDF adds the renderer's own metadata, so its bytes may differ while its content does not.

A run that did not complete gives a **partial report**: it says so on its first line, with the
reason, and shows what was recorded up to then. Nothing missing is filled in: an absent value is
written as "unavailable".

Every report states what it is: a simulation, its coverage figures are the engineer's evaluation
against the simulator's ground truth, and a possible person is not a confirmed victim unless an
operator confirmed it.
"""
from __future__ import annotations

import base64
import csv
import html
import io
import json

REPORT_VERSION = "athar-report-1"

TEXT = {
    "en": {
        "title": "ATHAR mission report", "dir": "ltr", "lang": "en",
        "partial": "Partial report: the run ended {state}. Reason: {reason}",
        "complete": "Complete report: the run ended COMPLETED.",
        "nature": "Simulation. Robots, sensors and the link are simulated; nothing here was measured on hardware.",
        "run": "Run", "map": "Map", "mode": "Mode", "started": "Started", "updated": "Last update",
        "sim_time": "Simulated time", "state": "State", "reason": "Reason", "link": "Link profile",
        "scout": "Scout sortie", "allowed": "allowed", "not_allowed": "not allowed", "used": "used", "not_used": "not used",
        "coverage": "Coverage (engineer evaluation against the simulator's ground truth)",
        "layer": "Map", "jaafar": "Jaafar alone", "sfaroot": "Sfaroot alone", "combined": "Combined",
        "wrong_free": "Free cells marked on a wall (combined)",
        "decisions": "Jaafar's decisions", "time": "Time", "decision": "Decision",
        "rendezvous": "Rendezvous", "version": "version",
        "semantic": "Semantic observations", "entry": "Entry", "status": "Status", "position": "Position",
        "observers": "Observed by", "source": "Source", "persons": "Possible persons", "confirmed": "Confirmed victims (by an operator)",
        "rejected": "Rejected by an operator", "none": "none", "unavailable": "unavailable",
        "discovered": "Discovered map (both robots)", "limits": "Limits",
        "limits_text": ["Known poses: no localisation error and no SLAM.",
                        "Sensor, camera and link values are assumptions, not the specifications of chosen hardware.",
                        "Perception classifies synthetic features; no real-world accuracy is claimed.",
                        "A possible person is not a confirmed victim unless an operator confirmed it."],
        "known": "known map", "unknown": "unknown environment", "comma": ", ", "terms": {}, "log_note": "",
    },
    "ar": {
        "title": "تقرير مهمة أثر", "dir": "rtl", "lang": "ar",
        "partial": "تقرير جزئي: انتهى التشغيل بالحالة {state}. السبب: {reason}",
        "complete": "تقرير كامل: انتهى التشغيل بالحالة COMPLETED.",
        "nature": "محاكاة. الروبوتات والحساسات والوصلة كلها محاكاة؛ لا شيء هنا مقيس على عتاد حقيقي.",
        "run": "التشغيل", "map": "الخريطة", "mode": "الوضع", "started": "البداية", "updated": "آخر تحديث",
        "sim_time": "الزمن المحاكى", "state": "الحالة", "reason": "السبب", "link": "ملف الوصلة",
        "scout": "خروج الروبوت الكشاف", "allowed": "مسموح", "not_allowed": "غير مسموح", "used": "تم", "not_used": "لم يتم",
        "coverage": "التغطية (تقييم المهندس مقارنة بالحقيقة الأرضية للمحاكي)",
        "layer": "الخريطة", "jaafar": "جعفر وحده", "sfaroot": "سفروت وحده", "combined": "الاثنان معًا",
        "wrong_free": "خلايا معلّمة فارغة وهي جدار (المجمّعة)",
        "decisions": "قرارات جعفر", "time": "الوقت", "decision": "القرار",
        "rendezvous": "نقطة الالتقاء", "version": "الإصدار",
        "semantic": "الملاحظات الدلالية", "entry": "العنصر", "status": "الحالة", "position": "الموقع",
        "observers": "رصده", "source": "المصدر", "persons": "أشخاص محتملون", "confirmed": "ضحايا مؤكدون (بواسطة المشغّل)",
        "rejected": "مرفوض بواسطة المشغّل", "none": "لا يوجد", "unavailable": "غير متاح",
        "discovered": "الخريطة المكتشفة (الروبوتان)", "limits": "الحدود",
        "limits_text": ["المواقع معروفة بدقة: لا يوجد خطأ تموضع ولا SLAM.",
                        "قيم الحساسات والكاميرا والوصلة افتراضات، وليست مواصفات عتاد مختار.",
                        "الإدراك يصنّف خصائص اصطناعية؛ لا ندّعي أي دقة في العالم الحقيقي.",
                        "الشخص المحتمل ليس ضحية مؤكدة إلا إذا أكّده المشغّل."],
        "known": "خريطة معروفة", "unknown": "بيئة غير معروفة", "comma": "، ",
        "terms": {"possible person": "شخص محتمل", "possible hazard": "خطر محتمل", "object": "جسم",
                  "confirmed victim (operator)": "ضحية مؤكدة (بواسطة المشغّل)", "rejected by operator": "مرفوض بواسطة المشغّل",
                  "observed": "مرصود", "candidate": "مرشّح", "simulated": "محاكاة", "hardware": "عتاد"},
        "log_note": "أسباب القرارات مكتوبة بالإنجليزية كما سجّلها الروبوت.",
    },
}

CSV_FIELDS = ["exploration_id", "map_id", "knowledge", "state", "partial", "reason", "started_at", "updated_at",
              "sim_time_s", "link_profile", "deploy_scout", "sortie_used", "rendezvous_version",
              "coverage_pct_jaafar", "coverage_pct_sfaroot", "coverage_pct_combined", "free_marked_wrongly",
              "possible_persons", "confirmed_victims", "rejected"]


def build(record: dict) -> dict:
    """The report's content, from one saved exploration record. No clock, no randomness."""
    state = record.get("state")
    return {
        "report_version": REPORT_VERSION, "source": "simulated",
        "partial": state != "COMPLETED",
        **{k: record.get(k) for k in CSV_FIELDS if k not in ("partial",)},
        "map_name": record.get("map_name"), "sortie_state": record.get("sortie_state"),
        "rendezvous": record.get("rendezvous"), "decisions": record.get("decision_log") or [],
        "semantic_entries": record.get("semantic_entries") or [],
        "frames": record.get("frames") or {},
        "evaluation_note": "coverage and accuracy: the engineer's evaluation against the simulator's ground truth",
    }


def to_json(report: dict) -> bytes:
    return (json.dumps(report, sort_keys=True, ensure_ascii=False, indent=2) + "\n").encode("utf-8")


def to_csv(report: dict) -> bytes:
    """Two sections: the summary row, then one row per semantic entry."""
    out = io.StringIO()
    w = csv.writer(out, lineterminator="\n")
    w.writerow(CSV_FIELDS)
    w.writerow(["" if report.get(f) is None else report.get(f) for f in CSV_FIELDS])
    w.writerow([])
    w.writerow(["entry_id", "class", "label", "status", "source", "x_m", "y_m", "observers"])
    for e in report["semantic_entries"]:
        w.writerow([e.get("id"), e.get("class"), e.get("label"), e.get("status"), e.get("source", "simulated"), e.get("x_m"), e.get("y_m"),
                    "; ".join(e.get("observers") or [])])
    return ("\ufeff" + out.getvalue()).encode("utf-8")  # BOM: Excel opens Arabic and UTF-8 correctly


def _v(value, t, unit: str = "") -> str:
    if value is None or value == "":
        return t["unavailable"]
    return f"{value}{unit}"


def to_html(report: dict, lang: str, map_png: bytes | None = None) -> str:
    t = TEXT[lang]
    e = html.escape
    partial = t["partial"].format(state=report.get("state") or t["unavailable"], reason=report.get("reason") or t["unavailable"]) \
        if report["partial"] else t["complete"]
    rows = [(t["map"], f"{report.get('map_name') or report.get('map_id')}"),
            (t["mode"], t.get(report.get("knowledge") or "", report.get("knowledge") or t["unavailable"])),
            (t["state"], report.get("state")), (t["reason"], report.get("reason")),
            (t["started"], report.get("started_at")), (t["updated"], report.get("updated_at")),
            (t["sim_time"], _v(report.get("sim_time_s"), t, " s")), (t["link"], report.get("link_profile")),
            (t["scout"], f"{t['allowed'] if report.get('deploy_scout') else t['not_allowed']}{t['comma']}"
                         f"{t['used'] if report.get('sortie_used') else t['not_used']}"
                         + (f" ({report['sortie_state']})" if report.get("sortie_state") else ""))]
    info = "".join(f"<tr><th>{e(k)}</th><td><bdi>{e(str(_v(v, t)))}</bdi></td></tr>" for k, v in rows)
    rv = report.get("rendezvous")
    if rv:  # coordinates stay left to right inside Arabic text
        info += (f"<tr><th>{e(t['rendezvous'])}</th><td>{e(t['version'])} <bdi>{rv['version']}</bdi>: "
                 f'<bdi dir="ltr">({rv["x_m"]}, {rv["y_m"]}) m</bdi></td></tr>')
    coverage = "".join(f"<tr><td>{e(t[name])}</td><td><bdi>{e(_v(report.get(key), t, '%'))}</bdi></td></tr>"
                       for name, key in (("jaafar", "coverage_pct_jaafar"), ("sfaroot", "coverage_pct_sfaroot"),
                                         ("combined", "coverage_pct_combined")))
    decisions = "".join(f"<tr><td><bdi>{d['at_s']:.1f} s</bdi></td><td><bdi>{e(d['decision'])}</bdi></td>"
                        f"<td><bdi>{e(d['reason'])}</bdi></td></tr>" for d in report["decisions"]) \
        or f"<tr><td colspan=3>{t['none']}</td></tr>"
    term = lambda s: t["terms"].get(s, s)
    semantic = "".join(f"<tr><td><bdi>{e(term(s['label']))}</bdi></td><td><bdi>{e(term(s['status']))}</bdi></td>"
                       f"<td><bdi dir=\"ltr\">({s['x_m']}, {s['y_m']}) m</bdi></td><td><bdi>{e(', '.join(s['observers']))}</bdi></td>"
                       f"<td><bdi>{e(term(s.get('source', 'simulated')))}</bdi></td></tr>"
                       for s in report["semantic_entries"]) or f"<tr><td colspan=5>{t['none']}</td></tr>"
    picture = (f'<h2>{e(t["discovered"])}</h2><img class="map" alt="{e(t["discovered"])}" '
               f'src="data:image/png;base64,{base64.b64encode(map_png).decode()}">') if map_png else ""
    limits = "".join(f"<li>{e(x)}</li>" for x in t["limits_text"])
    return f"""<!DOCTYPE html>
<html lang="{t['lang']}" dir="{t['dir']}"><head><meta charset="utf-8"><title>{e(t['title'])}</title>
<style>
body {{ font-family: "Segoe UI", "Noto Sans Arabic", "Noto Sans", Tahoma, Arial, sans-serif; margin: 28px; color: #111; }}
h1 {{ margin: 0 0 6px; font-size: 22px; }} h2 {{ font-size: 16px; margin: 22px 0 8px; }}
.banner {{ padding: 10px 12px; border-radius: 6px; margin: 10px 0; font-weight: 600; }}
.partial {{ background: #fff3cd; border: 1px solid #e0b100; }} .complete {{ background: #e3f4e8; border: 1px solid #3a9d5d; }}
.nature {{ color: #444; font-size: 13px; }}
table {{ border-collapse: collapse; width: 100%; font-size: 13px; }}
th, td {{ border: 1px solid #ccc; padding: 5px 8px; text-align: start; vertical-align: top; }}
th {{ background: #f2f2f2; width: 28%; }}
img.map {{ max-width: 100%; max-height: 420px; border: 1px solid #ccc; image-rendering: pixelated; background: #0b1220; }}
</style></head><body>
<h1>{e(t['title'])}</h1>
<p class="nature">{e(t['nature'])} <bdi>{e(REPORT_VERSION)}</bdi> · <bdi>{e(str(report.get('exploration_id')))}</bdi></p>
<div class="banner {'partial' if report['partial'] else 'complete'}" data-partial="{str(report['partial']).lower()}">{e(partial)}</div>
<h2>{e(t['run'])}</h2><table>{info}</table>
<h2>{e(t['coverage'])}</h2><table><tr><th>{e(t['layer'])}</th><th>%</th></tr>{coverage}
<tr><td>{e(t['wrong_free'])}</td><td><bdi>{e(_v(report.get('free_marked_wrongly'), t))}</bdi></td></tr></table>
{picture}
<h2>{e(t['decisions'])}</h2>{f"<p class='nature'>{e(t['log_note'])}</p>" if t['log_note'] else ""}<table><tr><th>{e(t['time'])}</th><th>{e(t['decision'])}</th><th>{e(t['reason'])}</th></tr>{decisions}</table>
<h2>{e(t['semantic'])}</h2>
<p>{e(t['persons'])}: <bdi>{e(_v(report.get('possible_persons'), t))}</bdi> · {e(t['confirmed'])}: <bdi>{e(_v(report.get('confirmed_victims'), t))}</bdi>
 · {e(t['rejected'])}: <bdi>{e(_v(report.get('rejected'), t))}</bdi></p>
<table><tr><th>{e(t['entry'])}</th><th>{e(t['status'])}</th><th>{e(t['position'])}</th><th>{e(t['observers'])}</th><th>{e(t['source'])}</th></tr>{semantic}</table>
<h2>{e(t['limits'])}</h2><ul>{limits}</ul>
</body></html>
"""


def to_pdf(html_text: str) -> bytes:
    """Chrome's own layout engine (through Playwright) shapes Arabic and lays out right to left.
    Raises RuntimeError with the reason when Playwright or Chrome is not available."""
    try:
        from playwright.sync_api import sync_playwright
    except ImportError as error:
        raise RuntimeError("PDF export needs Playwright and Google Chrome (installed with requirements-dev.txt)") from error
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(channel="chrome")
            try:
                page = browser.new_page()
                page.set_content(html_text, wait_until="load")
                return page.pdf(format="A4", print_background=True,
                                margin={"top": "14mm", "bottom": "14mm", "left": "12mm", "right": "12mm"})
            finally:
                browser.close()
    except Exception as error:  # noqa: BLE001 - reported, never a fake PDF
        raise RuntimeError(f"PDF export failed: {error}") from error
