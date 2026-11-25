"""An in-memory product store, keyed by account."""


class UnknownAccount(Exception):
    """The account does not exist."""


class Store:
    def __init__(self, products_by_account):
        self._products = products_by_account

    def products(self, account):
        if account not in self._products:
            raise UnknownAccount(account)
        return list(self._products[account])
