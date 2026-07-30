import asyncio
import logging
from typing import Optional
from polymarket import AsyncSecureClient, AsyncPublicClient

logger = logging.getLogger("accounts")

class Account:
    def __init__(self, name: str, private_key: str, wallet: str, enabled: bool = True):
        self.name = name
        self.private_key = private_key
        self.wallet = wallet
        self.enabled = enabled
        self.client: Optional[AsyncSecureClient] = None
        self._lock = asyncio.Lock()

    async def connect(self):
        if not self.enabled:
            return
        async with self._lock:
            if self.client is None:
                self.client = await AsyncSecureClient.create(
                    private_key=self.private_key,
                    wallet=self.wallet,
                )
                logger.info(f"Account '{self.name}' connected ({self.wallet[:10]}...)")

    async def close(self):
        if self.client:
            await self.client.__aexit__(None, None, None)
            self.client = None

class AccountManager:
    def __init__(self):
        self.accounts: dict[str, Account] = {}
        self.public_client: Optional[AsyncPublicClient] = None

    async def init(self, config: dict):
        self.public_client = AsyncPublicClient()
        await self.public_client.__aenter__()

        for aid, acfg in config.get("accounts", {}).items():
            acc = Account(
                name=acfg["name"],
                private_key=acfg["private_key"],
                wallet=acfg["wallet"],
                enabled=acfg.get("enabled", True),
            )
            self.accounts[aid] = acc
            if acc.enabled:
                await acc.connect()

    def get(self, account_id: str) -> Account:
        acc = self.accounts.get(account_id)
        if acc is None:
            raise KeyError(f"Account '{account_id}' not found")
        if not acc.enabled:
            raise ValueError(f"Account '{account_id}' is disabled")
        return acc

    async def close(self):
        for acc in self.accounts.values():
            await acc.close()
        if self.public_client:
            await self.public_client.__aexit__(None, None, None)

manager = AccountManager()
