from hashlib import sha256
import json

from fastapi import HTTPException
from sqlalchemy import select

from core.records import get, insert, need
from domain.lead_windows_model import lead_orders, lead_windows
from domain.pieces_model import pieces


def group_key_of(minutes, mass, stones, backlog):
    """工时、重量、石数和排队量都相同的待算单共用一次模型计算。"""
    return sha256(json.dumps([minutes, mass, stones, backlog]).encode()).hexdigest()


def submit_order(conn, user, data):
    from domain.jewel_scope import scope_for
    piece = get(conn, pieces, data.piece, lock=True)
    need(0 <= data.backlog <= 24, '当前排队单数须在 0–24')
    detail, signature = scope_for(conn, piece)
    need(detail, '先登记至少一道工序')
    minutes = sum(row['minutes'] for row in detail)
    need(minutes <= 360, '工台分钟超过历史支持范围')
    key = group_key_of(minutes, piece['mass_g'], piece['stone_count'], data.backlog)
    insert(conn, lead_orders, code=data.code, piece=piece['code'], owner=user['sub'], state='待算',
           backlog=data.backlog, signature=signature, minutes=minutes, mass=piece['mass_g'],
           stones=piece['stone_count'], group_key=key, result=None, estimate=None)
    return {'code': data.code, 'piece': piece['code'], 'group': key, 'state': '待算'}


def list_orders(conn, user):
    query = select(lead_orders).order_by(lead_orders.c.code)
    if user['role'] != 'reviewer':
        query = query.where(lead_orders.c.owner == user['sub'])
    return [dict(row) for row in conn.execute(query).mappings()]


def operable(order, user):
    if order['owner'] != user['sub'] and user['role'] != 'reviewer':
        raise HTTPException(403, detail='仅提交人或班长可操作此单')


def withdraw_order(conn, user, data):
    order = get(conn, lead_orders, data.code, lock=True)
    operable(order, user)
    changed = conn.execute(lead_orders.update()
                           .where(lead_orders.c.code == data.code,
                                  lead_orders.c.state.in_(('待算', '可归档')))
                           .values(state='已撤回')).rowcount
    need(changed == 1, f"该单已{order['state']}，不能撤回")
    return get(conn, lead_orders, data.code)


def archive_order(conn, user, data):
    from domain.jewel_scope import scope_for
    order = get(conn, lead_orders, data.code, lock=True)
    operable(order, user)
    need(order['state'] == '可归档', f"该单为{order['state']}，不能归档")
    piece = get(conn, pieces, order['piece'], lock=True)
    _, signature = scope_for(conn, piece)
    need(signature == order['signature'], '工序变更，旧区间无法归档')
    model = order['result']
    insert(conn, lead_windows, code=data.estimate, piece=piece['code'], signature=signature,
           backlog=order['backlog'], lower_days=model['lower_days'], upper_days=model['upper_days'],
           coverage=model['coverage'], evidence=model)
    changed = conn.execute(lead_orders.update()
                           .where(lead_orders.c.code == data.code, lead_orders.c.state == '可归档')
                           .values(state='已归档', estimate=data.estimate)).rowcount
    need(changed == 1, '该单状态已变化，归档未生效')
    return get(conn, lead_orders, data.code)
