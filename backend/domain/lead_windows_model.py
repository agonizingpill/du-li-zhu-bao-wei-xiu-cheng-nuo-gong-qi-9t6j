from sqlalchemy import CheckConstraint, Column, Float, ForeignKey, Integer, JSON, String, Table

from core.db import metadata


lead_windows = Table('lead_windows', metadata,
    Column('code', String(64), primary_key=True),
    Column('piece', String(64), ForeignKey('pieces.code'), nullable=False),
    Column('backlog', Integer, nullable=False),
    Column('signature', String(64), nullable=False),
    Column('lower_days', Integer, nullable=False),
    Column('upper_days', Integer, nullable=False),
    Column('coverage', Float, nullable=False),
    Column('evidence', JSON, nullable=False),
    CheckConstraint('lower_days >= 1 and upper_days >= lower_days'),
    CheckConstraint('coverage between 0 and 1'),
    CheckConstraint('backlog between 0 and 24'),
)

lead_orders = Table('lead_orders', metadata,
    Column('code', String(64), primary_key=True),
    Column('piece', String(64), ForeignKey('pieces.code'), nullable=False),
    Column('owner', String(100), nullable=False),
    Column('state', String(16), nullable=False),
    Column('backlog', Integer, nullable=False),
    Column('signature', String(64), nullable=False),
    Column('minutes', Integer, nullable=False),
    Column('mass', Float, nullable=False),
    Column('stones', Integer, nullable=False),
    Column('group_key', String(64), nullable=False, index=True),
    Column('result', JSON, nullable=True),
    Column('estimate', String(64), ForeignKey('lead_windows.code'), nullable=True, unique=True),
    CheckConstraint("state in ('待算','可归档','已撤回','已归档')"),
    CheckConstraint('backlog between 0 and 24'),
)
