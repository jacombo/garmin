# Garmin Cyklo – Docker generátor cyklistických map

Kontejnerizovaný generátor minimalistických cyklistických map pro Garmin Edge a BaseCamp, postavený nad OpenStreetMap, `osmium-tool`, `pyhgtmap`, `splitter` a `mkgmap`.

## Co mapy umí (všechny PRO funkce)

- **Šest variant (`MTB`, `ROAD`, `GRAVEL` a jejich odlehčené verze `MTB Lite`, `ROAD Lite`, `GRAVEL Lite`)** s oddělenými Family ID a Tile ID – v BaseCampu i na zařízení je lze mít nainstalované současně:
  - **MTB / MTB Lite**: cyklotrasy, červená/modrá/zelená/žlutá turistická značka (KČT + `osmc:symbol`), vrstevnice, pole, elektrické vedení, výrazné pěšiny.
  - **ROAD / ROAD Lite**: minimalistická verze pro silnici a lehký gravel – cyklotrasy, vrstevnice, bez turistických tras, polí a elektrického vedení, tenké pěšiny.
  - **GRAVEL / GRAVEL Lite**: vylepšená mapa s 5 vizuálními úrovněmi lesních/polních cest (`tracktype=grade1..5` + `smoothness`), fázovaným nepřekrývajícím se souběhem turistických tras, přívozy (`route=ferry`), ochranou před těžkým `mtb:scale`/`sac_scale`, bikepackingovými POI (horská sedla, cykloservisy/pumpičky, vlakové zastávky), přehlednějším oddálením a méně rušivými štítky cest.
  - **Lite varianty (`mtb_lite`, `road_lite`, `gravel_lite`)**: shodný styl jako plné verze, ale bez vkládání DEM stínování terénu – menší `.img` soubor a maximální rychlost vykreslování na Edge (lze spustit souhrnně přes `--variant lite` nebo `--variant all`).
- **Rozšířené hlášení odboček**: názvy cest obsahují značení trasy a povrch (`Modra, Pesina`, `Zelena, Sut`, `Polnacka`, `Cyklo 12, Asfalt` atd.).
- **Prioritizace cyklotras při navigaci**: cyklotrasy a klidné cesty mají vyšší směrovací třídu, silnice I. třídy jsou potlačené a dálnice jsou pro kolo zakázané (v Garminu **nezapínejte** volbu *„Vyhnout se hlavním silnicím“*).
- **Příhraniční přesah ~50 km**: u Česka (`cz`) a Slovenska (`sk`) se automaticky stáhnou sousední regiony, oříznou na polygon s 50 km bufferem a sloučí.
- **Výškový model (DEM) + vrstevnice**: výšková data se automaticky stahují z **Copernicus DEM GLO-30** (převod do `.hgt`), nebo můžete do `./data/hgt/` vložit přesné LiDAR `.hgt` soubory od **Sonnyho** (`sonny.4lima.de`) – lokální soubory mají vždy přednost.
- **Minimalistická paleta a ikony**: vysoký kontrast na displejích Garmin Edge (krémové pozadí `#f8fcc8`, jasně zelené lesy `#48fc10`, barevně oddělené cyklotrasy a turistické značky podél cest, 9 přehledných kategorií POI: voda, obchod, občerstvení, ubytování, přístřešek, WC, lékárna, bankomat, nabíjení elektrokol).
- **Podporované regiony**: `cz`, `sk`, `de`, `pl`, `at`, `si`, `al`, `it`, `ma`, kombinované **`czsk`** (Česko + Slovensko + 50 km přesah) a **`ce`** (Střední Evropa: CZ, SK, AT, SI, HU, Bavorsko, Sasko, SV Itálie, Chorvatsko) – nebo `all`.

## Rychlý start (Docker)

### 1. Sestavení image
```bash
docker compose build
```

### 2. Vygenerování map pro Česko (+50 km přesah, MTB + ROAD + BaseCamp)
```bash
docker compose run --rm garmin-maps --region cz --variant both --basecamp
```

