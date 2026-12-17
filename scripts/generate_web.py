#!/usr/bin/env python3
"""Generate a self-contained static HTML sharing page in /output/index.html."""

from __future__ import annotations

import argparse
import html
import json
import os
import shutil
from datetime import datetime, timezone
from pathlib import Path

from og_image import write_favicon_ico, write_og_png

DEFAULT_CONFIG = Path("/app/config/regions.json")
DEFAULT_OUTPUT = Path("/output")
DEFAULT_SCREENSHOTS = Path(__file__).resolve().parent.parent / "screenshots"

SCREENSHOT_SPECS = (
    (
        "mtb.png",
        "MTB",
        "S DEM",
        "badge-mtb",
        "Cyklotrasy, turistické značky KČT, výrazné pěšiny, pole, vrstevnice a stínování terénu (DEM).",
        "Ukázka mapy Garmin Cyklo MTB s vrstevnicemi, DEM stínováním terénu a turistickými trasami",
    ),
    (
        "mtb_lite.png",
        "MTB Lite",
        "Lite bez DEM",
        "badge-lite",
        "Shodný obsah i styl jako MTB, ale bez stínování terénu pro nejrychlejší vykreslování.",
        "Ukázka mapy Garmin Cyklo MTB Lite bez DEM stínování terénu",
    ),
    (
        "road.png",
        "ROAD",
        "S DEM",
        "badge-road",
        "Čistá mapa pro silnici a lehký gravel – cyklotrasy a zpevněné cesty s DEM stínováním terénu.",
        "Ukázka mapy Garmin Cyklo ROAD s cyklotrasami a DEM stínováním terénu",
    ),
    (
        "road_lite.png",
        "ROAD Lite",
        "Lite bez DEM",
        "badge-lite",
        "Odlehčená silniční varianta bez stínování terénu pro okamžitou odezvu na Garmin Edge.",
        "Ukázka mapy Garmin Cyklo ROAD Lite bez DEM stínování terénu",
    ),
    (
        "gravel.png",
        "GRAVEL",
        "S DEM",
        "badge-gravel",
        "5 stupňů povrchů cest (grade1–5), fázované turistické značky, sedla, přívozy a DEM stínování.",
        "Ukázka mapy Garmin Cyklo GRAVEL s rozlišením povrchů cest a DEM stínováním",
    ),
    (
        "gravel_lite.png",
        "GRAVEL Lite",
        "Lite bez DEM",
        "badge-lite",
        "Kompletní gravel styl s povrchy cest grade1–5 bez stínování terénu.",
        "Ukázka mapy Garmin Cyklo GRAVEL Lite bez DEM stínování terénu",
    ),
)
FAVICON_DATA_URI = (
    "data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 64 64'%3E"
    "%3Crect width='64' height='64' rx='14' fill='%23171f1a'/%3E"
    "%3Cpath d='M12 46 L26 22 L38 36 L46 26 L52 46 Z' fill='%233fb950'/%3E"
    "%3Cpath d='M12 48 Q32 34 52 20' stroke='%23ec49c7' stroke-width='4' fill='none'/%3E"
    "%3C/svg%3E"
)
WEB_REGION_NAME_OVERRIDES = {
    "Cesko": "Česko",
    "Nemecko": "Německo",
    "Albanie": "Albánie",
    "Italie": "Itálie",
    "Cesko + Slovensko": "Česko + Slovensko",
    "Stredni Evropa": "Střední Evropa",
}
VARIANT_COMPARISON = (
    ("mtb", "MTB", "Horská kola, lesní stezky", "Ano (červená, modrá, zelená, žlutá)", "Základní nezpevněné", "Ano (nejdetailnější)"),
    ("mtb_lite", "MTB Lite", "MTB na starších / pomalejších Edge", "Ano", "Základní nezpevněné", "Ne (nejrychlejší)"),
    ("road", "ROAD", "Silniční kolo a lehký gravel", "Ne", "Ne", "Ano"),
    ("road_lite", "ROAD Lite", "Silniční kolo, úspora baterie", "Ne", "Ne", "Ne"),
    ("gravel", "GRAVEL", "Gravel a bikepacking", "Ano (fázovaný překryv)", "Ano (grade 1–5)", "Ano"),
    ("gravel_lite", "GRAVEL Lite", "Gravel s maximální odezvou displeje", "Ano (fázovaný překryv)", "Ano (grade 1–5)", "Ne"),
)


def format_size(size_bytes: int) -> str:
    if size_bytes >= 1024 * 1024 * 1024:
        return f"{size_bytes / (1024 ** 3):.2f} GB"
    if size_bytes >= 1024 * 1024:
        return f"{size_bytes / (1024 ** 2):.1f} MB"
    if size_bytes >= 1024:
        return f"{size_bytes / 1024:.0f} KB"
    return f"{size_bytes} B"


def _file_info(path: Path) -> dict | None:
    if not path.is_file() or path.stat().st_size == 0:
        return None
    stat = path.stat()
    dt = datetime.fromtimestamp(stat.st_mtime)
    return {
        "filename": path.name,
        "size": format_size(stat.st_size),
        "size_bytes": stat.st_size,
        "mtime": stat.st_mtime,
        "date_str": dt.strftime("%d.%m.%Y %H:%M"),
        "iso_date": dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
    }


def resolve_allowed_regions(regions: str | list[str] | None) -> list[str] | None:
    if regions is None:
        regions = os.environ.get("WEB_REGIONS") or os.environ.get("SCHEDULE_REGIONS", "cz")
    if isinstance(regions, str):
        raw = regions.strip().lower()
        if raw == "all":
            return None
        return [r.strip().lower() for r in raw.split(",") if r.strip()]
    return [r.strip().lower() for r in regions if r.strip()]


VARIANT_UI = (
    ("mtb", "MTB (.img)", "BaseCamp MTB (.zip)", "btn-mtb"),
    ("mtb_lite", "MTB Lite (.img)", "BaseCamp MTB Lite (.zip)", "btn-mtb-lite"),
    ("road", "ROAD (.img)", "BaseCamp ROAD (.zip)", "btn-road"),
    ("road_lite", "ROAD Lite (.img)", "BaseCamp ROAD Lite (.zip)", "btn-road-lite"),
    ("gravel", "GRAVEL (.img)", "BaseCamp GRAVEL (.zip)", "btn-gravel"),
    ("gravel_lite", "GRAVEL Lite (.img)", "BaseCamp GRAVEL Lite (.zip)", "btn-lite"),
)


