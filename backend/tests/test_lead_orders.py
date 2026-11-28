import json
from datetime import datetime, timedelta, timezone

import jwt
import pytest
from fastapi import HTTPException
from sqlalchemy import select

import core.worker as worker
from core.db import transaction
from core.queueing import QUEUE, broker
from domain import lead_windows_service as service
from domain.bench_steps_model import bench_steps
from domain.lead_windows_model import lead_orders, lead_windows
from domain.lead_windows_schemas import ArchiveOrder, SubmitOrder, WithdrawOrder
from domain.pieces_model import pieces

OPERATOR = {'sub': 'operator@demo.test', 'role': 'operator'}
REVIEWER = {'sub': 'reviewer@demo.test', 'role': 'reviewer'}
FAKE_MODEL = {'algorithm': 'fake', 'lower_days': 3, 'upper_days': 7, 'coverage': 0.9}


def auth(email, role):
    token = jwt.encode({'sub': email, 'role': role,
                        'exp': datetime.now(timezone.utc) + timedelta(hours=1)},
                       'test-secret', algorithm='HS256')
    return {'Authorization': f'Bearer {token}'}


@pytest.fixture
def piece():
    with transaction() as conn:
        conn.execute(pieces.insert().values(code='JW-001', description='椭圆戒面', mass_g=5.6,
                                            stone_count=1, seal='BAG-892A', arrived='2026-11-24'))
        conn.execute(bench_steps.insert().values(code='OP-001', piece='JW-001', operation='镶石拆装',
                                                 minutes=85, first_witness=None, second_witness=None))
        conn.execute(bench_steps.insert().values(code='OP-002', piece='JW-001', operation='抛光',
                                                 minutes=30, first_witness=None, second_witness=None))
    return 'JW-001'


@pytest.fixture
def calc_spy(monkeypatch):
    calls = []

    def fake(data):
        calls.append(dict(data))
        return dict(FAKE_MODEL)

    monkeypatch.setattr(worker, 'calculate', fake)
    return calls


def submit(client, code, backlog=6, as_user=OPERATOR):
    response = client.post('/lead_windows/submit-order',
                           json={'code': code, 'piece': 'JW-001', 'backlog': backlog},
                           headers=auth(as_user['sub'], as_user['role']))
    assert response.status_code == 200, response.text
    return response.json()


def order_row(code):
    with transaction() as conn:
        return dict(conn.execute(select(lead_orders).where(lead_orders.c.code == code)).mappings().one())


def drain(key):
    worker.drain_group(key)


def test_identical_orders_share_one_computation(client, piece, monkeypatch):
    first = submit(client, 'REQ-001')
    second = submit(client, 'REQ-002')
    assert first['group'] == second['group']
    assert broker.llen(QUEUE) == 1, '参数相同的待算单只入队一次'

    calls = []
    real = worker.calculate

    def counting(data):
        calls.append(data)
        return real(data)

    monkeypatch.setattr(worker, 'calculate', counting)
    drain(first['group'])

    assert len(calls) == 1, '同组只算一次模型'
    one, two = order_row('REQ-001'), order_row('REQ-002')
    assert one['state'] == two['state'] == '可归档'
    assert one['result'] == two['result']
    assert one['result']['lower_days'] >= 1
    assert one['result']['upper_days'] >= one['result']['lower_days']


def test_withdraw_one_keeps_siblings(client, piece, calc_spy):
    first = submit(client, 'REQ-001')
    submit(client, 'REQ-002')
    response = client.post('/lead_windows/withdraw-order', json={'code': 'REQ-001'},
                           headers=auth(OPERATOR['sub'], 'operator'))
    assert response.status_code == 200

    drain(first['group'])

    withdrawn, kept = order_row('REQ-001'), order_row('REQ-002')
    assert withdrawn['state'] == '已撤回' and withdrawn['result'] is None
    assert kept['state'] == '可归档' and kept['result'] == FAKE_MODEL


def test_all_withdrawn_skips_computation(client, piece, calc_spy):
    first = submit(client, 'REQ-001')
    submit(client, 'REQ-002')
    for code in ('REQ-001', 'REQ-002'):
        client.post('/lead_windows/withdraw-order', json={'code': code},
                    headers=auth(OPERATOR['sub'], 'operator'))

    drain(first['group'])

    assert calc_spy == [], '没有单在等就不再计算'
    assert order_row('REQ-001')['state'] == order_row('REQ-002')['state'] == '已撤回'


