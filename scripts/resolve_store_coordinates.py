"""Freeze store coordinates: official locator links first, validated address geocoding second.

Run: .venv/bin/python scripts/resolve_store_coordinates.py
Writes data/processed/store_coordinates_resolved.json (the only output).
Official rows bind to retained HTML by SHA-256. Geocoded rows record the
exact query/provider/result; they are approximate and labelled as such.
"""
import hashlib
import html as html_lib
import json
import re
import time
import unicodedata
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

from bs4 import BeautifulSoup

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'data/processed/store_coordinates_resolved.json'
CANDIDATES = ROOT / 'data/processed/morocco_store_candidates.csv'
UA = {'User-Agent': 'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/120 Safari/537.36'}
GEO_UA = {'User-Agent': 'SoumIQ-capstone/1.0 (educational project; contact via repository)'}
GENERIC = {'avenue', 'boulevard', 'rue', 'route', 'quartier', 'lotissement', 'lot', 'residence', 'immeuble',
           'angle', 'pres', 'derriere', 'devant', 'face', 'centre', 'center', 'shopping', 'magasin', 'store',
           'maroc', 'morocco', 'ville', 'nouvelle', 'ancienne', 'premier', 'premiere', 'etage', 'rc', 'appartement'}


def fold(text):
    return ''.join(c for c in unicodedata.normalize('NFKD', text or '') if not unicodedata.combining(c)).casefold()


def tokens(text):
    words = re.findall(r'[a-z0-9]+', fold(text))
    return {w for w in words if len(w) > 2 and not w.isdigit() and w not in GENERIC}