def collect_regions(
    regions_cfg: dict,
    output_dir: Path,
    allowed_regions: list[str] | None = None,
) -> list[dict]:
    items: list[dict] = []
    for key, cfg in regions_cfg.items():
        if allowed_regions is not None and key not in allowed_regions:
            continue
        files: dict[str, dict | None] = {}
        mtimes: list[float] = []
        for var, _, _, _ in VARIANT_UI:
            img_info = _file_info(output_dir / f"{key}_{var}.img")
            bc_info = _file_info(output_dir / f"{key}_{var}_basecamp.zip")
            files[f"{var}_img"] = img_info
            files[f"{var}_bc"] = bc_info
            if img_info:
                mtimes.append(img_info["mtime"])
            if bc_info:
                mtimes.append(bc_info["mtime"])

        if not mtimes:
            continue

        max_mtime = max(mtimes)
        latest_dt = datetime.fromtimestamp(max_mtime)
        latest_str = latest_dt.strftime("%d.%m.%Y %H:%M")
        latest_iso = latest_dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

        raw_name = cfg["name"]
        web_name = WEB_REGION_NAME_OVERRIDES.get(raw_name, raw_name)
        items.append({
            "key": key,
            "name": web_name,
            "display_name": cfg["display_name"],
            "buffer_km": cfg.get("default_buffer_km", 0),
            "multi_source": len(cfg.get("geofabrik_sources") or []) > 1,
            **files,
            "updated": latest_str,
            "updated_iso": latest_iso,
        })
    return items


def _render_region_card(reg: dict) -> str:
    badges = []
    if reg["buffer_km"] > 0:
        badges.append(f'<span class="badge badge-accent">+{reg["buffer_km"]} km přesah</span>')
    if reg.get("multi_source"):
        badges.append('<span class="badge badge-accent">Více zemí</span>')
    badges.append('<span class="badge">DEM + vrstevnice</span>')
    badges.append('<span class="badge">Odbočky + povrch</span>')

    status_html = (
        f'<span class="updated">Aktualizováno: '
        f'<time datetime="{html.escape(reg["updated_iso"])}">{html.escape(reg["updated"])}</time></span>'
    )

    def btn(info: dict | None, label: str, cls: str) -> str | None:
        if not info:
            return None
        fn = html.escape(info["filename"])
        return (
            f'<a class="btn {cls}" href="{fn}" download>'
            f'<span class="btn-title">{html.escape(label)}</span>'
            f'<span class="btn-meta">{fn} • {html.escape(info["size"])}</span>'
            f"</a>"
        )

    img_buttons = [btn(reg.get(f"{var}_img"), img_label, cls) for var, img_label, _, cls in VARIANT_UI]
    bc_buttons = [btn(reg.get(f"{var}_bc"), bc_label, "btn-sec") for var, _, bc_label, _ in VARIANT_UI]
    buttons = "\n".join(b for b in (*img_buttons, *bc_buttons) if b is not None)

    border_note = f" – včetně {reg['buffer_km']}km pohraničního přesahu" if reg["buffer_km"] > 0 else ""

    return f"""
    <article class="card" id="region-{html.escape(reg['key'])}" data-region="{html.escape(reg['key'])}">
      <div class="card-head">
        <div>
          <h3>{html.escape(reg['name'])} ({html.escape(reg['key'].upper())}){html.escape(border_note)}</h3>
          <div class="badges">{''.join(badges)}</div>
        </div>
        {status_html}
      </div>
      <div class="btn-grid">
        {buttons}
      </div>
    </article>"""


def resolve_base_url(base_url: str | None = None) -> str | None:
    raw = base_url if base_url is not None else os.environ.get("WEB_BASE_URL", "")
    cleaned = raw.strip().rstrip("/")
    return cleaned or None


def _build_json_ld(
    regions: list[dict],
    base_url: str | None,
    page_title: str,
    page_desc: str,
    generated_iso: str,
) -> str:
    creator: dict = {
        "@type": "Organization",
        "name": "Garmin Cyklo",
        "url": f"{base_url}/" if base_url else "https://github.com/jacombo/garmin",
    }
    if base_url:
        creator["sameAs"] = "https://github.com/jacombo/garmin"

    datasets = []
    for reg in regions:
        distributions = []
        for var, img_label, bc_label, _ in VARIANT_UI:
            for suffix, label, fmt in (
                (f"{var}_img", img_label, "application/octet-stream"),
                (f"{var}_bc", bc_label, "application/zip"),
            ):
                info = reg.get(suffix)
                if not info:
                    continue
                fn = info["filename"]
                content_url = f"{base_url}/{fn}" if base_url else fn
                distributions.append({
                    "@type": "DataDownload",
                    "name": f"{reg['name']} – {label}",
                    "encodingFormat": fmt,
                    "contentUrl": content_url,
                    "contentSize": str(info.get("size_bytes", "")),
                })
        dataset_item: dict = {
            "@type": "Dataset",
            "name": f"{reg['display_name']} ({reg['key'].upper()})",
            "description": (
                f"Cyklistická mapa pro Garmin Edge a BaseCamp ({reg['name']}) s vrstevnicemi, "
                "povrchy cest a cyklotrasami z OpenStreetMap."
            ),
            "inLanguage": "cs",
            "license": "https://opendatacommons.org/licenses/odbl/",
            "isAccessibleForFree": True,
            "creator": creator,
            "spatialCoverage": [{"@type": "Place", "name": reg["name"]}],
            "dateModified": reg["updated_iso"],
            "distribution": distributions,
        }
        if base_url:
            dataset_item["url"] = f"{base_url}/#region-{reg['key']}"
        datasets.append(dataset_item)

    payload: dict = {
        "@context": "https://schema.org",
        "@type": "DataCatalog",
        "name": page_title,
        "description": page_desc,
        "inLanguage": "cs",
        "license": "https://opendatacommons.org/licenses/odbl/",
        "creator": creator,
        "dateModified": generated_iso,
        "dataset": datasets,
    }
    if base_url:
        payload["url"] = f"{base_url}/"
        payload["isPartOf"] = {
            "@type": "WebSite",
            "@id": f"{base_url}/#website",
            "url": f"{base_url}/",
            "name": "Garmin Cyklo Mapy CZ/SK",
            "inLanguage": "cs",
        }
    return (
        json.dumps(payload, ensure_ascii=False)
        .replace("&", "\\u0026")
        .replace("<", "\\u003c")
        .replace(">", "\\u003e")
    )