Výstup najdete ve složce `./output/`:
- `cz_mtb.img` – zkopírujte do `Garmin/` v zařízení (např. jako `cz_mtb.img`)
- `cz_road.img` – zkopírujte do `Garmin/` v zařízení
- `cz_mtb_basecamp.zip`, `cz_road_basecamp.zip` – rozbalte do `C:\ProgramData\Garmin\Maps` (Windows) nebo `~/Library/Application Support/Garmin/Maps` (macOS)

### 3. Automatické denní generování map v 1:00 ráno

Služba `garmin-scheduler` v `docker-compose.yml` běží na pozadí a každý den v **01:00** (`TZ=Europe/Prague`) stáhne čerstvé OSM podklady (`--refresh`) a přegeneruje mapy pro výchozí region `cz` (MTB + ROAD + BaseCamp, včetně 50km příhraničního přesahu). Vrstevnice zůstávají nacachované, pokud nepřidáte `--refresh-contours`.

```bash
# Spuštění automatického plánovače na pozadí
docker compose up -d

# Sledování logů
docker compose logs -f garmin-scheduler

# Okamžité testovací spuštění při startu kontejneru (pro velké regiony doporučeno JAVA_XMX=8G)
JAVA_XMX=8G RUN_ON_START=true docker compose up -d
```

Volitelné proměnné prostředí pro `garmin-scheduler`:
- `SCHEDULE_TIME` (výchozí `01:00`), `TZ` (výchozí `Europe/Prague`)
- `SCHEDULE_REGIONS` (výchozí `cz`, nebo např. `cz,sk` či `all`)
- `SCHEDULE_VARIANT` (`all`, `both`, `lite`, `mtb`, `road`, `gravel`, `mtb_lite`, `road_lite`, `gravel_lite`, výchozí `all` v `docker-compose.yml`)
- `SCHEDULE_WITH_BOUNDS` (`true`/`false`, výchozí `true` v `docker-compose.yml` pro vyhledávání adres)
- `SCHEDULE_BASECAMP` (`true`/`false`, výchozí `true`)
- `LOW_DISK` (`true`/`false`, výchozí `true` v `docker-compose.yml` – po zpracování smaže stažené `.osm.pbf` soubory z `./data/osm/` a průběžně čistí pracovní adresáře)
- `RUN_ON_START` (`true`/`false`, výchozí `false`)

### 4. Webová stránka pro sdílení map

Po každém vygenerování mapy (i při startu plánovače) se automaticky aktualizuje statická stránka `./output/index.html` s odkazy na stažení všech vygenerovaných `.img` a BaseCamp `.zip` souborů, velikostí, datem aktualizace, legendou a návodem.

Při spuštění `docker compose up -d` zpřístupňuje přímo služba `garmin-scheduler` (vestavěný Python HTTP server, bez potřeby dalšího nginx kontejneru) složku `./output/` na portu `6000` (lze změnit přes `WEB_PORT` nebo vypnout přes `WEB_ENABLED=false`):

```bash
# Spuštění plánovače + webu pro sdílení na http://localhost:6000
docker compose up -d

# Pouze přegenerovat HTML stránku podle aktuálních souborů v ./output/
docker compose run --rm garmin-maps --web-only
```

### Další příklady použití

```bash
# Seznam všech předkonfigurovaných regionů
docker compose run --rm garmin-maps --list-regions

# Pouze MTB verze Slovenska s 50km přesahem
docker compose run --rm garmin-maps --region sk --variant mtb

# Rakousko s 10m vrstevnicemi a UTF-8 diakritikou (pro novější Garmin Edge)
docker compose run --rm garmin-maps --region at --contour-step 10 --unicode

# Větší regiony (Německo, Itálie) – zvyšte paměť pro Java VM
JAVA_XMX=8G docker compose run --rm garmin-maps --region it --variant road

# Vynutit nové stažení OSM dat (vrstevnice zůstanou nacachované; pro přegenerování vrstevnic přidejte --refresh-contours)
docker compose run --rm garmin-maps --region cz --variant both --refresh
```

