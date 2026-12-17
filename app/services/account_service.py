
from datetime import datetime

class AccountService:

    def __init__(self):
        self.accounts = {}
        self.audit_logs = []

    def add_account(self, account_id: str):
        if not account_id:
            raise ValueError("Account ID is required")

        if account_id in self.accounts:
            raise ValueError("Account already exists")

        self.accounts[account_id] = {
            "account_id": account_id,
            "is_blocked": False
        }

    def block_account(
        self,
        account_id: str,
        performed_by: str,
        reason: str,
        now: datetime = None
    ):

        account = self.accounts.get(account_id)

        if account is None:
            raise ValueError("Account not found")

        if not performed_by:
            raise ValueError("Support user ID is required")

        if not reason:
            raise ValueError("Block reason is required")

        if account["is_blocked"]:
            raise ValueError("Account is already blocked")

        account["is_blocked"] = True

        self._add_audit_log(
            account_id,
            "BLOCK",
            performed_by,
            reason,
            now
        )

        return account

    def unblock_account(
        self,
        account_id: str,
        performed_by: str,
        reason: str,
        now: datetime = None
    ):

        account = self.accounts.get(account_id)

        if account is None:
            raise ValueError("Account not found")

        if not performed_by:
            raise ValueError("Support user ID is required")

        if not reason:
            raise ValueError("Unblock reason is required")

        if not account["is_blocked"]:
            raise ValueError("Account is not blocked")

        account["is_blocked"] = False

        self._add_audit_log(
            account_id,
            "UNBLOCK",
            performed_by,
            reason,
            now
        )

        return account

    def _add_audit_log(
        self,
        account_id: str,
        action: str,
        performed_by: str,
        reason: str,
        now: datetime = None
    ):

        log = {
            "account_id": account_id,
            "action": action,
            "performed_by": performed_by,
            "reason": reason,
            "timestamp": now or datetime.now()
        }

        self.audit_logs.append(log)

    def get_audit_logs(self, account_id: str) -> list:

        if account_id not in self.accounts:
            raise ValueError("Account not found")

        return [
            log.copy()
            for log in self.audit_logs
            if log["account_id"] == account_id
        ]