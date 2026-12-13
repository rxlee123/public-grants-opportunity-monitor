import asyncio
import json
import os
from pathlib import Path

from apify import Actor

from .grants import search, validate


async def publish(actor, records):
    if not actor.is_at_home() or actor.get_charging_manager().get_pricing_info().pricing_model != 'PAY_PER_EVENT':
        if records:
            await actor.push_data(records)
        return len(records)
    for index, row in enumerate(records):
        result = await actor.charge('opportunity-found', count=1, idempotency_key='grant-' + row['id'])
        if not result.charged_count:
            return index
        await actor.push_data(row)
        if result.event_charge_limit_reached:
            return index + 1
    return len(records)


async def main():
    async with Actor:
        local = not Actor.is_at_home()
        raw = (json.loads(os.environ['GRANTS_INPUT']) if local and 'GRANTS_INPUT' in os.environ
               else await Actor.get_input())
        options = validate(raw)
        rows = await search(options)
        count = await publish(Actor, rows)
        Actor.log.info('Published %d opportunities', count)
        if local and os.getenv('OUTPUT_PATH'):
            Path(os.environ['OUTPUT_PATH']).write_text(json.dumps(rows, indent=2), encoding='utf-8')


if __name__ == '__main__':
    asyncio.run(main())
