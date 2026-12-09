#!/usr/bin/env python3
"""Generate a self-contained static HTML sharing page in /output/index.html."""

from __future__ import annotations

import argparse
import html
import json
import os
from datetime import datetime
from pathlib import Path

DEFAULT_CONFIG = Path("/app/config/regions.json")
DEFAULT_OUTPUT = Path("/output")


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
    return {
        "filename": path.name,
        "size": format_size(stat.st_size),
        "mtime": stat.st_mtime,
        "date_str": datetime.fromtimestamp(stat.st_mtime).strftime("%d.%m.%Y %H:%M"),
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


def collect_regions(
    regions_cfg: dict,
    output_dir: Path,
    allowed_regions: list[str] | None = None,
) -> list[dict]:
    items: list[dict] = []
    for key, cfg in regions_cfg.items():
        if allowed_regions is not None and key not in allowed_regions:
            continue
        mtb_img = _file_info(output_dir / f"{key}_mtb.img")
        road_img = _file_info(output_dir / f"{key}_road.img")
        gravel_img = _file_info(output_dir / f"{key}_gravel.img")
        gravel_lite_img = _file_info(output_dir / f"{key}_gravel_lite.img")
        mtb_bc = _file_info(output_dir / f"{key}_mtb_basecamp.zip")
        road_bc = _file_info(output_dir / f"{key}_road_basecamp.zip")
        gravel_bc = _file_info(output_dir / f"{key}_gravel_basecamp.zip")
        gravel_lite_bc = _file_info(output_dir / f"{key}_gravel_lite_basecamp.zip")

        mtimes = [
            f["mtime"]
            for f in (mtb_img, road_img, gravel_img, gravel_lite_img, mtb_bc, road_bc, gravel_bc, gravel_lite_bc)
            if f
        ]
        if not mtimes:
            continue

        latest_str = datetime.fromtimestamp(max(mtimes)).strftime("%d.%m.%Y %H:%M")

        items.append({
            "key": key,
            "name": cfg["name"],
            "display_name": cfg["display_name"],
            "buffer_km": cfg.get("default_buffer_km", 0),
            "multi_source": len(cfg.get("geofabrik_sources") or []) > 1,
            "mtb_img": mtb_img,
            "road_img": road_img,
            "gravel_img": gravel_img,
            "gravel_lite_img": gravel_lite_img,
            "mtb_bc": mtb_bc,
            "road_bc": road_bc,
            "gravel_bc": gravel_bc,
            "gravel_lite_bc": gravel_lite_bc,
            "updated": latest_str,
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

    status_html = f'<span class="updated">Aktualizováno: {html.escape(reg["updated"])}</span>'

    def btn(info: dict | None, label: str, cls: str) -> str | None:
        if not info:
            return None
        fn = html.escape(info["filename"])
        return (
            f'<a class="btn {cls}" href="{fn}" download>'
            f'<span class="btn-title">{html.escape(label)}</span>'
            f'<span class="btn-meta">{html.escape(info["size"])}</span>'
            f"</a>"
        )

    buttons = "\n".join(
        b
        for b in (
            btn(reg["mtb_img"], "MTB (.img)", "btn-mtb"),
            btn(reg["road_img"], "ROAD (.img)", "btn-road"),
            btn(reg["gravel_img"], "GRAVEL (.img)", "btn-gravel"),
            btn(reg["gravel_lite_img"], "GRAVEL Lite (.img)", "btn-lite"),
            btn(reg["mtb_bc"], "BaseCamp MTB (.zip)", "btn-sec"),
            btn(reg["road_bc"], "BaseCamp ROAD (.zip)", "btn-sec"),
            btn(reg["gravel_bc"], "BaseCamp GRAVEL (.zip)", "btn-sec"),
            btn(reg["gravel_lite_bc"], "BaseCamp GRAVEL Lite (.zip)", "btn-sec"),
        )
        if b is not None
    )

    return f"""
    <article class="card" data-region="{html.escape(reg['key'])}">
      <div class="card-head">
        <div>
          <h3>{html.escape(reg['name'])} <span class="code">{html.escape(reg['key'].upper())}</span></h3>
          <div class="badges">{''.join(badges)}</div>
        </div>
        {status_html}
      </div>
      <div class="btn-grid">
        {buttons}
      </div>
    </article>"""


def build_html(
    regions_cfg: dict,
    output_dir: Path,
    regions_filter: str | list[str] | None = None,
) -> str:
    allowed = resolve_allowed_regions(regions_filter)
    regions = collect_regions(regions_cfg, output_dir, allowed_regions=allowed)
    generated_at = datetime.now().strftime("%d.%m.%Y %H:%M")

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
  <title>CykloPRO – Mapové podklady pro Garmin Edge</title>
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
    }}
    .btn-mtb {{
      background: var(--mtb-bg);
      border-color: rgba(63, 185, 80, 0.45);
      color: #b7f5be;
    }}
    .btn-road {{
      background: var(--road-bg);
      border-color: rgba(236, 73, 199, 0.45);
      color: #fbd0f1;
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
      <span class="eyebrow">CykloPRO • Garmin Edge &amp; BaseCamp</span>
      <h1>Minimalistické mapové podklady pro cyklisty</h1>
      <p>
        Přehledné mapy bez zbytečného balastu pro rychlé vykreslování, delší výdrž baterie a jasné odbočky včetně povrchu cesty
        (např. <code>Modra, Pesina</code>, <code>Zelena, Sut</code>, <code>Polnacka</code>).
        Obsahují cyklotrasy, výškový model terénu (DEM), vrstevnice a pro Česko a Slovensko i 50km příhraniční přesah.
      </p>
      <div class="stats">
        <span>Dostupné regiony: <strong>{len(regions)}</strong></span>
        <span>Stránka vygenerována: <strong>{html.escape(generated_at)}</strong></span>
        <span>Aktualizace: <strong>denně v 01:00</strong></span>
      </div>
    </header>

    <div class="toolbar">
      <h2>Stáhnout mapy</h2>
    </div>

    <section class="grid" id="cards">
      {cards_html}
    </section>

    <section class="two-col">
      <div class="panel">
        <h2>Jak nahrát mapu do Garminu</h2>
        <ol>
          <li>Stáhněte soubor <code>.img</code> (verze <strong>MTB</strong> nebo <strong>ROAD</strong>).</li>
          <li>Připojte Garmin přes USB a zkopírujte soubor do složky <code>Garmin/</code> v zařízení (např. <code>Garmin/cz_mtb.img</code>).</li>
          <li>V nastavení aktivity → <em>Navigace → Mapa → Informace o mapě</em> zapněte tuto mapu a ostatní podklady vypněte.</li>
        </ol>
        <div class="warn">
          <strong>Tip pro navigaci:</strong> Nezapínejte volbu <em>„Vyhnout se hlavním silnicím“</em>. Mapa sama preferuje cyklotrasy a klidné cesty – tato volba by je mohla vyřadit.
        </div>
      </div>

      <div class="panel">
        <h2>Varianty map &amp; BaseCamp</h2>
        <ul>
          <li><strong>MTB</strong>: klasická terénní verze – červené/modré/zelené/žluté turistické trasy, cyklotrasy, pole, elektrické vedení a výrazné pěšiny.</li>
          <li><strong>ROAD</strong>: čistší varianta pro silnici a lehký gravel – cyklotrasy a zpevněné cesty, vynechává turistické značky, pole a dráty.</li>
          <li><strong>GRAVEL</strong>: vylepšená mapa s 5 stupni lesních/polních cest (<code>grade1–5</code>), fázovaným souběhem turistických značek, přívozy, sedly, cykloservisy, vlakovými zastávkami a čistším displejem.</li>
          <li><strong>GRAVEL Lite</strong>: totožný styl jako GRAVEL, ale bez DEM stínování terénu – menší soubor a maximální rychlost vykreslování na Edge.</li>
          <li><strong>BaseCamp</strong>: rozbalte <code>_basecamp.zip</code> do <code>C:\\ProgramData\\Garmin\\Maps</code> (Windows) nebo <code>~/Library/Application Support/Garmin/Maps</code> (macOS). Všechny varianty lze mít nainstalované zároveň.</li>
        </ul>
      </div>
    </section>

    <section class="panel">
      <h2>Legenda mapy</h2>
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

    <footer>
      Mapová data © přispěvatelé OpenStreetMap (ODbL) • Výšková data Copernicus DEM GLO-30 / Sonny LiDAR DTM (CC BY 4.0)
    </footer>
  </div>
</body>
</html>
"""


def write_sharing_page(
    config_path: Path = DEFAULT_CONFIG,
    output_dir: Path = DEFAULT_OUTPUT,
    regions: str | list[str] | None = None,
) -> Path:
    regions_cfg = json.loads(config_path.read_text(encoding="utf-8"))
    output_dir.mkdir(parents=True, exist_ok=True)
    html_text = build_html(regions_cfg, output_dir, regions_filter=regions)
    target = output_dir / "index.html"
    tmp = output_dir / ".index.html.tmp"
    tmp.write_text(html_text, encoding="utf-8")
    tmp.replace(target)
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
    args = parser.parse_args()
    write_sharing_page(config_path=args.config, output_dir=args.output_dir, regions=args.regions)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
