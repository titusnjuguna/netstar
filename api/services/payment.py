import os
from dotenv import load_dotenv
import requests
from api.models.payment import HotspotPayments, PaymentConfig,PaymentDisbursement,UtilityAccount
from api.models.settings import MpesaConfig
from api.schemas.payment import PaymentConfigRequest, PaymentConfigResponse, PayRequest
from sqlalchemy.orm import Session
from api.db.session import get_db
import base64
from datetime import datetime
import secrets
import string
from requests.auth import HTTPBasicAuth
#get the .env variables

load_dotenv()

def generate_secure_random_string(length):
    characters = string.ascii_letters + string.digits
    random_string = ''.join(secrets.choice(characters) for _ in range(length))
    return random_string

def mpesa_authentication(till_number,db):
    merchant = str(till_number)
    config = db.query(MpesaConfig).filter(MpesaConfig.paybill_number==merchant).first()
    if config:
        consumer_key= os.getenv("MPESA_CONSUMER_KEY")
        consumer_secret= os.getenv("MPESA_CONSUMER_SECRET")
        credentials = f"{consumer_key}:{consumer_secret}"
        encoded_credentials = base64.b64encode(credentials.encode('utf-8')).decode('utf-8')
        url = os.getenv("MPESA_AUTH_URL")
        response = requests.request("GET", url,headers = { 'Authorization': f'Basic {encoded_credentials}'})
        return response.json().get("access_token")
    else:
        return None 

def get_mpesa_account_balance(till_number,db):
    token=mpesa_authentication(db=db,till_number=till_number)
    if token:
        url = os.getenv("MPESA_ACCOUNT_BALANCE_URL","https://api.safaricom.co.ke/mpesa/accountbalance/v1/query")
        headers = {'Content-Type': 'application/json', 'Authorization': f"Bearer {token}" }
        payload = {
            "Initiator": os.getenv("MPESA_INITIATOR_NAME"),
            "SecurityCredential": os.getenv("MPESA_SECURITY_CREDENTIAL"),
            "CommandID": "AccountBalance",
            "PartyA": till_number,
            "IdentifierType": "4",
            "Remarks": "Account Balance Check",
            "QueueTimeOutURL": os.getenv("MPESA_QUEUE_TIMEOUT_URL"),
            "ResultURL": os.getenv("MPESA_RESULT_URL")
        }
        response = requests.request("POST", url, headers=headers, json=payload)
        if response.status_code == 200:
            pb_balance = response.json().get("Result", {}).get("AccountBalance", 0.0)
            bulk_balance = response.json().get("Result", {}).get("AvailableBalance", 0.0)
            entry = db.query(UtilityAccount).filter(UtilityAccount.account_number == till_number).first()
            if entry:
                entry.pb_balance = pb_balance
                entry.bulk_balance = bulk_balance
                entry.updated_at = datetime.now()
            else:
                new_entry = UtilityAccount(
                    account_number=till_number,
                    pb_balance=pb_balance,
                    bulk_balance=bulk_balance
                )
                db.add(new_entry)
            db.commit()
            return True
        else:
            print(f"Failed to retrieve account balance: {response.text}")
            return False
   

def stk_push_request(amount,phone,till_number,product_id,db):
    token=mpesa_authentication(db=db,till_number=till_number)
    session_ref= generate_secure_random_string(length=10)
    timestamp= datetime.now().strftime('%Y%m%d%H%M%S')
    passkey= os.getenv("MPESA_PASSKEY")
    password = f"{till_number}{passkey}{timestamp}"
    encoded_credentials = base64.b64encode(password.encode('utf-8')).decode('utf-8')
    headers = {'Content-Type': 'application/json', 'Authorization': f"Bearer {token}"}
    till_number = till_number
    payload = {
        "BusinessShortCode": till_number,
        "Password": encoded_credentials,
        "Timestamp": timestamp,
        "TransactionType": "CustomerPayBillOnline",
        "Amount": amount,
        "PartyA": phone,
        "PartyB": till_number,
        "PhoneNumber": phone,
        "CallBackURL": os.getenv("CALLBACK_URL"),
        "AccountReference": f'Session:{session_ref}',
        "TransactionDesc": f"Payment for hotspot {phone}"
    }
    stk_push_url = os.getenv("STK_PUSH_URL")
    response = requests.request("POST", stk_push_url, headers=headers, json=payload)
    if response.json().get("ResponseCode") == "0":
        #add the payment record to the database
        CheckoutRequestID = response.json().get("CheckoutRequestID", "")
        new_payment = HotspotPayments(
            amount = amount,
            payment_date = datetime.utcnow(),
            phone = phone,
            transaction_ref = "",
            product_id = product_id,
            CheckoutRequestID = CheckoutRequestID,
            has_been_transferred = False
        )
        db.add(new_payment)
        db.commit()
        return {"message": "STK push request sent successfully", "payment_ref": CheckoutRequestID,"details": response.text, "status_code": response.status_code}
    else:
        return {"error": "Failed to initiate STK push request", "details": response.text, "status_code": response.status_code}

def send_payment_to_owner(router, amount, userID, phone, transaction_ref, db):
    # Get the payment configuration for the router
    payment_config = db.query(PaymentConfig).filter(PaymentConfig.router_id == router.id).first()
    if not payment_config:
        return {"error": "Payment configuration not found for the router."}

    payload =    {
    "OriginatorConversationID": "15c57ddfadd84cfdbcb910cb41beea5a",
    "InitiatorName": payment_config.user,
    "SecurityCredential": payment_config.password,
    "CommandID": "Wifi Payment",
    "Amount": float(amount) * 0.9,
    "PartyA": payment_config.merchant,
    "PartyB": phone,
    "Remarks": "ok",
    "occassion": "",
    "QueueTimeOutURL": "https://mydomain.com/b2c/queue/",
    "ResultURL": "https://mydomain.com/b2c/result/"
    }
    # Send the payment request to the owner's system 
    owner_payment_url = os.getenv("OWNER_PAYMENT_URL")
    response = requests.post(owner_payment_url, json=payload)

    if response.json().get("ResponseCode") == "0":
        conversation_id = response.json().get("OriginatorConversationID", "")
        new_payment = PaymentDisbursement(
            user_id=userID,  # Replace with actual user ID
            amount=float(amount) * 0.90,
            payment_date=datetime.utcnow(),
            phone=phone,
            transaction_ref="transaction_ref",
            conversation_id=conversation_id,
            success=True
        )
        db.add(new_payment)
        db.commit()
        return {"message": "Payment sent to owner successfully.", "details": response.json()}
    else:
        return {"error": "Failed to send payment to owner.", "details": response.text}
