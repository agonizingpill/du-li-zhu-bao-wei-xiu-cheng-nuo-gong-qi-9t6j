from core.records import insert, need
from domain.pieces_model import pieces


def receive(conn, user, data):
    from datetime import date
    try:
        arrived = date.fromisoformat(data.arrived).isoformat()
    except ValueError:
        need(False,'签收日需要 YYYY-MM-DD')
    need(0.1 <= data.mass_g <= 40 and 0 <= data.stone_count <= 8,'总重或贵重石数量超出登记范围')
    return insert(conn,pieces,**(data.model_dump() | {'arrived':arrived}))
