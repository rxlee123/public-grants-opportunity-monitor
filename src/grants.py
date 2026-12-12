import asyncio
import html
import json
import re
from datetime import datetime
from pathlib import Path

import httpx
from jsonschema import Draft7Validator

API = 'https://api.grants.gov/v1/api/'
SCHEMA = json.loads((Path(__file__).resolve().parents[1] / '.actor/input_schema.json').read_text())


def validate(raw):
    raw = {} if raw is None else raw
    error = next(Draft7Validator(SCHEMA).iter_errors(raw), None)
    if error:
        raise ValueError(error.message)
    opts = {k: v.get('default', '') for k, v in SCHEMA['properties'].items()} | raw
    if re.search(r'[\x00-\x1f]', opts['keyword']):
        raise ValueError('Control characters in keyword')
    opts['keyword'] = opts['keyword'].strip()
    opts['maxResults'] = int(opts['maxResults'])
    return opts


def clean(value):
    return ' '.join(html.unescape(value).split()) if isinstance(value, str) else ''


def date(value):
    try:
        return datetime.strptime(clean(value), '%m/%d/%Y').date().isoformat()
    except ValueError:
        return None


def usd(value):
    text = str(value).strip()
    if re.fullmatch(r'\$?(?:\d+|\d{1,3}(?:,\d{3})+)(?:\.\d{1,2})?', text):
        return float(text.replace(',', '').lstrip('$'))
    return None


def normalize(hit, detail=None):
    key = str(hit['id'])
    if detail is not None and str(detail.get('id')) != key:
        raise ValueError('Mismatched opportunity ID')
    synopsis = (detail or {}).get('synopsis') or {}
    types = synopsis.get('applicantTypes') or []
    return {
        'id': key, 'number': clean(hit.get('number')), 'title': clean(hit['title']),
        'agency': clean(hit.get('agency')), 'agencyCode': clean(hit.get('agencyCode')),
        'openDate': date(hit.get('openDate')), 'closeDate': date(hit.get('closeDate')),
        'status': hit['oppStatus'], 'url': 'https://www.grants.gov/search-results-detail/' + key,
        'awardFloorUsd': usd(synopsis.get('awardFloor')),
        'awardCeilingUsd': usd(synopsis.get('awardCeiling')),
        'costSharing': {'true': True, 'false': False}.get(str(synopsis.get('costSharing')).lower()),
        'applicantTypes': sorted({clean(t.get('description')) for t in types if clean(t.get('description'))}),
        'cfdaCodes': sorted(set(hit.get('cfdaList') or [])), 'detailAvailable': bool(synopsis),
    }


async def request(client, endpoint, payload):
    for attempt in range(3):
        delay = 0.5 * 2**attempt
        try:
            response = await client.post(API + endpoint, json=payload)
            response.raise_for_status()
        except httpx.HTTPStatusError as exc:
            if attempt == 2 or exc.response.status_code not in (408, 429, 500, 502, 503, 504):
                raise
            retry = exc.response.headers.get('Retry-After')
            if retry:
                if not retry.isdigit() or int(retry) > 10:
                    raise
                delay = max(delay, int(retry))
        except httpx.TransportError:
            if attempt == 2:
                raise
        else:
            body = response.json()
            if not isinstance(body, dict) or body.get('errorcode') != 0 or not isinstance(body.get('data'), dict):
                raise ValueError(f'Invalid Grants.gov response: {endpoint}')
            return body['data']
        await asyncio.sleep(delay)


async def search(opts, transport=None):
    payload = {'oppStatuses': 'posted', 'keyword': opts['keyword'], 'rows': opts['maxResults'],
               'sortBy': 'closeDate|asc' if opts['sort'] == 'deadline' else 'openDate|desc'}
    async with httpx.AsyncClient(headers={'User-Agent': 'RannyX-GrantsMonitor/1.0 (Apify Actor)'},
                                 timeout=8, transport=transport) as client:
        data = await request(client, 'search2', payload)
        if not isinstance(data.get('oppHits'), list):
            raise ValueError('Missing Grants.gov result list')
        unique = {}
        for hit in data['oppHits']:
            if hit.get('oppStatus') != 'posted':
                continue
            key = str(hit.get('id'))
            if not re.fullmatch('[1-9][0-9]*', key) or not clean(hit.get('title')):
                raise ValueError('Invalid grant ID or title')
            unique.setdefault(key, hit)
            if len(unique) == opts['maxResults']:
                break
        gate = asyncio.Semaphore(4)

        async def row(hit):
            detail = None
            if opts['enrich']:
                async with gate:
                    detail = await request(client, 'fetchOpportunity', {'opportunityId': int(hit['id'])})
            return normalize(hit, detail)

        return await asyncio.gather(*(row(hit) for hit in unique.values()))
