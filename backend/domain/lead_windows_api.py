from fastapi import APIRouter, Depends

from core.auth import actor, allow
from core.audit import record
from core.db import transaction
from core.queueing import enqueue_group
from core.records import scan
from domain import lead_windows_service as service
from domain.lead_windows_model import lead_windows
from domain.lead_windows_schemas import ArchiveOrder, SubmitOrder, WithdrawOrder

router = APIRouter()

@router.get('/lead_windows')
def list_lead_windows(user=Depends(actor)):
    with transaction() as conn:
        return scan(conn, lead_windows)


@router.get('/lead_windows/orders')
def list_orders(user=Depends(actor)):
    with transaction() as conn:
        return service.list_orders(conn, user)


@router.post('/lead_windows/submit-order')
def submit_order(data: SubmitOrder, user=Depends(actor)):
    allow(user, ('operator', 'reviewer'))
    with transaction() as conn:
        output = service.submit_order(conn, user, data)
        record(conn, user, 'lead_windows.submit_order')
    enqueue_group(output['group'])
    return output


@router.post('/lead_windows/withdraw-order')
def withdraw_order(data: WithdrawOrder, user=Depends(actor)):
    allow(user, ('operator', 'reviewer'))
    with transaction() as conn:
        output = service.withdraw_order(conn, user, data)
        record(conn, user, 'lead_windows.withdraw_order')
        return output


@router.post('/lead_windows/archive-order')
def archive_order(data: ArchiveOrder, user=Depends(actor)):
    allow(user, ('operator', 'reviewer'))
    with transaction() as conn:
        output = service.archive_order(conn, user, data)
        record(conn, user, 'lead_windows.archive_order')
        return output
