from flask import Flask, request, g
from flask_restful import Resource, Api
from sqlalchemy import create_engine
from flask import jsonify
import json
import eth_account
import algosdk
from sqlalchemy.orm import sessionmaker
from sqlalchemy.orm import scoped_session
from sqlalchemy.orm import load_only
from datetime import datetime
import math
import sys
import traceback

# TODO: make sure you implement connect_to_algo, send_tokens_algo, and send_tokens_eth
from send_tokens import connect_to_algo, connect_to_eth, send_tokens_algo, send_tokens_eth

from models import Base, Order, TX
engine = create_engine('sqlite:///orders.db')
Base.metadata.bind = engine
DBSession = sessionmaker(bind=engine)

app = Flask(__name__)
eth_sk, eth_pk = None, None
algo_sk, algo_pk = None, None

""" Pre-defined methods (do not need to change) """

@app.before_request
def create_session():
    g.session = scoped_session(DBSession)

@app.teardown_appcontext
def shutdown_session(response_or_exc):
    sys.stdout.flush()
    g.session.commit()
    g.session.remove()

def connect_to_blockchains():
    try:
        # If g.acl has not been defined yet, then trying to query it fails
        acl_flag = False
        g.acl
    except AttributeError as ae:
        acl_flag = True
    
    try:
        if acl_flag or not g.acl.status():
            # Define Algorand client for the application
            g.acl = connect_to_algo()
    except Exception as e:
        print("Trying to connect to algorand client again")
        print(traceback.format_exc())
        g.acl = connect_to_algo()
    
    try:
        icl_flag = False
        g.icl
    except AttributeError as ae:
        icl_flag = True
    
    try:
        if icl_flag or not g.icl.health():
            # Define the index client
            g.icl = connect_to_algo(connection_type='indexer')
    except Exception as e:
        print("Trying to connect to algorand indexer client again")
        print(traceback.format_exc())
        g.icl = connect_to_algo(connection_type='indexer')

        
    try:
        w3_flag = False
        g.w3
    except AttributeError as ae:
        w3_flag = True
    
    try:
        if w3_flag or not g.w3.isConnected():
            g.w3 = connect_to_eth()
    except Exception as e:
        print("Trying to connect to web3 again")
        print(traceback.format_exc())
        g.w3 = connect_to_eth()
        
""" End of pre-defined methods """
        
""" Helper Methods (skeleton code for you to implement) """

def check_sig(payload,sig):
    sender_pk = payload["sender_pk"]
    platform = payload["platform"]
    message = json.dumps(payload)
    result = False
    if platform == "Ethereum":
        m = eth_account.messages.encode_defunct(text=message)
        se = hex(int(sig, 16))
        if eth_account.Account.recover_message(m, signature=se) == sender_pk:
            result = True
    elif platform == "Algorand":
        if algosdk.util.verify_bytes(message.encode("utf-8"), sig, sender_pk):
            result = True
    return result

def check_backing(payload,sig,server_pk):
    sender_pk = payload["sender_pk"]
    platform = payload["platform"]
    result = False
    if platform == "Ethereum":
        tx = w3.eth.get_transaction(id)
        gas = tx.get("result").get("value")
        sender = tx.get("result").get("from")
        receiver = tx.get("result").get("to")
        if gas == sell_amount and sender == sender_pk and receiver == server_pk:
            result = True
    if platform == "Algorand":
        tx = g.icl.search_transactions(txid=id)
        amount = tx.get("transactions")[0].get("payment-transaction").get("amount")
        sender = tx.get("transactions")[0].get("sender")
        receiver = tx.get("transactions")[0].get("payment-transaction").get("receiver")
        if amount == sell_amount and sender == sender_pk and receiver == server_pk:
            result = True
    return result

def log_message(message_dict):
    msg = json.dumps(message_dict)
    # TODO: Add message to the Log table
    l = Log(logtime=datetime.now(), message=msg)
    g.session.add(l)
    g.session.commit()
    return

def get_algo_keys():
    
    # TODO: Generate or read (using the mnemonic secret) 
    # the algorand public/private keys
    mnemonic_secret = "badge thumb gain need ugly tackle diet label man noise burst note thing doctor stage spirit practice fat lumber delay kit win grunt ability enter"
    algo_sk = mnemonic.to_private_key(mnemonic_secret)
    #print("Sender Private Key:", sender_sk)
    algo_pk = mnemonic.to_public_key(mnemonic_secret)
    #print("Sender Public Key:", sender_pk)
    return algo_sk, algo_pk


