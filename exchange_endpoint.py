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
import send_tokens
import copy

# TODO: make sure you implement connect_to_algo, send_tokens_algo, and send_tokens_eth
from send_tokens import connect_to_algo, connect_to_eth, send_tokens_algo, send_tokens_eth
from algosdk import mnemonic
from algosdk import account
from eth_account import Account
from web3 import Web3
from models import Base, Order, TX, Log

engine = create_engine('sqlite:///orders.db')
Base.metadata.bind = engine
DBSession = sessionmaker(bind=engine)

app = Flask(__name__)
eth_pk, eth_sk = 0, 0
algo_pk, algo_sk = 0, 0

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

    return g.acl, g.icl, g.w3

""" End of pre-defined methods """
        
""" Helper Methods (skeleton code for you to implement) """

#checked
def log_message(message_dict):
    # TODO: Add message to the Log table
    fields = ['message']
    msg = {'message': json.dumps(message_dict)}
    l = Log(**{i: msg[i] for i in fields})
    g.session.add(l)
    g.session.commit()

#checked
def get_algo_keys():
    
    # TODO: Generate or read (using the mnemonic secret) 
    # the algorand public/private keys
    mnemonic_secret = "badge thumb gain need ugly tackle diet label man noise burst note thing doctor stage spirit practice fat lumber delay kit win grunt ability enter"
    algo_sk = mnemonic.to_private_key(mnemonic_secret)
    algo_pk = mnemonic.to_public_key(mnemonic_secret)
    return algo_sk, algo_pk

#checked
def get_eth_keys(filename = "eth_mnemonic.txt"):
    w3 = Web3()
    
    # TODO: Generate or read (using the mnemonic secret) 
    # the ethereum public/private keys
    Account.enable_unaudited_hdwallet_features()
    acct, mnemonic_secret = eth_account.Account.create_with_mnemonic()
    eth_pk = acct.address
    eth_sk = acct.key
    return eth_sk, eth_pk