def test_first_completed_wins_between_withdraw_and_archive(client, piece, calc_spy):
    group = submit(client, 'REQ-001')['group']
    submit(client, 'REQ-002')
    drain(group)

    with transaction() as conn:
        archived = service.archive_order(conn, OPERATOR, ArchiveOrder(code='REQ-001', estimate='EST-001'))
    assert archived['state'] == '已归档'
    with transaction() as conn, pytest.raises(HTTPException) as denied:
        service.withdraw_order(conn, OPERATOR, WithdrawOrder(code='REQ-001'))
    assert denied.value.status_code == 409, '归档先办成，撤回让路'

    with transaction() as conn:
        service.withdraw_order(conn, REVIEWER, WithdrawOrder(code='REQ-002'))
    with transaction() as conn, pytest.raises(HTTPException) as denied:
        service.archive_order(conn, OPERATOR, ArchiveOrder(code='REQ-002', estimate='EST-002'))
    assert denied.value.status_code == 409, '撤回先办成，归档让路'

    with transaction() as conn:
        saved = dict(conn.execute(select(lead_windows).where(lead_windows.c.code == 'EST-001')).mappings().one())
    assert saved['lower_days'] == FAKE_MODEL['lower_days']
    assert saved['upper_days'] == FAKE_MODEL['upper_days']


def test_recovery_requeues_only_groups_still_waiting(client, piece, calc_spy):
    with transaction() as conn:  # 入队前宕机：库里有待算单，队列是空的
        orphan = service.submit_order(conn, OPERATOR, SubmitOrder(code='REQ-001', piece='JW-001', backlog=6))
    assert broker.llen(QUEUE) == 0

    worker.recover()
    assert broker.llen(QUEUE) == 1
    key = json.loads(broker.rpop(QUEUE))['group']
    assert key == orphan['group']
    drain(key)
    assert order_row('REQ-001')['state'] == '可归档'

    broker.flushall()
    with transaction() as conn:
        service.submit_order(conn, OPERATOR, SubmitOrder(code='REQ-002', piece='JW-001', backlog=6))
        service.withdraw_order(conn, OPERATOR, WithdrawOrder(code='REQ-002'))
    worker.recover()
    assert broker.llen(QUEUE) == 0, '没有单在等的组不再接着算'


def test_retry_never_redelivers(client, piece, calc_spy):
    group = submit(client, 'REQ-001')['group']
    drain(group)
    with transaction() as conn:
        service.archive_order(conn, OPERATOR, ArchiveOrder(code='REQ-001', estimate='EST-001'))
    before = order_row('REQ-001')
    calc_spy.clear()

    drain(group)  # 中断恢复后的重试
    after = order_row('REQ-001')
    assert calc_spy == [], '已交付的组重试不再计算'
    assert after['state'] == '已归档' and after['estimate'] == 'EST-001'
    assert after['result'] == before['result']

    submit(client, 'REQ-003')  # 同组新单补进来，直接复用已算出的区间
    drain(group)
    late = order_row('REQ-003')
    assert calc_spy == []
    assert late['state'] == '可归档' and late['result'] == before['result']


def test_listing_scope_and_operator_permissions(client, piece, calc_spy):
    submit(client, 'REQ-001', as_user=OPERATOR)
    submit(client, 'REQ-002', as_user=REVIEWER)

    mine = client.get('/lead_windows/orders', headers=auth(OPERATOR['sub'], 'operator'))
    assert [row['code'] for row in mine.json()] == ['REQ-001']
    everything = client.get('/lead_windows/orders', headers=auth(REVIEWER['sub'], 'reviewer'))
    assert [row['code'] for row in everything.json()] == ['REQ-001', 'REQ-002']

    stranger = auth('operator2@demo.test', 'operator')
    denied = client.post('/lead_windows/withdraw-order', json={'code': 'REQ-001'}, headers=stranger)
    assert denied.status_code == 403, '不是提交人也不是班长不能撤回'
    ok = client.post('/lead_windows/withdraw-order', json={'code': 'REQ-001'},
                     headers=auth(REVIEWER['sub'], 'reviewer'))
    assert ok.status_code == 200, '班长可撤回任何一单'

    viewer = client.post('/lead_windows/submit-order',
                         json={'code': 'REQ-003', 'piece': 'JW-001', 'backlog': 1},
                         headers=auth('viewer@demo.test', 'viewer'))
    assert viewer.status_code == 403


def test_archive_requires_current_signature(client, piece, calc_spy):
    group = submit(client, 'REQ-001')['group']
    drain(group)
    with transaction() as conn:
        conn.execute(bench_steps.insert().values(code='OP-003', piece='JW-001', operation='整形',
                                                 minutes=40, first_witness=None, second_witness=None))
    with transaction() as conn, pytest.raises(HTTPException) as denied:
        service.archive_order(conn, OPERATOR, ArchiveOrder(code='REQ-001', estimate='EST-001'))
    assert denied.value.status_code == 409
    assert '工序变更' in denied.value.detail