def get_eth_keys():
    w3 = Web3()
    # TODO: Generate or read (using the mnemonic secret) 
    # the ethereum public/private keys
    mnemonic_secret = "year frozen vote review infant almost burst love pet skin smile child"
    w3.eth.account.enable_unaudited_hdwallet_features()
    acct,mnemonic_secret = w3.eth.account.create_with_mnemonic()
    acct = w3.eth.account.from_mnemonic(mnemonic_secret)
    eth_pk = acct._address
    eth_sk = acct._private_key
    return eth_sk, eth_pk

def fill_order(order, txes=[]):
    # TODO: 
    # Match orders (same as Exchange Server II)
    # Validate the order has a payment to back it (make sure the counterparty also made a payment)
    # Make sure that you end up executing all resulting transactions!
    
    # insert order in order table
    new_order = Order(sender_pk=order['sender_pk'], receiver_pk=order['receiver_pk'], buy_currency=order['buy_currency'], sell_currency=order['sell_currency'], buy_amount=order['buy_amount'], sell_amount=order['sell_amount'])   
    g.session.add(new_order)
    g.session.commit()
    # check if there are any existing orders that match the new order
    existing_order = g.session.query(Order).filter(Order.filled == None).filter(Order.buy_currency == new_order.sell_currency).filter(Order.sell_currency == new_order.buy_currency).filter(Order.sell_amount/Order.buy_amount >= new_order.buy_amount/new_order.sell_amount).first()
    if existing_order is None:
        return
    # current timestamp
    ts = datetime.now()
    # set the filled field to be the current timestamp on both orders
    new_order.filled = ts
    existing_order.filled = ts
    # set the counterparty_id to be the id of the other order
    new_order.counterparty_id = existing_order.id
    existing_order.counterparty_id = new_order.id

    # if counterparty sell_amount is less than buy_amount
    if new_order.buy_amount > existing_order.sell_amount:
        # create a new order(here child_order) for remaining balance
        temp = copy.deepcopy(order)
        remaining_balance = new_order.buy_amount - existing_order.sell_amount
        # the sell_amount of the new order can be any value such that the implied exchange rate of the new order is at least that of the old order
        sell = remaining_balance * new_order.sell_amount/new_order.buy_amount
        # the new order should have the creator_id field set to the id of its parent order;  the new order should have the same pk and platform as its parent order
        temp['creator_id'] = new_order.id
        temp['sender_pk'] = new_order.sender_pk
        temp['buy_currency'] = new_order.buy_currency
        temp['sell_currency'] = new_order.sell_currency
        temp['buy_amount'] = remaining_balance
        temp['sell_amount'] = sell
        child_order = Order(sender_pk=temp['sender_pk'], receiver_pk=temp['receiver_pk'], buy_currency=temp['buy_currency'], sell_currency=temp['sell_currency'], buy_amount=temp['buy_amount'], sell_amount=temp['sell_amount'], creator_id = temp['creator_id'])   
        g.session.add(child_order)
        g.session.commit()

    elif existing_order.buy_amount > new_order.sell_amount:
        # create a new order(here child_order) for remaining balance
        temp = copy.deepcopy(order)
        remaining_balance = existing_order.buy_amount - new_order.sell_amount
        # the sell_amount of the new order can be any value such that the implied exchange rate of the new order is at least that of the old order
        sell = remaining_balance * existing_order.sell_amount/existing_order.buy_amount
        # the new order should have the creator_id field set to the id of its parent order; the new order should have the same pk and platform as its parent order
        temp['creator_id'] = existing_order.id
        temp['sender_pk'] = existing_order.sender_pk
        temp['buy_currency'] = existing_order.buy_currency
        temp['sell_currency'] = existing_order.sell_currency
        temp['buy_amount'] = remaining_balance
        temp['sell_amount'] = sell
        child_order = Order(sender_pk=temp['sender_pk'], receiver_pk=temp['receiver_pk'], buy_currency=temp['buy_currency'], sell_currency=temp['sell_currency'], buy_amount=temp['buy_amount'], sell_amount=temp['sell_amount'], creator_id = temp['creator_id'])   
        g.session.add(child_order)
        g.session.commit()
  