#checked
def fill_order(order, txes=[]):
    # TODO: 
    # Match orders (same as Exchange Server II)
    # Validate the order has a payment to back it (make sure the counterparty also made a payment)
    # Make sure that you end up executing all resulting transactions!
    # insert order in order table
    platforms = ["Algorand", "Ethereum"]
    buy_currency = order.buy_currency
    sell_currency = order.sell_currency
    buy_amount = order.buy_amount
    sell_amount = order.sell_amount
    sender_pk = order.sender_pk
    receiver_pk = order.receiver_pk
    creatorID = order.creator_id
    tx_id = order.tx_id
    maxExchangeRate = 0
    finalTransaction = None

    for transaction in g.session.query(Order):
        if transaction.filled is None:
            filledTest = True
        else:
            filledTest = False
        buyCurrencyMatch = (transaction.buy_currency == order_obj.sell_currency)
        sellCurrencyMatch = (transaction.sell_currency == order_obj.buy_currency)
        transactionSellRate = (transaction.sell_amount / transaction.buy_amount)
        orderRate = (order_obj.buy_amount / order_obj.sell_amount)
        exchangeRatePass = (transactionSellRate >= orderRate)

        if filledTest and buyCurrencyMatch and sellCurrencyMatch and exchangeRatePass:
            spread = transactionSellRate - orderRate
            if spread >= maxExchangeRate:
                maxExchangeRate = spread
                finalTransaction = transaction

    if finalTransaction is not None:
        finalTransactionSellRate = (finalTransaction.sell_amount / finalTransaction.buy_amount)
        order_obj.filled = datetime.now()
        finalTransaction.filled = datetime.now()
        g.session.add(order_obj)
        g.session.commit()
        order_obj.counterparty_id = finalTransaction.id
        finalTransaction.counterparty_id = order_obj.id

        if order_obj.buy_amount == finalTransaction.sell_amount > 0:
            FirstOrder = {
                "receiver_pk": finalTransaction.receiver_pk,
                "amount": finalTransaction.buy_amount,
                "platform": finalTransaction.buy_currency,
                "order_id": finalTransaction.id,
                "tx_id": finalTransaction.tx_id
            }
            SecondOrder = {
                "receiver_pk": order_obj.receiver_pk,
                "amount": order_obj.buy_amount,
                "platform": order_obj.buy_currency,
                "order_id": order_obj.id,
                "tx_id": order_obj.tx_id
            }
            txes.append(FirstOrder)
            txes.append(SecondOrder)

        elif order_obj.buy_amount > finalTransaction.sell_amount > 0:
            FirstOrder = {
                "receiver_pk": finalTransaction.receiver_pk,
                "amount": finalTransaction.buy_amount,
                "platform": finalTransaction.buy_currency,
                "order_id": finalTransaction.id,
                "tx_id": finalTransaction.tx_id
            }
            SecondOrder = {
                "receiver_pk": order_obj.receiver_pk,
                "amount": finalTransaction.sell_amount,
                "platform": order_obj.buy_currency,
                "order_id": order_obj.id,
                "tx_id": order_obj.tx_id
            }
            txes.append(FirstOrder)
            txes.append(SecondOrder)
            
            newBuyAmount = order_obj.buy_amount - finalTransaction.sell_amount
            newSellAmount = newBuyAmount / orderRate
            newSellAmount = math.ceil(newSellAmount)

            order_dict = Order(buy_currency=order_obj.buy_currency,
                               sell_currency=order_obj.sell_currency,
                               buy_amount=newBuyAmount,
                               sell_amount=newSellAmount,
                               sender_pk=order_obj.sender_pk,
                               receiver_pk=order_obj.receiver_pk,
                               creator_id=order_obj.id,
                               tx_id=order_obj.tx_id)
            fill_order(order_dict)

        elif finalTransaction.sell_amount > order_obj.buy_amount > 0:
            FirstOrder = {
                "receiver_pk": finalTransaction.receiver_pk,
                "amount": order_obj.sell_amount,
                "platform": finalTransaction.buy_currency,
                "order_id": finalTransaction.id,
                "tx_id": finalTransaction.tx_id
            }
            SecondOrder = {
                "receiver_pk": order_obj.receiver_pk,
                "amount": order_obj.buy_amount,
                "platform": order_obj.buy_currency,
                "order_id": order_obj.id,
                "tx_id": order_obj.tx_id
            }
            txes.append(FirstOrder)
            txes.append(SecondOrder)

            newSellAmount = finalTransaction.sell_amount - order_obj.buy_amount
            newBuyAmount = newSellAmount / finalTransactionSellRate
            newBuyAmount = math.floor(newBuyAmount)
            
            if (newBuyAmount - 1 < 0):
                newBuyAmount = 1
                newSellAmount += (1 * finalTransactionSellRate)
                newSellAmount = math.ceil(newSellAmount)

            order_dict = Order(buy_currency=finalTransaction.buy_currency,
                               sell_currency=finalTransaction.sell_currency,
                               buy_amount=newBuyAmount,
                               sell_amount=newSellAmount,
                               sender_pk=finalTransaction.sender_pk,
                               receiver_pk=finalTransaction.receiver_pk,
                               creator_id=finalTransaction.id,
                               tx_id=finalTransaction.tx_id)
            fill_order(order_dict)

    else:
        g.session.add(order_obj)
        g.session.commit()

    return txes

#checked
def execute_txes(txes):
    g.acl, g.icl, g.w3 = connect_to_blockchains()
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
    for tx_eth in eth_txes:
        tx_id = send_tokens_eth(g.w3, eth_sk, tx_eth)
        if tx_id is not None:
            txObj = TX(platform='Ethereum',
                        receiver_pk=tx_eth['receiver_pk'],
                        order_id=tx_eth['order_id'],
                        tx_id=tx_id)
            g.session.add(txObj)
            g.session.commit()
        txes.remove(tx_eth)

    for tx_algo in algo_txes:
        tx_id = send_tokens_algo(g.acl, algo_sk, tx_algo)
        if tx_id is not None:
            txObj = TX(platform='Algorand',
                        receiver_pk=tx_algo['receiver_pk'],
                        order_id=tx_algo['order_id'],
                        tx_id=tx_id)
            g.session.add(txObj)
            g.session.commit()
        txes.remove(tx_algo)


""" End of Helper methods"""

