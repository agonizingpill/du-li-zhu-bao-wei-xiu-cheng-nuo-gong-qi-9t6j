import json

from redis import Redis

from core.config import REDIS_URL

broker = Redis.from_url(REDIS_URL, decode_responses=True)
QUEUE = 'compute_requests'
MARKER_TTL = 3600


def marker_of(key):
    return f'leadgroup:{key}'


def enqueue_group(key):
    """同组只入队一次；已在排队或计算中的组直接共用该次计算。"""
    if broker.set(marker_of(key), 'queued', ex=MARKER_TTL, nx=True):
        broker.rpush(QUEUE, json.dumps({'group': key}))
        return True
    return False
