import json
from pathlib import Path
from traceback import print_exc

from sqlalchemy import select

from core.db import transaction
from core.queueing import QUEUE, broker, marker_of
from domain.learning import calculate
from domain.lead_windows_model import lead_orders

pulse = Path('/tmp/compute-heartbeat')


def deliver(conn, key, model):
    """只交付给仍在等待的单：已撤回、已归档的单不受影响，重试也不会重复交出区间。"""
    conn.execute(lead_orders.update()
                 .where(lead_orders.c.group_key == key, lead_orders.c.state == '待算')
                 .values(state='可归档', result=model))


def drain_group(key):
    """处理一个共用估算组：还有单在等才接着算，算一次交付给全组。"""
    while True:
        with transaction() as conn:
            waiting = conn.execute(select(lead_orders).where(
                lead_orders.c.group_key == key, lead_orders.c.state == '待算')).mappings().all()
            if not waiting:
                return
            shared = conn.execute(select(lead_orders.c.result).where(
                lead_orders.c.group_key == key, lead_orders.c.result.is_not(None))).scalars().first()
            if shared is not None:
                deliver(conn, key, shared)
                continue
            sample = dict(waiting[0])
        model = calculate({'minutes': sample['minutes'], 'mass': sample['mass'],
                           'stones': sample['stones'], 'backlog': sample['backlog']})
        with transaction() as conn:
            deliver(conn, key, model)


def recover():
    """中断恢复：正在计算的组放回队列，仍有单在等的组补入队列。"""
    for raw in broker.lrange(f'{QUEUE}:processing', 0, -1):
        with broker.pipeline() as pipe:
            pipe.lpush(QUEUE, raw)
            pipe.lrem(f'{QUEUE}:processing', 1, raw)
            pipe.execute()
    with transaction() as conn:
        keys = conn.execute(select(lead_orders.c.group_key)
                            .where(lead_orders.c.state == '待算').distinct()).scalars().all()
    for key in keys:
        broker.rpush(QUEUE, json.dumps({'group': key}))
        broker.set(marker_of(key), 'queued', ex=3600, nx=True)


def serve():
    while True:
        broker.ping()
        pulse.touch()
        item = broker.blmove(QUEUE, f'{QUEUE}:processing', timeout=2, src='LEFT', dest='RIGHT')
        if item is None:
            continue
        try:
            key = json.loads(item)['group']
            broker.delete(marker_of(key))
            drain_group(key)
        except Exception:
            print_exc()
        finally:
            broker.lrem(f'{QUEUE}:processing', 1, item)
        pulse.touch()


if __name__ == '__main__':
    recover()
    serve()