#checked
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
            eth_sk, eth_pk = get_eth_keys()
            return jsonify( eth_pk )
        if content['platform'] == "Algorand":
            algo_sk, algo_pk = get_algo_keys()
            return jsonify( algo_pk )

#checked
@app.route('/trade', methods=['POST'])
def trade():
    print( "In trade", file=sys.stderr )
    connect_to_blockchains()
    w3 = Web3()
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

        # 2. Add the order to the table
        
        # 3a. Check if the order is backed by a transaction equal to the sell_amount (this is new)

        # 3b. Fill the order (as in Exchange Server II) if the order is valid
        
        # 4. Execute the transactions
        
        # If all goes well, return jsonify(True). else return jsonify(False)
        if content['payload']['platform'] == 'Algorand':
            payload = content['payload']
            data = json.dumps(payload)
            signature = content['sig']
            if signature is None:
                return jsonify(False)
            for item in payload:
                if item is None:
                    return jsonify(False)
            sender_pk = payload['sender_pk']

            if algosdk.util.verify_bytes(data.encode('utf-8'), signature, sender_pk):
                orderObj = Order(signature=content['sig'], 
                                  sender_pk=payload['sender_pk'],
                                  receiver_pk=payload['receiver_pk'],
                                  buy_currency=payload['buy_currency'],
                                  sell_currency=payload['sell_currency'],
                                  buy_amount=payload['buy_amount'],
                                  sell_amount=payload['sell_amount'],
                                  tx_id=payload['tx_id'])
                tx_id = payload['tx_id']
                g.session.add(orderObj)
                g.session.commit()
                response = g.icl.search_transactions(txid=tx_id)
                tx = response.get('transactions')
                sell_amount = payload['sell_amount']
                if len(tx) > 0:
                    amount = tx[0].get('payment-transaction').get('amount')
                    receiver = tx[0].get('payment-transaction').get('receiver')
                    if (amount != sell_amount):
                        return jsonify(False)
                    if (algo_pk != receiver):
                        return jsonify(False)
                txes = fill_order(orderObj)
                execute_txes(txes)
                return jsonify(True)
            else:
                log_message(content['payload'])
                return jsonify(False)

        elif content['payload']['platform'] == 'Ethereum':
            payload = content['payload']
            data = json.dumps(payload)
            eth_encoded_msg = eth_account.messages.encode_defunct(text=data)
            signature = content['sig']
            public_key = payload['sender_pk']
            if signature is None:
                return jsonify(False)
            for item in payload:
                if item is None:
                    return jsonify(False)
            if eth_account.Account.recover_message(eth_encoded_msg, signature=signature) == public_key:
                orderObj = Order(signature=content['sig'],
                                  sender_pk=payload['sender_pk'],
                                  receiver_pk=payload['receiver_pk'],
                                  buy_currency=payload['buy_currency'],
                                  sell_currency=payload['sell_currency'],
                                  buy_amount=payload['buy_amount'],
                                  sell_amount=payload['sell_amount'],
                                  tx_id=payload['tx_id'])
                g.session.add(orderObj)
                g.session.commit()
                sell_amount = payload['sell_amount']
                transaction = g.w3.eth.get_transaction(payload['tx_id'])
                amount = transaction['value']
                receiver = transaction['to']
                if (amount != sell_amount):
                    return jsonify(False)
                if (eth_pk != receiver):
                    return jsonify(False)
                txes = fill_order(orderObj)
                execute_txes(txes)
                return jsonify(True)

            else:
                log_message(content['payload'])
                return jsonify(False)

        return jsonify(True)

#checked
@app.route('/order_book')
def order_book():
    fields = [ "buy_currency", "sell_currency", "buy_amount", "sell_amount", "signature", "tx_id", "receiver_pk", "sender_pk" ]

    # Same as before
    temp = []
    for order in g.session.query(Order):
        new_order = {
            "sender_pk": order.sender_pk,
            "receiver_pk": order.receiver_pk,
            "buy_currency": order.buy_currency,
            "sell_currency": order.sell_currency,
            "buy_amount": order.buy_amount,
            "sell_amount": order.sell_amount,
            "signature": order.signature,
            "tx_id": order.tx_id
        }
        temp.append(new_order.copy())
    result = {'data': temp}
    return result

#checked
if __name__ == '__main__':
    app.run(port='5002')