def execute_txes(txes):
    if txes is None:
        return True
    if len(txes) == 0:
        return True
    print( f"Trying to execute {len(txes)} transactions" )
    print( f"IDs = {[tx['order_id'] for tx in txes]}" )
    eth_sk, eth_pk = get_eth_keys()
    algo_sk, algo_pk = get_algo_keys()
    
    if not all( tx['platform'] in ["Algorand","Ethereum"] for tx in txes ):
        print( "Error: execute_txes got an invalid platform!" )
        print( tx['platform'] for tx in txes )

    algo_txes = [tx for tx in txes if tx['platform'] == "Algorand" ]
    eth_txes = [tx for tx in txes if tx['platform'] == "Ethereum" ]

    # TODO: 
    #       1. Send tokens on the Algorand and eth testnets, appropriately
    #          We've provided the send_tokens_algo and send_tokens_eth skeleton methods in send_tokens.py
    #       2. Add all transactions to the TX table
    algo_txid = send_tokens_algo(g.acl, algo_sk, algo_txes)
    eth_txid = send_tokens_eth(w3, eth_sk, eth_txes)

    i = 0
    for tx in algo_txes:
        t = TX(order_id = tx.order_id, tx_id = algo_txid[i])
        g.session.add(t)
        g.session.commit()
        i = i + 1

    i = 0
    for tx in eth_txes:
        t = TX(order_id = tx.order_id, tx_id = eth_txid[i])
        g.session.add(t)
        g.session.commit()
        i = i + 1

""" End of Helper methods"""
  
@app.route('/address', methods=['POST'])
def address():
    if request.method == "POST":
        content = request.get_json(silent=True)
        if 'platform' not in content.keys():
            print( f"Error: no platform provided" )
            return jsonify( "Error: no platform provided" )
        if not content['platform'] in ["Ethereum", "Algorand"]:
            print( f"Error: {content['platform']} is an invalid platform" )
            return jsonify( f"Error: invalid platform provided: {content['platform']}"  )
        
        if content['platform'] == "Ethereum":
            #Your code here
            eth_sk, eth_pk = get_eth_keys()
            print(eth_pk)
            return jsonify( eth_pk )
        if content['platform'] == "Algorand":
            #Your code here
            algo_sk, algo_pk = get_algo_keys()
            return jsonify( algo_pk )

@app.route('/trade', methods=['POST'])
def trade():
    print( "In trade", file=sys.stderr )
    connect_to_blockchains()
    #get_keys()
    w3 = Web3()
    server_pk = address()
    if request.method == "POST":
        content = request.get_json(silent=True)
        columns = [ "buy_currency", "sell_currency", "buy_amount", "sell_amount", "platform", "tx_id", "receiver_pk"]
        fields = [ "sig", "payload" ]
        error = False
        for field in fields:
            if not field in content.keys():
                print( f"{field} not received by Trade" )
                error = True
        if error:
            print( json.dumps(content) )
            return jsonify( False )
        
        error = False
        for column in columns:
            if not column in content['payload'].keys():
                print( f"{column} not received by Trade" )
                error = True
        if error:
            print( json.dumps(content) )
            return jsonify( False )

        # Your code here

        # 1. Check the signature
        result = False
        if check_sig(content["payload"], content["sig"]):
            result = True

        # 2. Add the order to the table

        # 3a. Check if the order is backed by a transaction equal to the sell_amount (this is new)
        result0 = False
        if check_backing(content["payload"], content["sig"], server_pk):
            result0 = True

        # 3b. Fill the order (as in Exchange Server II) if the order is valid
        myfields = ["sender_pk", "receiver_pk", "buy_currency", "sell_currency", "buy_amount", "sell_amount", "signature"]
        if result and result0:
            order = {}
            order['signature'] = content['sig']
            order['sender_pk'] = content['payload']['sender_pk']
            order['receiver_pk'] = content['payload']['receiver_pk']
            order['buy_currency'] = content['payload']['buy_currency']
            order['sell_currency'] = content['payload']['sell_currency']
            order['buy_amount'] = content['payload']['buy_amount']
            order['sell_amount'] = content['payload']['sell_amount']
            tx = fill_order(order)
            # 4. Execute the transactions
            execute_txes(tx)
        else:
            log_message(content['payload'])
            return jsonify(False)

        # If all goes well, return jsonify(True). else return jsonify(False)
        return jsonify(True)

@app.route('/order_book')
def order_book():
    fields = [ "buy_currency", "sell_currency", "buy_amount", "sell_amount", "signature", "tx_id", "receiver_pk", "sender_pk" ]
    # Same as before
    temp = g.session.query(Order).all()
    result = {"data": []}
    for i in temp:
        data = {'sender_pk': i.sender_pk, 'receiver_pk': i.receiver_pk, 'buy_currency': i.buy_currency, 'sell_currency': i.sell_currency, 'buy_amount': i.buy_amount, 'sell_amount': i.sell_amount, 'signature': i.signature}
        result["data"].append(data)
    return jsonify(result)

if __name__ == '__main__':
    print("Starting")
    app.run(port='5002')