def sha256(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def get(url, headers=UA, timeout=20):
    request = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return response.geturl(), response.read()


def slug_parts(text):
    return fold(text).strip()


def load_candidates():
    import csv
    with CANDIDATES.open(encoding='utf-8-sig', newline='') as stream:
        return list(csv.DictReader(stream))


def best_match(candidates, retailer_names, city, address):
    pool = [c for c in candidates if fold(c['retailer_name']) in retailer_names]
    want_city, want_addr = tokens(city), tokens(address)
    scored = []
    for c in pool:
        score = 3 * len(want_addr & tokens(c['address']))
        if fold(c['city']) == fold(city) or want_city & tokens(c['city']):
            score += 4
        scored.append((score, c))
    scored.sort(key=lambda item: item[0], reverse=True)
    if not scored or scored[0][0] < 6 or (len(scored) > 1 and scored[0][0] == scored[1][0]):
        return None
    return scored[0][1]


def resolve_goo(short_url):
    final, _ = get(short_url)
    marker = re.search(r'!3d(-?\d+\.\d+)!4d(-?\d+\.\d+)', final)
    if not marker:
        return None
    return float(marker.group(1)), float(marker.group(2)), final


def official_rows(candidates, now):
    rows = []
    # Electro Bousfiha: retained locator, one Google short link per branch block.
    page = ROOT / 'data/raw/store_coordinate_review/2026-12-04/electro_bousfiha_locator.html'
    soup = BeautifulSoup(page.read_bytes(), 'html.parser')
    digest = sha256(page)
    for link in soup.select('a[href*="maps.app.goo.gl"]'):
        node = link
        block_text = ''
        for _ in range(8):
            node = node.parent
            if node is None:
                break
            block_text = node.get_text(' ', strip=True)
            if len(block_text) > 40:
                break
        city_match = re.search(r'\b(MEKNÈS|FÈS|CASABLANCA|TANGER|DAR BOUAZZA|MARRAKECH|RABAT|AL OULFA)\b', block_text, re.I)
        if not city_match:
            continue
        city = city_match.group(1).title().replace('Al Oulfa', 'Casablanca')
        resolved = resolve_goo(link['href'])
        if not resolved:
            continue
        lat, lon, final = resolved
        candidate = best_match(candidates, {'electro bousfiha'}, city, block_text)
        rows.append(dict(store_id=candidate['store_id'] if candidate else f"bousfiha_{slug_parts(city)}_{slug_parts(block_text)[:18]}",
                         retailer_name='Electro Bousfiha', city=city, latitude=lat, longitude=lon,
                         basis='official_link_marker', source_url='https://electrobousfiha.com/content/7-nos-magasins',
                         map_url=final, evidence_path=str(page.relative_to(ROOT)), evidence_sha256=digest,
                         checked_at_utc=now, query=link['href']))
    # Aswak Assalam: store <option data-lat data-lng data-content="...">.
    page = ROOT / 'data/raw/store_locators_20261214/aswakassalam.html'
    soup = BeautifulSoup(page.read_bytes(), 'html.parser')
    digest = sha256(page)
    for option in soup.select('option[data-lat][data-lng]'):
        content = BeautifulSoup(html_lib.unescape(option.get('data-content', '')), 'html.parser')
        strong = content.strong.get_text(' ', strip=True) if content.strong else ''
        address = content.get_text(' ', strip=True).replace(strong, '').strip()
        city = strong.split()[0] if strong else ''
        candidate = best_match(candidates, {'aswak assalam'}, city, address)
        if not candidate:
            continue
        rows.append(dict(store_id=candidate['store_id'], retailer_name=candidate['retailer_name'],
                         city=candidate['city'], latitude=float(option['data-lat']), longitude=float(option['data-lng']),
                         basis='retailer_data_coord', source_url='https://aswakassalam.com/nos-magasins/',
                         evidence_path=str(page.relative_to(ROOT)), evidence_sha256=digest,
                         checked_at_utc=now))
    # Electro Univers Store JSON-LD (single Marrakech magasin).
    page = ROOT / 'data/raw/store_locators_20261214/electrounivers.html'
    soup = BeautifulSoup(page.read_bytes(), 'html.parser')
    for script in soup.select('script[type="application/ld+json"]'):
        if 'HomeGoodsStore' not in script.text:
            continue
        parsed = json.loads(script.text)
        entities = parsed.get('@graph', [parsed]) if isinstance(parsed, dict) else parsed
        for entity in entities:
            if 'HomeGoodsStore' not in str(entity.get('@type', '')) or 'address' not in entity or 'geo' not in entity:
                continue
            candidate = best_match(candidates, {'electro univers', 'electrounivers'}, entity['address']['addressLocality'],
                                   entity['address']['streetAddress'])
            if candidate:
                rows.append(dict(store_id=candidate['store_id'], retailer_name=candidate['retailer_name'],
                                 city=candidate['city'], latitude=float(entity['geo']['latitude']),
                                 longitude=float(entity['geo']['longitude']), basis='official_store_geo',
                                 source_url='https://electrounivers.com/stores/', map_url=entity.get('hasMap', ''),
                                 evidence_path=str(page.relative_to(ROOT)), evidence_sha256=sha256(page),
                                 checked_at_utc=now))
    for name, url, retailer in (('tangerois', 'https://tangerois.ma/index.php?controller=stores', 'tangerois'),
                                ('electromax', 'https://electromax.ma/', 'electromax')):
        page = ROOT / f'data/raw/store_locators_20261214/{name}.html'
        soup = BeautifulSoup(page.read_bytes(), 'html.parser')
        link = soup.find('a', href=re.compile('maps.app.goo.gl'))
        if not link:
            continue
        resolved = resolve_goo(link['href'])
        if not resolved:
            continue
        lat, lon, final = resolved
        node, block_text = link, ''
        for _ in range(6):
            node = node.parent
            if node is None:
                break
            block_text = node.get_text(' ', strip=True)
            if len(block_text) > 40:
                break
        candidate = best_match(candidates, {retailer}, '', block_text)
        if candidate:
            rows.append(dict(store_id=candidate['store_id'], retailer_name=candidate['retailer_name'],
                             city=candidate['city'], latitude=lat, longitude=lon,
                             basis='official_link_marker', source_url=url, map_url=final,
                             evidence_path=str(page.relative_to(ROOT)), evidence_sha256=sha256(page),
                             checked_at_utc=now, query=link['href']))
    return rows


def queries_for(candidate):
    address = candidate['address'].strip()
    city = candidate['city'].strip()
    first = address.split(',')[0].strip()
    street = re.sub(r'^\d+\s*', '', first).strip(' ,;')
    seen, out = set(), []
    for query in (f'{street} {city}', f'{first} {city}', f'{candidate["store_name"]} {city}'):
        key = fold(query)
        if key not in seen and len(query) > 4:
            seen.add(key)
            out.append(query)
    return out


def city_ok(candidate_city, fields):
    want = tokens(candidate_city)
    return bool(want & tokens(' '.join(fields)))

def in_morocco(lat, lon):
    return 20 <= lat <= 37 and -18 <= lon <= 0


def street_ok(candidate, fields, name):
    want = tokens(candidate['address'].split(',')[0])
    have = tokens(' '.join(fields + [name or '']))
    if want and len(want & have) >= max(1, (len(want) + 1) // 2):
        return True
    return bool(want & tokens(name or '')) and len(want & tokens(candidate['store_name'])) >= 1


def geocode(candidate):
    for query in queries_for(candidate):
        encoded = urllib.parse.quote(query)
        try:
            _, body = get(f'https://photon.komoot.io/api/?limit=3&q={encoded}', GEO_UA, 15)
            for feature in json.loads(body)['features']:
                props = feature.get('properties', {})
                fields = [str(props.get(k, '')) for k in ('city', 'locality', 'county', 'state')]
                country = fold(str(props.get('country', '')))
                lon, lat = feature['geometry']['coordinates']
                if ('morocco' in country or 'maroc' in country) and in_morocco(lat, lon) \
                        and city_ok(candidate['city'], fields) and street_ok(candidate, fields, props.get('name')):
                    return lat, lon, 'photon', query, str(props.get('name', ''))
            time.sleep(0.35)
            _, body = get(f'https://nominatim.openstreetmap.org/search?format=json&limit=3&countrycodes=ma&addressdetails=1&q={encoded}', GEO_UA, 15)
            for hit in json.loads(body):
                if hit.get('class') in ('boundary',) or hit.get('type') == 'administrative':
                    continue
                fields = [hit.get('display_name', '')]
                lat, lon = float(hit['lat']), float(hit['lon'])
                address = hit.get('address', {})
                city_fields = [address.get(k, '') for k in ('city', 'town', 'village', 'county', 'state')]
                if fold(address.get('country', '')) in ('maroc', 'morocco') and in_morocco(lat, lon) \
                        and city_ok(candidate['city'], city_fields) \
                        and street_ok(candidate, fields, hit.get('name')):
                    return lat, lon, 'nominatim', query, hit.get('display_name', '')
            time.sleep(1.1)
        except Exception:
            continue
    return None


def main():
    now = datetime.now(timezone.utc).isoformat()
    candidates = load_candidates()
    rows = official_rows(candidates, now)
    deduped, seen_ids = [], set()
    for row in rows:
        if row['store_id'] not in seen_ids and not row['store_id'].startswith('bousfiha_'):
            seen_ids.add(row['store_id'])
            deduped.append(row)
    rows = deduped
    covered = {r['store_id'] for r in rows} | {'ma_store_73ee3bad978f', 'ma_store_cbb4ea9f85ae'}
    seen = {}
    unresolved = []
    for candidate in candidates:
        if candidate['store_id'] in covered:
            continue
        key = (fold(candidate['address']), fold(candidate['city']))
        if key not in seen:
            seen[key] = geocode(candidate)
        result = seen[key]
        if not result:
            unresolved.append(dict(store_id=candidate['store_id'], retailer_name=candidate['retailer_name'],
                                   store_name=candidate['store_name'], city=candidate['city'],
                                   address=candidate['address'], evidence_level=candidate['evidence_level']))
            continue
        lat, lon, provider, query, label = result
        rows.append(dict(store_id=candidate['store_id'], retailer_name=candidate['retailer_name'],
                         store_name=candidate['store_name'], city=candidate['city'], address=candidate['address'],
                         latitude=lat, longitude=lon, basis='address_geocode', provider=provider,
                         query=query, result_label=label, checked_at_utc=now,
                         source_url=candidate['evidence_url'], evidence_level=candidate['evidence_level']))
    rows.sort(key=lambda r: (fold(r['city']), fold(r['retailer_name']), r['store_id']))
    payload = dict(generated_at_utc=now,
                   scope='Official locator/link coordinates first; validated Photon/Nominatim address geocoding second. '
                         'Geocoded pins are approximate street-level positions, not surveyed branch markers.',
                   resolved=rows, unresolved=unresolved)
    OUT.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    from collections import Counter
    print('resolved', len(rows), Counter(r['basis'] for r in rows))
    print('unresolved', len(unresolved))
    print('cities', Counter(r['city'] for r in rows).most_common(12))


if __name__ == '__main__':
    main()