def _collect_available_screenshots(
    output_dir: Path,
    screenshots_dir: Path | None,
) -> list[tuple[str, str, str, str, str, str]]:
    """Return screenshot specs present in output_dir/screenshots or source screenshots_dir."""
    available: list[tuple[str, str, str, str, str, str]] = []
    out_shots = output_dir / "screenshots"
    for spec in SCREENSHOT_SPECS:
        fn = spec[0]
        if (out_shots / fn).is_file() or (screenshots_dir is not None and (screenshots_dir / fn).is_file()):
            available.append(spec)
    return available


def _sync_screenshots(screenshots_dir: Path | None, target_dir: Path) -> None:
    """Atomically copy available screenshot PNGs into target_dir."""
    if screenshots_dir is None or not screenshots_dir.is_dir():
        return
    sources = [screenshots_dir / spec[0] for spec in SCREENSHOT_SPECS if (screenshots_dir / spec[0]).is_file()]
    if not sources:
        return
    target_dir.mkdir(parents=True, exist_ok=True)
    for src in sources:
        dest = target_dir / src.name
        tmp = dest.with_name(f".{dest.name}.tmp")
        shutil.copy2(src, tmp)
        tmp.replace(dest)


def _render_screenshots_section(specs: list[tuple[str, str, str, str, str, str]]) -> str:
    if not specs:
        return ""
    items = []
    for fn, title, badge_label, badge_cls, desc, alt in specs:
        src = html.escape(f"screenshots/{fn}")
        items.append(
            f'<figure class="shot-card">'
            f'<div class="shot-head">'
            f'<strong>{html.escape(title)}</strong>'
            f'<span class="badge {badge_cls}">{html.escape(badge_label)}</span>'
            f"</div>"
            f'<a class="shot-link" href="{src}" target="_blank" rel="noopener noreferrer" title="Otevřít {html.escape(title)} v plném rozlišení">'
            f'<img src="{src}" alt="{html.escape(alt)}" width="1268" height="866" loading="lazy">'
            f"</a>"
            f'<figcaption class="shot-caption">{html.escape(desc)}</figcaption>'
            f"</figure>"
        )
    cards = "\n        ".join(items)
    return (
        '    <section class="panel shots-panel" aria-label="Ukázky vykreslení map">\n'
        '      <div class="shots-header">\n'
        '        <h2>Ukázky vykreslení map (GPXSee)</h2>\n'
        '        <span class="updated">Kliknutím otevřete náhled v plném rozlišení</span>\n'
        "      </div>\n"
        '      <div class="shots-grid">\n'
        f"        {cards}\n"
        "      </div>\n"
        "    </section>\n"
    )


def _render_comparison_table(regions: list[dict]) -> str:
    size_col = "Velikost (.img)"
    if regions:
        region_labels = " / ".join(r["key"].upper() for r in regions)
        size_col = f"Velikost {region_labels} (.img)"
    rows = []
    for var_key, title, audience, trails, surfaces, dem in VARIANT_COMPARISON:
        if regions:
            sizes = [
                (reg.get(f"{var_key}_img") or {}).get("size", "—")
                for reg in regions
            ]
            size_text = " / ".join(sizes)
        else:
            size_text = "—"
        rows.append(
            "<tr>"
            f"<td><strong>{html.escape(title)}</strong></td>"
            f"<td>{html.escape(audience)}</td>"
            f"<td>{html.escape(trails)}</td>"
            f"<td>{html.escape(surfaces)}</td>"
            f"<td>{html.escape(dem)}</td>"
            f"<td class=\"num\">{html.escape(size_text)}</td>"
            "</tr>"
        )
    rows_html = "\n          ".join(rows)
    return (
        '    <section class="panel table-panel" aria-label="Přehledové srovnání variant map">\n'
        "      <h2>Přehledové srovnání variant: MTB, ROAD, GRAVEL a Lite</h2>\n"
        '      <div class="table-wrap">\n'
        '        <table class="cmp-table">\n'
        "          <thead>\n"
        "            <tr>\n"
        "              <th>Varianta</th>\n"
        "              <th>Pro koho se hodí</th>\n"
        "              <th>Turistické trasy (KČT)</th>\n"
        "              <th>Povrchy cest (G1–G5)</th>\n"
        "              <th>DEM stínování terénu</th>\n"
        f"              <th>{html.escape(size_col)}</th>\n"
        "            </tr>\n"
        "          </thead>\n"
        "          <tbody>\n"
        f"          {rows_html}\n"
        "          </tbody>\n"
        "        </table>\n"
        "      </div>\n"
        "    </section>\n"
    )


def _format_human_region_list(names: list[str]) -> str:
    if not names:
        return "Česko a Slovensko"
    if len(names) == 1:
        return names[0]
    if len(names) == 2:
        return f"{names[0]} a {names[1]}"
    return ", ".join(names[:-1]) + f" a {names[-1]}"


