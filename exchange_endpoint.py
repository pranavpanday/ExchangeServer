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

from algosdk import mnemonic
from algosdk import account
from web3 import Web3
from eth_account import Account

# TODO: make sure you implement connect_to_algo, send_tokens_algo, and send_tokens_eth
from send_tokens import connect_to_algo, connect_to_eth, send_tokens_algo, send_tokens_eth
from models import Base, Order, TX, Log

engine = create_engine('sqlite:///orders.db')
Base.metadata.bind = engine
DBSession = sessionmaker(bind=engine)

app = Flask(__name__)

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


def log_message(message_dict):
    msg = json.dumps(message_dict)

    # TODO: Add message to the Log table
    new_log = Log(message=msg)
    g.session.add(new_log)
    g.session.commit()


def get_algo_keys():
    # TODO: Generate or read (using the mnemonic secret)
    # the algorand public/private keys

    mnemonic_secret = "badge thumb gain need ugly tackle diet label man noise burst note thing doctor stage spirit practice fat lumber delay kit win grunt ability enter"
    algo_sk = mnemonic.to_private_key(mnemonic_secret)
    algo_pk = mnemonic.to_public_key(mnemonic_secret)
    return algo_sk, algo_pk


def get_eth_keys(filename="eth_mnemonic.txt"):
    w3 = Web3()
    
    # TODO: Generate or read (using the mnemonic secret) 
    # the ethereum public/private keys
    Account.enable_unaudited_hdwallet_features()
    acct, mnemonic_secret = Account.create_with_mnemonic()
    eth_pk = acct._address
    eth_sk = acct._private_key
    return eth_sk, eth_pk


def fill_order(order_obj):
    # TODO:
    # Match orders (same as Exchange Server II)
    # Validate the order has a payment to back it (make sure the counterparty also made a payment)
    # Make sure that you end up executing all resulting transactions!

    platforms = ["Algorand", "Ethereum"]
    txes = []
    buy_currency = order_obj.buy_currency
    sell_currency = order_obj.sell_currency
    buy_amount = order_obj.buy_amount
    sell_amount = order_obj.sell_amount
    sender_pk = order_obj.sender_pk
    receiver_pk = order_obj.receiver_pk
    creatorID = order_obj.creator_id
    tx_id = order_obj.tx_id

    assert buy_currency in platforms
    assert sell_currency in platforms[1 - platforms.index(buy_currency)]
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
            FirstOrderLeg = {
                "receiver_pk": finalTransaction.receiver_pk,
                "amount": finalTransaction.buy_amount,
                "platform": finalTransaction.buy_currency,
                "order_id": finalTransaction.id,
                "tx_id": finalTransaction.tx_id
            }
            SecondOrderLeg = {
                "receiver_pk": order_obj.receiver_pk,
                "amount": order_obj.buy_amount,
                "platform": order_obj.buy_currency,
                "order_id": order_obj.id,
                "tx_id": order_obj.tx_id
            }
            txes.append(FirstOrderLeg)
            txes.append(SecondOrderLeg)

        elif order_obj.buy_amount > finalTransaction.sell_amount > 0:
            FirstOrderLeg = {
                "receiver_pk": finalTransaction.receiver_pk,
                "amount": finalTransaction.buy_amount,
                "platform": finalTransaction.buy_currency,
                "order_id": finalTransaction.id,
                "tx_id": finalTransaction.tx_id
            }
            SecondOrderLeg = {
                "receiver_pk": order_obj.receiver_pk,
                "amount": finalTransaction.sell_amount,
                "platform": order_obj.buy_currency,
                "order_id": order_obj.id,
                "tx_id": order_obj.tx_id
            }

            txes.append(FirstOrderLeg)
            txes.append(SecondOrderLeg)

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
            FirstOrderLeg = {
                "receiver_pk": finalTransaction.receiver_pk,
                "amount": order_obj.sell_amount,
                "platform": finalTransaction.buy_currency,
                "order_id": finalTransaction.id,
                "tx_id": finalTransaction.tx_id
            }
            SecondOrderLeg = {
                "receiver_pk": order_obj.receiver_pk,
                "amount": order_obj.buy_amount,
                "platform": order_obj.buy_currency,
                "order_id": order_obj.id,
                "tx_id": order_obj.tx_id
            }
            txes.append(FirstOrderLeg)
            txes.append(SecondOrderLeg)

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


def execute_txes(txes):
    g.acl, g.icl, g.w3 = connect_to_blockchains()
    if txes is None:
        return True
    if len(txes) == 0:
        return True
    print(f"Trying to execute {len(txes)} transactions")
    print(f"IDs = {[tx['order_id'] for tx in txes]}")
    eth_sk, eth_pk = get_eth_keys()
    algo_sk, algo_pk = get_algo_keys()

    if not all(tx['platform'] in ["Algorand", "Ethereum"] for tx in txes):
        print("Error: execute_txes got an invalid platform!")
        print(tx['platform'] for tx in txes)

    algo_txes = [tx for tx in txes if tx['platform'] == "Algorand"]
    eth_txes = [tx for tx in txes if tx['platform'] == "Ethereum"]

    # TODO:
    #       1. Send tokens on the Algorand and eth testnets, appropriately
    #          We've provided the send_tokens_algo and send_tokens_eth skeleton methods in send_tokens.py
    #       2. Add all transactions to the TX table

    for tx_eth in eth_txes:
        tx_id = send_tokens_eth(g.w3, eth_sk, tx_eth)
        if tx_id is not None:
            tx_obj = TX(platform='Ethereum',
                        receiver_pk=tx_eth['receiver_pk'],
                        order_id=tx_eth['order_id'],
                        tx_id=tx_id)
            g.session.add(tx_obj)
            g.session.commit()
        txes.remove(tx_eth)

    for tx_algo in algo_txes:
        tx_id = send_tokens_algo(g.acl, algo_sk, tx_algo)
        if tx_id is not None:
            tx_obj = TX(platform='Algorand',
                        receiver_pk=tx_algo['receiver_pk'],
                        order_id=tx_algo['order_id'],
                        tx_id=tx_id)
            g.session.add(tx_obj)
            g.session.commit()
        txes.remove(tx_algo)


