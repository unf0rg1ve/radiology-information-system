"""Shared row-level access rules for referring physicians."""
from sqlalchemy import and_, exists, or_, select

from app.models.order import Order
from app.schemas.auth import UserMe


def referrer_order_scope(user: UserMe):
    """Return the order predicate visible to a REFERRER.

    Legacy unassigned orders remain visible only to the user who created them.
    Newly created REFERRER orders are always assigned to that user.
    """
    return or_(
        Order.referring_physician_id == user.id,
        and_(Order.referring_physician_id.is_(None), Order.created_by == user.id),
    )


def apply_order_scope(query, user: UserMe | None):
    if user is not None and user.role == "REFERRER":
        query = query.where(referrer_order_scope(user))
    return query


def visible_patient_predicate(patient_id_column, user: UserMe, created_by_column=None):
    """A REFERRER sees a patient only when they can see one of that patient's orders."""
    order_exists = exists(
        select(Order.id).where(
            Order.patient_id == patient_id_column,
            referrer_order_scope(user),
        )
    )
    if created_by_column is not None:
        return or_(order_exists, created_by_column == user.id)
    return order_exists


def can_view_order(order: Order, user: UserMe) -> bool:
    if user.role != "REFERRER":
        return True
    if order.referring_physician_id == user.id:
        return True
    return order.referring_physician_id is None and order.created_by == user.id