def build_html(
    regions_cfg: dict,
    output_dir: Path,
    regions_filter: str | list[str] | None = None,
    base_url: str | None = None,
    screenshots_dir: Path | None = DEFAULT_SCREENSHOTS,
) -> str:
    allowed = resolve_allowed_regions(regions_filter)
    regions = collect_regions(regions_cfg, output_dir, allowed_regions=allowed)
    now_local = datetime.now()
    generated_at = now_local.strftime("%d.%m.%Y %H:%M")
    generated_iso = now_local.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    update_schedule = os.environ.get("WEB_UPDATE_TEXT", "denně v 02:00 UTC")
    resolved_base_url = resolve_base_url(base_url)

    region_names = ", ".join(r["name"] for r in regions)
    human_regions = _format_human_region_list([r["name"] for r in regions])
    if region_names:
        page_title = f"Cyklo mapy pro Garmin Edge a BaseCamp zdarma ({region_names}) – MTB, ROAD, GRAVEL"
        page_desc = (
            f"Zdarma denně aktualizované cyklo mapy pro Garmin Edge a BaseCamp ({region_names}). "
            "Varianty MTB, ROAD, GRAVEL a Lite z OSM s DEM a vrstevnicemi."
        )
    else:
        page_title = "Cyklo mapy pro Garmin Edge a BaseCamp zdarma (Česko, Slovensko) – MTB, ROAD, GRAVEL"
        page_desc = (
            "Zdarma denně aktualizované cyklo mapy pro Garmin Edge a BaseCamp (Česko, Slovensko). "
            "Varianty MTB, ROAD, GRAVEL a Lite z OSM s DEM a vrstevnicemi."
        )
    og_title = "Cyklo mapy pro Garmin Edge a BaseCamp zdarma – MTB, ROAD, GRAVEL"
    og_desc = (
        f"Minimalistické a rychlé OSM mapy pro {human_regions} s 50km přesahem, vrstevnicemi, "
        "DEM/LiDAR stínováním a povrchy cest. Aktualizace každý den v 02:00 UTC."
    )
    twitter_title = "Cyklo mapy pro Garmin Edge & BaseCamp zdarma (CZ/SK)"
    twitter_desc = "Denně aktualizované MTB, ROAD, GRAVEL a Lite mapy z OpenStreetMap pro Garmin Edge a BaseCamp."
    h1_text = f"Cyklo mapy pro Garmin Edge a BaseCamp zdarma ({human_regions})"
    canonical_tags = ""
    og_url_tag = ""
    og_image_url = "og-image.png"
    og_secure_tag = ""
    if resolved_base_url:
        canonical_url = html.escape(f"{resolved_base_url}/")
        canonical_tags = f'  <link rel="canonical" href="{canonical_url}">\n'
        og_url_tag = f'  <meta property="og:url" content="{canonical_url}">\n'
        og_image_url = f"{resolved_base_url}/og-image.png"
        if resolved_base_url.startswith("https://"):
            og_secure_tag = f'  <meta property="og:image:secure_url" content="{html.escape(og_image_url)}">\n'

    og_image_esc = html.escape(og_image_url)
    og_image_alt = html.escape("Cyklo mapy pro Garmin Edge a BaseCamp – MTB, ROAD, GRAVEL a Lite")
    json_ld = _build_json_ld(regions, resolved_base_url, page_title, page_desc, generated_iso)
    comparison_section = _render_comparison_table(regions)
    screenshots_section = _render_screenshots_section(_collect_available_screenshots(output_dir, screenshots_dir))

    if regions:
        cards_html = "\n".join(_render_region_card(r) for r in regions)
    else:
        cards_html = (
            '<div class="panel" style="grid-column: 1 / -1;">'
            '<p style="margin:0;color:var(--muted);">Zatím nebyly vygenerovány žádné mapy. '
            'Jakmile doběhne generování, zobrazí se zde odkazy ke stažení.</p>'
            "</div>"
        )

    return f"""<!DOCTYPE html>
<html lang="cs">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>{html.escape(page_title)}</title>
  <meta name="description" content="{html.escape(page_desc)}">
  <meta name="keywords" content="Garmin Edge mapy, OSM mapy Garmin, cyklomapy Garmin, MTB mapa, gravel mapa, BaseCamp mapy, turistické trasy Garmin, OpenStreetMap, vrstevnice Garmin">
  <meta name="robots" content="index, follow, max-image-preview:large">
  <meta name="theme-color" content="#0f1411">
  <meta name="application-name" content="Garmin Cyklo Mapy CZ/SK">
  <meta name="apple-mobile-web-app-title" content="Cyklo Mapy">
  <meta name="format-detection" content="telephone=no">
{canonical_tags}  <meta property="og:type" content="website">
  <meta property="og:locale" content="cs_CZ">
  <meta property="og:site_name" content="Garmin Cyklo Mapy CZ/SK">
  <meta property="og:title" content="{html.escape(og_title)}">
  <meta property="og:description" content="{html.escape(og_desc)}">
  <meta property="og:updated_time" content="{html.escape(generated_iso)}">
{og_url_tag}  <meta property="og:image" content="{og_image_esc}">
{og_secure_tag}  <meta property="og:image:type" content="image/png">
  <meta property="og:image:width" content="1200">
  <meta property="og:image:height" content="630">
  <meta property="og:image:alt" content="{og_image_alt}">
  <meta name="twitter:card" content="summary_large_image">
  <meta name="twitter:title" content="{html.escape(twitter_title)}">
  <meta name="twitter:description" content="{html.escape(twitter_desc)}">
  <meta name="twitter:image" content="{og_image_esc}">
  <meta name="twitter:image:alt" content="{og_image_alt}">
  <link rel="icon" href="favicon.ico" sizes="any">
  <link rel="icon" type="image/svg+xml" href="{FAVICON_DATA_URI}">
  <link rel="apple-touch-icon" href="og-image.png">
  <script type="application/ld+json">{json_ld}</script>
  <style>
    :root {{
      --bg: #0f1411;
      --surface: #171f1a;
      --surface-2: #1e2822;
      --border: #2b3a31;
      --text: #eef3ef;
      --muted: #9eb0a3;
      --mtb: #3fb950;
      --mtb-bg: rgba(63, 185, 80, 0.14);
      --road: #ec49c7;
      --road-bg: rgba(236, 73, 199, 0.14);
      --accent: #feca76;
      --radius: 14px;
    }}
    * {{ box-sizing: border-box; }}
    body {{
      margin: 0;
      font-family: system-ui, -apple-system, Segoe UI, Roboto, sans-serif;
      background: radial-gradient(circle at top right, #1b2c20 0%, var(--bg) 52%);
      color: var(--text);
      line-height: 1.55;
    }}
    .wrap {{
      max-width: 1120px;
      margin: 0 auto;
      padding: 32px 20px 64px;
    }}
    header {{
      background: linear-gradient(135deg, #1b281f, #141c17);
      border: 1px solid var(--border);
      border-radius: 18px;
      padding: 28px;
      margin-bottom: 28px;
    }}
    .eyebrow {{
      display: inline-block;
      font-size: 12px;
      font-weight: 700;
      letter-spacing: 0.08em;
      text-transform: uppercase;
      color: var(--mtb);
      background: var(--mtb-bg);
      padding: 4px 10px;
      border-radius: 999px;
      margin-bottom: 10px;
    }}
    h1 {{
      margin: 0 0 10px;
      font-size: clamp(1.6rem, 3vw, 2.3rem);
      line-height: 1.2;
    }}
    header p {{
      margin: 0;
      color: var(--muted);
      max-width: 72ch;
    }}
    .stats {{
      display: flex;
      flex-wrap: wrap;
      gap: 16px;
      margin-top: 18px;
      font-size: 0.9rem;
      color: var(--muted);
    }}
    .stats strong {{ color: var(--text); }}
    .toolbar {{
      display: flex;
      flex-wrap: wrap;
      justify-content: space-between;
      align-items: center;
      gap: 12px;
      margin-bottom: 18px;
    }}
    .toolbar h2 {{
      margin: 0;
      font-size: 1.25rem;
    }}
    .filter-group {{
      display: flex;
      gap: 8px;
    }}
    .filter-btn {{
      background: var(--surface);
      color: var(--muted);
      border: 1px solid var(--border);
      border-radius: 999px;
      padding: 6px 14px;
      font-size: 0.85rem;
      cursor: pointer;
    }}
    .filter-btn.active {{
      color: var(--text);
      border-color: var(--mtb);
      background: var(--mtb-bg);
    }}
    .grid {{
      display: grid;
      grid-template-columns: repeat(auto-fill, minmax(330px, 1fr));
      gap: 16px;
      margin-bottom: 36px;
    }}
    .card {{
      background: var(--surface);
      border: 1px solid var(--border);
      border-radius: var(--radius);
      padding: 18px;
      display: flex;
      flex-direction: column;
      gap: 14px;
    }}
    .card-empty {{
      opacity: 0.62;
    }}
    .card-head {{
      display: flex;
      justify-content: space-between;
      align-items: flex-start;
      gap: 12px;
    }}
    .card h3 {{
      margin: 0 0 8px;
      font-size: 1.15rem;
      display: flex;
      align-items: center;
      gap: 8px;
    }}
    .code {{
      font-size: 0.72rem;
      font-weight: 700;
      color: var(--muted);
      background: var(--surface-2);
      border: 1px solid var(--border);
      padding: 1px 6px;
      border-radius: 6px;
    }}
    .badges {{
      display: flex;
      flex-wrap: wrap;
      gap: 6px;
    }}
    .badge {{
      font-size: 0.74rem;
      color: var(--muted);
      background: var(--surface-2);
      padding: 2px 8px;
      border-radius: 999px;
    }}
    .badge-accent {{
      color: var(--accent);
      background: rgba(254, 202, 118, 0.12);
    }}
    .badge-mtb {{
      color: #b7f5be;
      background: var(--mtb-bg);
    }}
    .badge-road {{
      color: #fbd0f1;
      background: var(--road-bg);
    }}
    .badge-gravel {{
      color: #fde1b4;
      background: rgba(224, 159, 62, 0.15);
    }}
    .badge-lite {{
      color: #bae6fd;
      background: rgba(56, 189, 248, 0.14);
    }}
    .updated {{
      font-size: 0.76rem;
      color: var(--muted);
      white-space: nowrap;
    }}
    .btn-grid {{
      display: grid;
      grid-template-columns: 1fr 1fr;
      gap: 8px;
    }}
    .btn {{
      display: flex;
      flex-direction: column;
      min-width: 0;
      padding: 9px 12px;
      border-radius: 10px;
      text-decoration: none;
      border: 1px solid var(--border);
      transition: transform 0.12s ease, border-color 0.12s ease;
    }}
    a.btn:hover {{
      transform: translateY(-1px);
    }}
    .btn-title {{
      font-size: 0.88rem;
      font-weight: 700;
    }}
    .btn-meta {{
      font-size: 0.75rem;
      opacity: 0.82;
      overflow-wrap: anywhere;
    }}
    .btn-mtb {{
      background: var(--mtb-bg);
      border-color: rgba(63, 185, 80, 0.45);
      color: #b7f5be;
    }}
    .btn-mtb-lite {{
      background: rgba(63, 185, 80, 0.08);
      border-color: rgba(63, 185, 80, 0.35);
      border-style: dashed;
      color: #9be9a8;
    }}
    .btn-road {{
      background: var(--road-bg);
      border-color: rgba(236, 73, 199, 0.45);
      color: #fbd0f1;
    }}
    .btn-road-lite {{
      background: rgba(236, 73, 199, 0.08);
      border-color: rgba(236, 73, 199, 0.35);
      border-style: dashed;
      color: #f5b6e6;
    }}
    .btn-gravel {{
      background: rgba(224, 159, 62, 0.15);
      border-color: rgba(224, 159, 62, 0.5);
      color: #fde1b4;
    }}
    .btn-lite {{
      background: rgba(56, 189, 248, 0.14);
      border-color: rgba(56, 189, 248, 0.45);
      color: #bae6fd;
    }}
    .btn-sec {{
      background: var(--surface-2);
      color: var(--text);
    }}
    .btn-disabled {{
      background: rgba(255, 255, 255, 0.02);
      color: #65746a;
      border-style: dashed;
      cursor: default;
    }}
    .two-col {{
      display: grid;
      grid-template-columns: repeat(auto-fit, minmax(300px, 1fr));
      gap: 18px;
      margin-bottom: 28px;
    }}
    .panel {{
      background: var(--surface);
      border: 1px solid var(--border);
      border-radius: var(--radius);
      padding: 20px;
    }}
    .panel h2 {{
      margin: 0 0 12px;
      font-size: 1.1rem;
    }}
    .panel ul, .panel ol {{
      margin: 0;
      padding-left: 20px;
      color: var(--muted);
    }}
    .panel li {{ margin-bottom: 6px; }}
    .panel strong {{ color: var(--text); }}
    .warn {{
      margin-top: 12px;
      padding: 10px 12px;
      border-radius: 10px;
      background: rgba(254, 202, 118, 0.1);
      border: 1px solid rgba(254, 202, 118, 0.35);
      color: #ffe3b0;
      font-size: 0.88rem;
    }}
    .legend-grid {{
      display: grid;
      grid-template-columns: repeat(auto-fill, minmax(220px, 1fr));
      gap: 10px;
    }}
    .leg-item {{
      display: flex;
      align-items: center;
      gap: 10px;
      background: var(--surface-2);
      border: 1px solid var(--border);
      border-radius: 10px;
      padding: 8px 10px;
      font-size: 0.85rem;
    }}
    .swatch {{
      width: 48px;
      height: 22px;
      border-radius: 5px;
      background: #f8fcc8;
      border: 1px solid #444;
      position: relative;
      flex-shrink: 0;
      overflow: hidden;
    }}
    .swatch-line::after {{
      content: "";
      position: absolute;
      left: 0;
      right: 0;
      top: 50%;
      transform: translateY(-50%);
    }}
    .l-cycle::after {{ height: 4px; background: #ec49c7; border-top: 1px solid #a5338b; border-bottom: 1px solid #a5338b; }}
    .l-red::after {{ height: 4px; background: #c90000; border-top: 1px solid #8c0000; border-bottom: 1px solid #8c0000; }}
    .l-blue::after {{ height: 4px; background: #021dc1; border-top: 1px solid #011487; border-bottom: 1px solid #011487; }}
    .l-green::after {{ height: 4px; background: #399520; border-top: 1px solid #276816; border-bottom: 1px solid #276816; }}
    .l-yellow::after {{ height: 4px; background: #ffb400; border-top: 1px solid #b27d00; border-bottom: 1px solid #b27d00; }}
    .l-primary::after {{ height: 6px; background: #feca76; border-top: 1px solid #e8ad54; border-bottom: 1px solid #e8ad54; }}
    .l-sec::after {{ height: 6px; background: #ffffff; border-top: 1px solid #999999; border-bottom: 1px solid #999999; }}
    .l-track::after {{ height: 3px; background: #444444; }}
    .l-track-g2::after {{ height: 3px; background: #7a4b20; }}
    .l-track-g3::after {{ height: 3px; border-top: 3px dashed #7a4b20; }}
    .l-track-g4::after {{ height: 2px; border-top: 2px dashed #8c5a2b; }}
    .l-track-g5::after {{ height: 1px; border-top: 2px dotted #8c5a2b; }}
    .l-ferry::after {{ height: 2px; border-top: 2px dashed #0077b6; }}
    .l-path::after {{ height: 2px; border-top: 3px dashed #333333; }}
    .l-contour::after {{ height: 1px; background: #999999; }}
    .l-water::after {{ height: 2px; background: #55a4e0; }}
    .p-forest {{ background: #48fc10; }}
    .p-field {{ background: #ffff6a; }}
    .p-water {{ background: #55a4e0; }}
    .p-build {{ background: #d5d5d5; }}
    .shots-panel {{
      margin-bottom: 28px;
    }}
    .shots-header {{
      display: flex;
      flex-wrap: wrap;
      justify-content: space-between;
      align-items: baseline;
      gap: 8px 16px;
      margin-bottom: 14px;
    }}
    .shots-header h2 {{
      margin: 0;
    }}
    .shots-grid {{
      display: grid;
      grid-template-columns: repeat(auto-fit, minmax(290px, 1fr));
      gap: 14px;
    }}
    .shot-card {{
      margin: 0;
      background: var(--surface-2);
      border: 1px solid var(--border);
      border-radius: 12px;
      padding: 12px;
      display: flex;
      flex-direction: column;
      gap: 10px;
    }}
    .shot-head {{
      display: flex;
      justify-content: space-between;
      align-items: center;
      gap: 8px;
    }}
    .shot-link {{
      display: block;
      border-radius: 8px;
      overflow: hidden;
      border: 1px solid var(--border);
      text-decoration: none;
      transition: transform 0.15s ease, border-color 0.15s ease;
    }}
    .shot-link:hover {{
      transform: translateY(-2px);
      border-color: var(--mtb);
    }}
    .shot-link img {{
      display: block;
      width: 100%;
      height: auto;
      aspect-ratio: 1268 / 866;
      object-fit: cover;
    }}
    .shot-caption {{
      font-size: 0.82rem;
      color: var(--muted);
      line-height: 1.45;
    }}
    .table-panel {{
      margin-bottom: 28px;
    }}
    .table-wrap {{
      overflow-x: auto;
    }}
    .cmp-table {{
      width: 100%;
      border-collapse: collapse;
      font-size: 0.88rem;
    }}
    .cmp-table th, .cmp-table td {{
      padding: 10px 12px;
      border-bottom: 1px solid var(--border);
      text-align: left;
      vertical-align: top;
    }}
    .cmp-table th {{
      color: var(--text);
      font-weight: 700;
      background: var(--surface-2);
      white-space: nowrap;
    }}
    .cmp-table td {{
      color: var(--muted);
    }}
    .cmp-table td.num {{
      white-space: nowrap;
      color: var(--text);
      font-variant-numeric: tabular-nums;
    }}
    .faq-panel {{
      margin-top: 28px;
    }}
    .faq-grid {{
      display: grid;
      grid-template-columns: repeat(auto-fit, minmax(300px, 1fr));
      gap: 14px;
    }}
    .faq-item {{
      background: var(--surface-2);
      border: 1px solid var(--border);
      border-radius: 12px;
      padding: 14px 16px;
    }}
    .faq-item h3 {{
      margin: 0 0 6px;
      font-size: 0.98rem;
      color: var(--text);
    }}
    .faq-item p {{
      margin: 0;
      font-size: 0.86rem;
      color: var(--muted);
      line-height: 1.5;
    }}
    .changelog-panel {{
      margin-top: 28px;
    }}
    .changelog-list li {{
      margin-bottom: 8px;
    }}
    a:not(.btn):not(.shot-link) {{
      color: var(--mtb);
      text-decoration: underline;
      text-underline-offset: 3px;
    }}
    a:not(.btn):not(.shot-link):hover {{
      color: #b7f5be;
    }}
    footer {{
      text-align: center;
      color: var(--muted);
      font-size: 0.82rem;
      margin-top: 28px;
    }}
    code {{
      background: var(--surface-2);
      padding: 2px 6px;
      border-radius: 5px;
      font-size: 0.85em;
    }}
  </style>
</head>
<body>
  <div class="wrap">
    <header>
      <span class="eyebrow">Cyklo • Garmin Edge &amp; BaseCamp</span>
      <h1>{html.escape(h1_text)}</h1>
      <p>
        Stáhněte si zdarma minimalistické, denně aktualizované cyklistické mapy z OpenStreetMap pro cyklopočítače Garmin Edge a program Garmin BaseCamp (Windows i macOS).
        Pokrývají {html.escape(human_regions)} včetně 50km pohraničního přesahu a jsou dostupné ve variantách <strong>MTB</strong>, <strong>ROAD</strong>, <strong>GRAVEL</strong> a rychlejších verzích <strong>Lite</strong> bez stínování terénu (DEM).
        Díky vrstevnicím, výškovým datům (Copernicus DEM / Sonny LiDAR DTM), rozlišení povrchů cest a čistému stylu bez zbytečného balastu se mapy rychle vykreslují a šetří baterii.
      </p>
      <div class="stats">
        <span>Dostupné regiony: <strong>{len(regions)}</strong></span>
        <span>Stránka vygenerována: <strong><time datetime="{html.escape(generated_iso)}">{html.escape(generated_at)}</time></strong></span>
        <span>Aktualizace: <strong>{html.escape(update_schedule)}</strong></span>
        <span>Diskuze &amp; dotazy: <a href="https://github.com/jacombo/garmin/discussions/1" target="_blank" rel="noopener noreferrer">GitHub Discussions</a></span>
      </div>
    </header>

    <main>
      <div class="toolbar">
        <h2>Stáhnout mapy pro Garmin (.img) a BaseCamp (.zip)</h2>
      </div>

      <section class="grid" id="cards" aria-label="Dostupné mapy ke stažení">
        {cards_html}
      </section>

{comparison_section}      <section class="two-col" aria-label="Návod a přehled variant">
      <div class="panel">
        <h2>Jak nahrát mapu do Garmin Edge a BaseCamp (návod krok za krokem)</h2>
        <ol>
          <li>Stáhněte soubor <code>.img</code> (verze <strong>MTB</strong>, <strong>ROAD</strong>, <strong>GRAVEL</strong> nebo jejich odlehčenou <strong>Lite</strong> variantu).</li>
          <li>Připojte Garmin přes USB a zkopírujte soubor do složky <code>Garmin/</code> v zařízení (např. <code>Garmin/cz_mtb.img</code>).</li>
          <li>V nastavení aktivity → <em>Navigace → Mapa → Informace o mapě</em> zapněte tuto mapu a ostatní podklady vypněte.</li>
        </ol>
      </div>

      <div class="panel">
        <h2>Srovnání variant: MTB, ROAD, GRAVEL a Lite (bez DEM)</h2>
        <ul>
          <li><strong>MTB / MTB Lite</strong>: klasická terénní verze – červené/modré/zelené/žluté turistické trasy, cyklotrasy, pole, elektrické vedení a výrazné pěšiny.</li>
          <li><strong>ROAD / ROAD Lite</strong>: čistší varianta pro silnici a lehký gravel – cyklotrasy a zpevněné cesty, vynechává turistické značky, pole a dráty.</li>
          <li><strong>GRAVEL / GRAVEL Lite</strong>: vylepšená mapa s 5 stupni lesních/polních cest (<code>grade1–5</code>), fázovaným souběhem turistických značek, přívozy, sedly, cykloservisy, vlakovými zastávkami a čistším displejem.</li>
          <li><strong>Lite verze (MTB Lite, ROAD Lite, GRAVEL Lite)</strong>: totožný styl jako plná varianta, ale bez DEM stínování terénu – menší soubor a maximální rychlost vykreslování na Edge.</li>
          <li><strong>BaseCamp</strong>: rozbalte <code>_basecamp.zip</code> do <code>C:\\ProgramData\\Garmin\\Maps</code> (Windows) nebo <code>~/Library/Application Support/Garmin/Maps</code> (macOS). Všechny varianty lze mít nainstalované zároveň.</li>
        </ul>
      </div>
    </section>

{screenshots_section}    <section class="panel" aria-label="Legenda mapy">
      <h2>Legenda mapy a značení povrchů cest (OSM Grade 1–5)</h2>
      <div class="legend-grid">
        <div class="leg-item"><span class="swatch swatch-line l-cycle"></span><span>Cyklotrasa (všechny varianty)</span></div>
        <div class="leg-item"><span class="swatch swatch-line l-red"></span><span>Červená turistická (MTB / GRAVEL)</span></div>
        <div class="leg-item"><span class="swatch swatch-line l-blue"></span><span>Modrá turistická (MTB / GRAVEL)</span></div>
        <div class="leg-item"><span class="swatch swatch-line l-green"></span><span>Zelená turistická (MTB / GRAVEL)</span></div>
        <div class="leg-item"><span class="swatch swatch-line l-yellow"></span><span>Žlutá turistická (MTB / GRAVEL)</span></div>
        <div class="leg-item"><span class="swatch swatch-line l-primary"></span><span>Silnice I. třídy</span></div>
        <div class="leg-item"><span class="swatch swatch-line l-sec"></span><span>Silnice II./III. &amp; zpevněné</span></div>
        <div class="leg-item"><span class="swatch swatch-line l-track"></span><span>Nezpevněná cesta (MTB / ROAD)</span></div>
        <div class="leg-item"><span class="swatch swatch-line l-track-g2"></span><span>Štěrk G2 – pevná (GRAVEL)</span></div>
        <div class="leg-item"><span class="swatch swatch-line l-track-g3"></span><span>Suť G3 – hrubší (GRAVEL)</span></div>
        <div class="leg-item"><span class="swatch swatch-line l-track-g4"></span><span>Polňačka G4 – hlína (GRAVEL)</span></div>
        <div class="leg-item"><span class="swatch swatch-line l-track-g5"></span><span>Bláto / měkká G5 (GRAVEL)</span></div>
        <div class="leg-item"><span class="swatch swatch-line l-ferry"></span><span>Přívoz (GRAVEL)</span></div>
        <div class="leg-item"><span class="swatch swatch-line l-path"></span><span>Pěšina</span></div>
        <div class="leg-item"><span class="swatch swatch-line l-contour"></span><span>Vrstevnice</span></div>
        <div class="leg-item"><span class="swatch p-forest"></span><span>Les</span></div>
        <div class="leg-item"><span class="swatch p-field"></span><span>Pole (MTB / GRAVEL)</span></div>
        <div class="leg-item"><span class="swatch p-water"></span><span>Vodní plocha / tok</span></div>
        <div class="leg-item"><span class="swatch p-build"></span><span>Zástavba a budovy</span></div>
      </div>
    </section>

    <section class="panel faq-panel" aria-label="Časté dotazy a kompatibilita">
      <h2>Časté dotazy a kompatibilita se zařízeními Garmin</h2>
      <div class="faq-grid">
        <div class="faq-item">
          <h3>Které modely Garmin jsou podporovány?</h3>
          <p>Mapy fungují na cyklopočítačích s podporou <code>.img</code> map a dostatečnou volnou pamětí (např. Garmin Edge 530/540/830/840/1030/1040/1050 a Edge Explore 2). Starší přístroje s malou interní pamětí kolem 100 MB (např. Edge 520) celé soubory CZ/SK nepojmou. Zkušenosti s konkrétním modelem můžete sdílet v <a href="https://github.com/jacombo/garmin/discussions/1" target="_blank" rel="noopener noreferrer">GitHub Discussions</a>.</p>
        </div>
        <div class="faq-item">
          <h3>Proč zvolit verzi Lite místo plné verze s DEM?</h3>
          <p>Varianty Lite mají shodný vzhled, cesty i vrstevnice jako plné verze, ale bez vkládání DEM stínování terénu. Výsledný soubor je menší, mapa se na displeji Edge vykresluje znatelně rychleji a šetří baterii; výškový profil trasy a ClimbPro fungují i nadále z dat nahrané trasy nebo interní DEM mapy.</p>
        </div>
        <div class="faq-item">
          <h3>Proč jsou názvy odboček a povrchů bez diakritiky?</h3>
          <p>Názvy typu <code>Modra, Pesina</code>, <code>Zelena, Sut</code> nebo <code>Polnacka</code> jsou záměrně bez diakritiky (kódování Latin1), aby se na všech generacích navigací Garmin zobrazovaly čistě a bez rozbitých znaků.</p>
        </div>
        <div class="faq-item">
          <h3>Jak předejít zamrzání nebo překryvu map?</h3>
          <p>V nastavení zvoleného profilu aktivity (<em>Navigace → Mapa → Informace o mapě</em>) mějte v daný okamžik zapnutou pouze jednu cyklo mapu a původní mapu regionu (např. Garmin TopoActive) i další varianty z tohoto webu vypněte, jinak může docházet k pomalému vykreslování nebo konfliktům při výpočtu trasy.</p>
        </div>
        <div class="faq-item">
          <h3>Jak mapu v Garminu aktualizovat?</h3>
          <p>Aktualizace v zařízení neprobíhá automaticky. Kdykoli si zde stáhněte čerstvý soubor <code>.img</code> (generovaný automaticky každý den v 02:00 UTC) a přes USB jej přepište ve složce <code>Garmin/</code>.</p>
        </div>
      </div>
    </section>

    <section class="panel changelog-panel" aria-label="Historie úprav a zdrojová data">
      <h2>Historie úprav a zdrojová data</h2>
      <ul class="changelog-list">
        <li><strong>Prosinec 2026:</strong> Oprava automatického stahování Copernicus DEM GLO-30 dlaždic (plné mapy znovu obsahují DEM stínování terénu i vrstevnice), přidání náhledů GPXSee a optimalizace pro denní generování CZ a SK.</li>
        <li><strong>Styl GRAVEL &amp; GRAVEL Lite:</strong> Rozlišení 5 úrovní polních/lesních cest (<code>grade1–5</code>), fázovaný nepřekrývající se souběh KČT turistických značek, přívozy a bikepackingové POI.</li>
        <li><strong>Lite varianty &amp; BaseCamp:</strong> Přidány odlehčené varianty <code>mtb_lite</code>, <code>road_lite</code> a <code>gravel_lite</code> bez DEM a kompletní podpora BaseCamp <code>_basecamp.zip</code> archivů.</li>
        <li><strong>Zdrojová data:</strong> OpenStreetMap (ODbL), výškový model Copernicus DEM GLO-30 / Sonny LiDAR DTM (CC BY 4.0), adresní hranice <code>bounds-latest</code>.</li>
      </ul>
    </section>
    </main>

    <footer>
      Mapová data © přispěvatelé OpenStreetMap (ODbL) • Výšková data Copernicus DEM GLO-30 / Sonny LiDAR DTM (CC BY 4.0) • <a href="https://github.com/jacombo/garmin/discussions/1" target="_blank" rel="noopener noreferrer">Diskuze &amp; zpětná vazba</a>
    </footer>
  </div>
</body>
</html>
"""


