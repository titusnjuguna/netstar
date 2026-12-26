# database.py
from sqlalchemy import create_engine, Column, Integer, String, Float, ForeignKey, DateTime,Boolean
from sqlalchemy.orm import relationship
from datetime import datetime
from api.db.session import Base
from api.models.setup import *

class Subscription(Base):
    __tablename__ = "subscriptions"
    id = Column(Integer, primary_key=True) # index=True)
    device_identity = Column(String)  
    phone = Column(String) 
    start_date = Column(DateTime,default=datetime.now())
    end_date = Column(DateTime)
    is_active = Column(Boolean, default=True)
    payment_id = Column(Integer, ForeignKey("hotspot_payments.id"), nullable=True)
    payment = relationship("HotspotPayments", back_populates="subscription")
    created_at = Column(DateTime, default=datetime.now())

class PaymentDisbursement(Base):
    __tablename__ = "payments"
    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"))
    amount = Column(Float)
    payment_date = Column(DateTime, default=datetime.now())
    phone = Column(String)
    transaction_ref = Column(String)
    conversation_id = Column(String)
    success = Column(Boolean, default=False)
    bulk_balance = Column(Float, default=0.0)
    user = relationship("User",backref="payments")
   

class HotspotPayments(Base):
    __tablename__ = "hotspot_payments"
    id = Column(Integer, primary_key=True, index=True)
    amount = Column(Float)
    payment_date = Column(DateTime, default=datetime.now())
    phone = Column(String)
    transaction_ref = Column(String)
    product_id = Column(Integer, ForeignKey("products.id"))
    CheckoutRequestID = Column(String)
    has_been_transferred = Column(Boolean, default=False)
    products = relationship("Products",backref="hotspot_payments")
    paybill_balance = Column(Float, default=0.0)
    subscription = relationship("Subscription", back_populates="payment") 
    created_at = Column(DateTime, default=datetime.now())

class PaymentConfig(Base):
    __tablename__ = 'payment_configs'
    id = Column(Integer, primary_key=True, index=True)
    user = Column(String)
    password = Column(String)
    consumer_key = Column(String)
    consumer_secret= Column(String)
    initiator_name = Column(String)
    initiator_password = Column(String)
    merchant = Column(Integer)
    router_id = Column(Integer, ForeignKey('routers.id'))


class VoucherPayment(Base):
    __tablename__ = 'voucher_payments'
    id = Column(Integer, primary_key=True, index=True)
    voucher_code = Column(String)
    phone = Column(String)
    generated_date = Column(DateTime, default=datetime.now())
    status = Column(String, default="unused")
    product_id = Column(Integer, ForeignKey("products.id"))
    products = relationship("Products", backref="voucher_payments")
    created_at = Column(DateTime, default=datetime.now())

class UtilityAccount(Base):
    __tablename__ = 'utility_accounts'
    id = Column(Integer, primary_key=True, index=True)
    account_number = Column(String)
    pb_balance = Column(Float, default=0.0)
    bulk_balance = Column(Float, default=0.0)
    created_at = Column(DateTime, default=datetime.now())
    updated_at = Column(DateTime, default=datetime.now(), onupdate=datetime.now())
    