## GitHub Actions & kopírování na web server

Workflow [.github/workflows/build-maps.yml](.github/workflows/build-maps.yml) běží automaticky **každý den v 02:00 UTC** (`cron: "0 2 * * *"`) i ručně přes `workflow_dispatch`. Staví regiony paralelně, cachuje Docker vrstvy + DEM/vrstevnice, nahrává mapy do GitHub Release (`latest`) a po nastavení následujících **Repository Secrets** v GitHubu je včetně vygenerovaného `index.html` automaticky zkopíruje přes SSH (`rsync`, případně fallback `scp`) na váš web server:

- `WEB_HOST` – doména nebo IP serveru
- `WEB_USER` – SSH uživatel
- `WEB_SSH_KEY` – privátní SSH klíč pro nasazení
- `WEB_PATH` – cílový adresář na serveru (např. `/var/www/garmin`)
- `WEB_PORT` *(volitelné)* – SSH port (výchozí `22`)
- `WEB_KNOWN_HOSTS` *(volitelné)* – veřejný host key serveru (`ssh-keyscan -H <host>`)
- `WEB_BASE_URL` *(volitelné)* – veřejná URL webu (např. `https://mapy.vasedomena.cz`) pro `canonical`, Open Graph / Twitter náhled (`og-image.png`) a `sitemap.xml`

Pokud některý ze 4 povinných secretů chybí, krok nasazení na web se bezpečně přeskočí a zůstane jen GitHub Release.

## Vlastní výšková data (Sonny LiDAR DTM)

Pokud chcete použít LiDAR `.hgt` soubory z [sonny.4lima.de](https://sonny.4lima.de/) místo automatického Copernicus GLO-30:
1. Rozbalte `.hgt` soubory (např. `N50E014.hgt`, `N49E016.hgt`...) do složky `./data/hgt/`.
2. Pokud chcete přegenerovat vrstevnice ze Sonnyho dat, smažte cache ve `./data/contours/` nebo přidejte `--refresh-contours`.

## Struktura projektu

- [Dockerfile](Dockerfile) – Debian Bookworm + OpenJDK 17, `osmium-tool`, `gdal-bin`, `pyhgtmap`, `splitter-r654`, `mkgmap-r4924`
- [docker-compose.yml](docker-compose.yml) – služby `garmin-scheduler` (denní běh v 01:00 + vestavěný web pro sdílení na portu 6000) a `garmin-maps` (ruční spuštění)
- [config/regions.json](config/regions.json) – definice regionů, sousedů pro 50km přesah a Family/Map ID
- [scripts/entrypoint.py](scripts/entrypoint.py) – hlavní orchestrátor buildu
- [scripts/scheduler.py](scripts/scheduler.py) – denní plánovač pro Docker (`01:00`)
- [scripts/generate_web.py](scripts/generate_web.py) – generátor statické HTML stránky `./output/index.html` pro sdílení map
- [scripts/geo_utils.py](scripts/geo_utils.py) – 50km bufferování `.poly` polygonů a stahování/konverze DEM `.hgt`
- [scripts/generate_typ.py](scripts/generate_typ.py) – generátor TYP souborů (barvy, offsetové linie tras, 18×18 POI ikony)
- [styles/mtb/](styles/mtb/lines), [styles/road/](styles/road/lines) & [styles/gravel/](styles/gravel/lines) – `mkgmap` styly pro MTB, ROAD a GRAVEL / GRAVEL Lite
- [.github/workflows/build-maps.yml](.github/workflows/build-maps.yml) – denní GitHub Actions workflow (`02:00 UTC`) s paralelním buildem, cache a nasazením na web server

## Licence dat

Mapová data © přispěvatelé [OpenStreetMap](https://www.openstreetmap.org/copyright) (ODbL). Výšková data Copernicus DEM GLO-30 (ESA / Copernicus) nebo Sonny DTM (CC BY 4.0).
