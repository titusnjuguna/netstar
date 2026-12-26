from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session
from sqlalchemy import func, extract, cast, Date
from datetime import date, timedelta
from api.db.session import get_db
from api.models.payment import Subscription, HotspotPayments, PaymentDisbursement, UtilityAccount
from api.models.setup import RouterInfo, Products
from api.models.users import User
from api.services.auth import verify_token
from api.schemas.dashboard import (
    DashboardSummaryResponse,
    DashboardMetrics,
    WeeklyChartEntry,
    TodaysSales,
    SmsStats,
    SystemStatus,
)

router = APIRouter(
    prefix="/api/v1/dashboard",
    tags=["Dashboard"]
)


@router.get("/summary/{client}", response_model=DashboardSummaryResponse)
def get_dashboard_summary(
    client: int,
    db: Session = Depends(get_db),
    _: dict = Depends(verify_token),):
    today = date.today()
    # HotspotPayments scoped to this client via Products → RouterInfo
    def _hp_for_client(q):
        return (
            q.join(Products, HotspotPayments.product_id == Products.id)
             .join(RouterInfo, Products.router_id == RouterInfo.id)
             .filter(RouterInfo.client_id == client)
        )

    total_revenue = (
        _hp_for_client(db.query(func.sum(HotspotPayments.amount)))
        .scalar()
    ) or 0

    active_sessions = (
        db.query(Subscription)
        .join(HotspotPayments, Subscription.payment_id == HotspotPayments.id)
        .join(Products, HotspotPayments.product_id == Products.id)
        .join(RouterInfo, Products.router_id == RouterInfo.id)
        .filter(Subscription.is_active.is_(True), RouterInfo.client_id == client)
        .count()
    )
    total_routers = (
        db.query(RouterInfo)
        .filter(RouterInfo.client_id == client)
        .count())

    vouchers_sold = (
        _hp_for_client(db.query(HotspotPayments))
        .filter(
            extract("month", HotspotPayments.payment_date) == today.month,
            extract("year", HotspotPayments.payment_date) == today.year,
        )
        .count()
    )

    today_sales = (
        _hp_for_client(db.query(func.sum(HotspotPayments.amount)))
        .filter(cast(HotspotPayments.payment_date, Date) == today)
        .scalar()
    ) or 0

    weekly_sales = (
        _hp_for_client(db.query(func.sum(HotspotPayments.amount)))
        .filter(cast(HotspotPayments.payment_date, Date) >= today - timedelta(days=6))
        .scalar()
    ) or 0

    # Per-day revenue and session count for the last 7 days
    day_revenue_rows = (
        _hp_for_client(
            db.query(
                cast(HotspotPayments.payment_date, Date).label("day"),
                func.sum(HotspotPayments.amount).label("revenue"),
                func.count(HotspotPayments.id).label("users"),
            )
        )
        .filter(cast(HotspotPayments.payment_date, Date) >= today - timedelta(days=6))
        .group_by(cast(HotspotPayments.payment_date, Date))
        .all()
    )
    revenue_by_date = {row.day: (row.revenue or 0, row.users or 0) for row in day_revenue_rows}

    DAY_LABELS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
    weekly_chart = []
    for offset in range(6, -1, -1):
        d = today - timedelta(days=offset)
        rev, users = revenue_by_date.get(d, (0, 0))
        weekly_chart.append(WeeklyChartEntry(day=DAY_LABELS[d.weekday()], revenue=rev, users=users, load=0))

    # Latest paybill balance from payments
    last_hp = (
        _hp_for_client(db.query(HotspotPayments))
        .filter(HotspotPayments.paybill_balance.isnot(None), HotspotPayments.paybill_balance > 0)
        .order_by(HotspotPayments.id.desc())
        .first()
    )
    if not last_hp:
        last_hp = (
            db.query(HotspotPayments)
            .filter(HotspotPayments.paybill_balance.isnot(None), HotspotPayments.paybill_balance > 0)
            .order_by(HotspotPayments.id.desc())
            .first()
        )
    #get bulk balance and paybill balance from UtilityAccount table
    utility_account = db.query(UtilityAccount).filter(UtilityAccount.account_number == last_hp.products.router.till_number).first() if last_hp and last_hp.products and last_hp.products.router else None
    if utility_account:
        paybill_balance = float(utility_account.pb_balance)
        bulk_balance = float(utility_account.bulk_balance)
    paybill_balance = 0.0 if not utility_account else float(utility_account.pb_balance)
    bulk_balance = 0.0 if not utility_account else float(utility_account.bulk_balance)

    # Latest bulk balance from disbursements
    client_users = db.query(User).filter(User.client_id == client).all()
    user_ids = [u.id for u in client_users]
    last_pd = None
    if user_ids:
        last_pd = (
            db.query(PaymentDisbursement)
            .filter(
                PaymentDisbursement.user_id.in_(user_ids),
                PaymentDisbursement.bulk_balance.isnot(None),
                PaymentDisbursement.bulk_balance > 0
            )
            .order_by(PaymentDisbursement.id.desc())
            .first()
        )
    if not last_pd:
        last_pd = (
            db.query(PaymentDisbursement)
            .filter(PaymentDisbursement.bulk_balance.isnot(None), PaymentDisbursement.bulk_balance > 0)
            .order_by(PaymentDisbursement.id.desc())
            .first())
    return DashboardSummaryResponse(
        message="Dashboard summary fetched successfully",
        metrics=DashboardMetrics(
            totalRevenue=total_revenue,
            activeSessions=active_sessions,
            onlineRouters=total_routers,
            totalRouters=total_routers,
            throughputMbps=5,
            todaySales=today_sales,
            weeklySales=weekly_sales,
            paybillBalance=paybill_balance,
            bulkBalance=bulk_balance,
            paybill_balance=paybill_balance,
            bulk_balance=bulk_balance,
        ),
        weeklyChart=weekly_chart,
        liveEvents=[],
        todaysSales=TodaysSales(vouchersSold=vouchers_sold),
        sms=SmsStats(sent=0, failed=0, deliveryRate=0.0),
        systemStatus=SystemStatus(mpesaDarajaUp=True, sysLoadPercent=0.0),
    )