def _write_atomic(target: Path, content: str) -> Path:
    tmp = target.with_name(f".{target.name}.tmp")
    tmp.write_text(content, encoding="utf-8")
    tmp.replace(target)
    return target


def write_sharing_page(
    config_path: Path = DEFAULT_CONFIG,
    output_dir: Path = DEFAULT_OUTPUT,
    regions: str | list[str] | None = None,
    base_url: str | None = None,
    screenshots_dir: Path | None = DEFAULT_SCREENSHOTS,
) -> Path:
    regions_cfg = json.loads(config_path.read_text(encoding="utf-8"))
    output_dir.mkdir(parents=True, exist_ok=True)
    resolved_base_url = resolve_base_url(base_url)

    _sync_screenshots(screenshots_dir, output_dir / "screenshots")
    html_text = build_html(
        regions_cfg,
        output_dir,
        regions_filter=regions,
        base_url=resolved_base_url,
        screenshots_dir=screenshots_dir,
    )
    target = _write_atomic(output_dir / "index.html", html_text)
    write_og_png(output_dir / "og-image.png")
    write_favicon_ico(output_dir / "favicon.ico")

    robots_lines = ["User-agent: *", "Allow: /"]
    if resolved_base_url:
        allowed = resolve_allowed_regions(regions)
        collected_regions = collect_regions(regions_cfg, output_dir, allowed_regions=allowed)
        robots_lines.append(f"Sitemap: {resolved_base_url}/sitemap.xml")
        lastmod_iso = (
            max(r["updated_iso"][:10] for r in collected_regions)
            if collected_regions
            else datetime.now(timezone.utc).strftime("%Y-%m-%d")
        )
        sitemap_xml = (
            '<?xml version="1.0" encoding="UTF-8"?>\n'
            '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
            "  <url>\n"
            f"    <loc>{html.escape(resolved_base_url)}/</loc>\n"
            f"    <lastmod>{lastmod_iso}</lastmod>\n"
            "    <changefreq>daily</changefreq>\n"
            "    <priority>1.0</priority>\n"
            "  </url>\n"
            "</urlset>\n"
        )
        _write_atomic(output_dir / "sitemap.xml", sitemap_xml)
    _write_atomic(output_dir / "robots.txt", "\n".join(robots_lines) + "\n")

    print(f"[web] Updated sharing page: {target}")
    return target


def main() -> int:
    parser = argparse.ArgumentParser(description="Generate static HTML sharing page for Garmin maps")
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument(
        "--regions",
        default=None,
        help="Comma-separated region keys or 'all' (default: $WEB_REGIONS / $SCHEDULE_REGIONS / cz)",
    )
    parser.add_argument(
        "--base-url",
        default=None,
        help="Public base URL for canonical, Open Graph, and sitemap.xml (default: $WEB_BASE_URL)",
    )
    args = parser.parse_args()
    write_sharing_page(
        config_path=args.config,
        output_dir=args.output_dir,
        regions=args.regions,
        base_url=args.base_url,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
