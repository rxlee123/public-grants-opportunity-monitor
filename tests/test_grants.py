import asyncio
import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, call

import httpx
import pytest

from src.grants import date, normalize, search, usd, validate
from src.main import publish

HIT = dict(id='123', title='Research &amp; Development', oppStatus='posted', cfdaList=['12', '12'])


@pytest.mark.parametrize('raw', [[], 's', {'unknown': 1}, {'keyword': 1}, {'keyword': 'x'*121},
                                 {'keyword': '\n'}, {'sort': 'bad'}, {'enrich': 1}, {'maxResults': 0},
                                 {'maxResults': 101}, {'maxResults': True}, {'maxResults': 1.2}])
def test_bad_input(raw):
    with pytest.raises(ValueError):
        validate(raw)


def test_defaults():
    assert validate(None) == dict(keyword='', maxResults=12, sort='deadline', enrich=True)


@pytest.mark.parametrize('limit', [1, 100])
def test_bounds(limit):
    opts = validate(dict(keyword='  AI  ', maxResults=limit))
    assert opts['keyword'] == 'AI' and opts['maxResults'] == limit


@pytest.mark.parametrize('raw,expected', [('none', None), (None, None), ('-2', None), (0, 0),
                                         ('$1,000.50', 1000.5), ('2 million', None), ('12,34', None)])
def test_money(raw, expected):
    assert usd(raw) == expected


@pytest.mark.parametrize('raw,expected', [('02/29/2024', '2024-02-29'), ('02/29/2025', None), (None, None)])
def test_dates(raw, expected):
    assert date(raw) == expected


def test_normalize():
    result = normalize(HIT, dict(id=123, synopsis=dict(costSharing=False, applicantTypes=[dict(description=' Universities ')])))
    assert result['title'] == 'Research & Development'
    assert result['costSharing'] is False
    assert result['applicantTypes'] == ['Universities']
    assert result['cfdaCodes'] == ['12']
    assert normalize(HIT)['costSharing'] is None


def test_wrong_detail():
    with pytest.raises(ValueError):
        normalize(HIT, {'id': 555})


def run(handler, **opts):
    return asyncio.run(search(validate(opts), transport=httpx.MockTransport(handler)))


def ok(**data):
    return httpx.Response(200, json=dict(errorcode=0, data=data))


def test_search_contract():
    def handle(req):
        assert req.url.path.endswith('/search2') and req.method == 'POST'
        assert json.loads(req.content) == dict(keyword='science', rows=2, sortBy='openDate|desc', oppStatuses='posted')
        return ok(oppHits=[HIT, HIT, dict(HIT, oppStatus='closed', id=5), dict(HIT, id=6), dict(HIT, id=7)])
    assert [x['id'] for x in run(handle, enrich=False, sort='newest', keyword='science', maxResults=2)] == ['123', '6']


def test_concurrency():
    active = peak = 0

    async def handle(req):
        nonlocal active, peak
        if req.url.path.endswith('/search2'):
            return ok(oppHits=[dict(HIT, id=i) for i in range(1, 10)])
        assert req.url.path.endswith('/fetchOpportunity')
        active += 1
        peak = max(active, peak)
        await asyncio.sleep(0)
        active -= 1
        return ok(id=json.loads(req.content)['opportunityId'], synopsis={'awardFloor': '500'})
    rows = run(handle)
    assert peak == 4 and len(rows) == 9 and all(row['awardFloorUsd'] == 500 for row in rows)


@pytest.mark.parametrize('response', [ok(), ok(oppHits={}), ok(oppHits=[dict(HIT, id='bad')]),
                                      httpx.Response(200, json={'errorcode': 3}), httpx.Response(200, text='html')])
def test_malformed(response):
    with pytest.raises(ValueError):
        run(lambda req: response)


@pytest.mark.parametrize('status', [429, 503, 'timeout'])
def test_retry(status, monkeypatch):
    monkeypatch.setattr(asyncio, 'sleep', AsyncMock())
    attempts = []

    def handle(req):
        attempts.append(req)
        if len(attempts) == 2:
            return ok(oppHits=[])
        if status == 'timeout':
            raise httpx.ReadTimeout('timeout')
        return httpx.Response(status)
    assert run(handle) == [] and len(attempts) == 2


@pytest.mark.parametrize('status,count', [(400, 1), (403, 1), (502, 3)])
def test_retry_bound(status, count, monkeypatch):
    monkeypatch.setattr(asyncio, 'sleep', AsyncMock())
    handle = Mock(side_effect=lambda req: httpx.Response(status))
    with pytest.raises(httpx.HTTPStatusError):
        run(handle)
    assert handle.call_count == count


def test_view_fields():
    config = json.loads(Path('.actor/actor.json').read_text())
    view = json.loads((Path('.actor') / config['storages']['dataset']).read_text())['views']['opportunities']
    assert set(view['transformation']['fields']) == set(view['display']['properties']) <= normalize(HIT).keys()


@pytest.mark.parametrize('home,size,limit,charges,writes', [(False, 2, 0, 0, 1), (True, 0, 1, 0, 0),
                                                         (True, 3, 3, 3, 3), (True, 3, 1, 1, 1), (True, 3, 0, 1, 0)])
def test_billing(home, size, limit, charges, writes):
    rows = [{'id': str(i)} for i in range(size)]
    pricing = SimpleNamespace(get_pricing_info=lambda: SimpleNamespace(pricing_model='PAY_PER_EVENT'))
    actor = Mock(is_at_home=lambda: home, get_charging_manager=lambda: pricing, push_data=AsyncMock(), charge=AsyncMock(side_effect=[
        SimpleNamespace(charged_count=int(i < limit), event_charge_limit_reached=i+1 >= limit) for i in range(size)]))
    assert asyncio.run(publish(actor, rows)) == (writes if home else size)
    assert actor.push_data.await_count == writes
    assert actor.charge.await_args_list == [call('opportunity-found', count=1, idempotency_key=f'grant-{i}') for i in range(charges)]


def test_billing_without_ppe_pushes_all():
    pricing = SimpleNamespace(get_pricing_info=lambda: SimpleNamespace(pricing_model=None))
    actor = Mock(is_at_home=lambda: True, get_charging_manager=lambda: pricing, push_data=AsyncMock(), charge=AsyncMock())
    rows = [{'id': '1'}, {'id': '2'}]
    assert asyncio.run(publish(actor, rows)) == 2
    actor.charge.assert_not_awaited()
    actor.push_data.assert_awaited_once_with(rows)