""" End of Helper methods"""


@app.route('/address', methods=['POST'])
def address():
    if request.method == "POST":
        content = request.get_json(silent=True)
        if 'platform' not in content.keys():
            print(f"Error: no platform provided")
            return jsonify("Error: no platform provided")
        if not content['platform'] in ["Ethereum", "Algorand"]:
            print(f"Error: {content['platform']} is an invalid platform")
            return jsonify(f"Error: invalid platform provided: {content['platform']}")

        if content['platform'] == "Ethereum":
            # Your code here
            eth_sk, eth_pk = get_eth_keys()
            return jsonify(eth_pk)

        if content['platform'] == "Algorand":
            # Your code here
            algo_sk, algo_pk = get_algo_keys()
            return jsonify(algo_pk)


@app.route('/trade', methods=['POST'])
def trade():
    print("In trade", file=sys.stderr)
    g.acl, g.icl, g.w3 = connect_to_blockchains()
    eth_sk, eth_pk = get_eth_keys()
    algo_sk, algo_pk = get_algo_keys()
    # get_keys()
    if request.method == "POST":
        content = request.get_json(silent=True)
        columns = ["buy_currency", "sell_currency", "buy_amount", "sell_amount", "platform", "tx_id", "receiver_pk"]
        fields = ["sig", "payload"]
        error = False
        for field in fields:
            if not field in content.keys():
                print(f"{field} not received by Trade")
                error = True
        if error:
            print(json.dumps(content))
            log_message(content)
            return jsonify(False)

        error = False
        for column in columns:
            if not column in content['payload'].keys():
                print(f"{column} not received by Trade")
                error = True
        if error:
            print(json.dumps(content))
            log_message(content)
            return jsonify(False)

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
            public_key = payload['sender_pk']
            if algosdk.util.verify_bytes(data.encode('utf-8'), signature, public_key):
                order_obj = Order(signature=content['sig'], sender_pk=payload['sender_pk'],
                                  receiver_pk=payload['receiver_pk'],
                                  buy_currency=payload['buy_currency'],
                                  sell_currency=payload['sell_currency'],
                                  buy_amount=payload['buy_amount'],
                                  sell_amount=payload['sell_amount'],
                                  tx_id=payload['tx_id'])
                tx_id = payload['tx_id']
                g.session.add(order_obj)
                g.session.commit()
                response = g.icl.search_transactions(txid=tx_id)
                searchedAmount = response.get('transactions')
                amountCheck = payload['sell_amount']
                if len(searchedAmount) > 0:
                    amount = searchedAmount[0].get('payment-transaction').get('amount')
                    receiver = searchedAmount[0].get('payment-transaction').get('receiver')
                    if (amount != amountCheck):
                        return jsonify(False)
                    if (algo_pk != receiver):
                        return jsonify(False)
                txes = fill_order(order_obj)
                execute_txes(txes)
                return jsonify(True)

            else:
                log_message(content)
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
                order_obj = Order(signature=content['sig'], sender_pk=payload['sender_pk'],
                                  receiver_pk=payload['receiver_pk'],
                                  buy_currency=payload['buy_currency'],
                                  sell_currency=payload['sell_currency'],
                                  buy_amount=payload['buy_amount'],
                                  sell_amount=payload['sell_amount'],
                                  tx_id=payload['tx_id'])
                g.session.add(order_obj)
                g.session.commit()
                amountCheck = payload['sell_amount']
                transaction = g.w3.eth.get_transaction(payload['tx_id'])
                amount = transaction['value']
                receiver = transaction['to']

                if (amount != amountCheck):
                    return jsonify(False)

                if (eth_pk != receiver):
                    return jsonify(False)

                txes = fill_order(order_obj)
                execute_txes(txes)
                return jsonify(True)
            else:
                log_message(content)
                return jsonify(False)

@app.route('/order_book')
def order_book():
    fields = ["buy_currency", "sell_currency", "buy_amount", "sell_amount", "signature", "tx_id", "receiver_pk"]
    # Same as before
    orderBook = []
    for order in g.session.query(Order):
        newOrder = {
            "sender_pk": order.sender_pk,
            "receiver_pk": order.receiver_pk,
            "buy_currency": order.buy_currency,
            "sell_currency": order.sell_currency,
            "buy_amount": order.buy_amount,
            "sell_amount": order.sell_amount,
            "signature": order.signature,
            "tx_id": order.tx_id
        }
        orderBook.append(newOrder.copy())
    result = {'data': orderBook}
    return jsonify(result)

if __name__ == '__main__':
    app.run(port='5002')
