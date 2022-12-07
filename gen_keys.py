from algosdk import mnemonic
from algosdk import account
from web3 import Web3


# generate account
mnemonic_secret = "badge thumb gain need ugly tackle diet label man noise burst note thing doctor stage spirit practice fat lumber delay kit win grunt ability enter"
sender_sk = mnemonic.to_private_key(mnemonic_secret)
sender_pk = mnemonic.to_public_key(mnemonic_secret)
print("sender_sk: ", sender_sk)
print("sender_pk: ", sender_pk)
