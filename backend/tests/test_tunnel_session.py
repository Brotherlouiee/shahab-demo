import asyncio
import unittest
from types import SimpleNamespace

from jsonschema import Draft202012Validator

from backend.app.application.tunnel_session import AdviserTunnel


class AgentLauncherBridge(unittest.IsolatedAsyncioTestCase):
    async def test_agent_selects_tools_repeatedly_and_backend_closes_session(self):
        class Route:
            bank = "saman"
            arguments = ()

            def __init__(self, tool):
                self.tool = tool

        class Session:
            def __init__(self):
                self.bank = SimpleNamespace(read_contract=None)
                self.prices = {Route("contact"): 1, Route("branches"): 1}
                self.runtime = SimpleNamespace(
                    SPECS={
                        "contact": SimpleNamespace(json_schema=lambda: {"type": "object"}),
                        "branches": SimpleNamespace(json_schema=lambda: {"type": "object"}),
                    },
                    Draft202012Validator=Draft202012Validator,
                )
                self.scope = SimpleNamespace(generation=1)
                self.prefix = "saman_"
                self.calls = []

            async def __aenter__(self):
                return self

            async def __aexit__(self, *args):
                receipts.append(
                    SimpleNamespace(
                        completed=True,
                        settled=True,
                        calls=len(self.calls),
                        requests=len(self.calls),
                        decoded_bytes=3 * len(self.calls),
                    )
                )

            def operation_remaining(self):
                return 20

            def _check(self, route):
                return 1

            _authority = _check
            _check_available = _check

            async def call(self, tool, arguments):
                self.calls.append((tool, arguments))
                return {"status": "ok", "selected": tool}

        session = Session()
        receipts = []
        tunnel = AdviserTunnel()
        retrieve = asyncio.create_task(
            tunnel.retrieve(session, "Find branch contact and opening hours", "corr", receipts)
        )
        for _ in range(100):
            inventory = tunnel.inventory()
            if inventory["get_sessions"]:
                break
            await asyncio.sleep(0)
        else:
            self.fail("Backend did not expose its generated request session")

        item = inventory["get_sessions"][0]
        handle, bank = item["session_id"], item["bank_id"]
        self.assertEqual(bank, "saman")
        await tunnel.start(handle, bank)
        first = await tunnel.call_get(handle, bank, "saman_contact", {})
        second = await tunnel.call_get(handle, bank, "saman_branches", {})
        self.assertEqual(first["result"]["selected"], "saman_contact")
        self.assertEqual(second["result"]["selected"], "saman_branches")
        closed = await tunnel.close()
        self.assertEqual(await retrieve, "closed")
        self.assertEqual([tool for tool, _ in session.calls], ["saman_contact", "saman_branches"])
        self.assertEqual(closed["calls"], 2)
        self.assertFalse(tunnel.reads)


if __name__ == "__main__":
    unittest.main()
