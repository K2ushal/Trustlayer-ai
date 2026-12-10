"""Approval transitions and a fixed MCP tool allowlist."""
import asyncio
import os
import sys
from uuid import uuid4

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from trustlayer.policy import clean_field


class ActionError(ValueError):
    pass


def propose(store, actor, title):
    title = title.strip()
    if not title or len(title) > 140 or not clean_field(title):
        raise ActionError("Ticket title is empty or violates policy.")
    action_id = str(uuid4())
    with store.connect() as db:
        db.execute("INSERT INTO approvals(id,requester,title,state) VALUES (?,?,?,'pending')",
                   (action_id, actor, title))
        store.audit(actor, "approval_requested", db=db)
    return action_id


def decide(store, actor, action_id, approve):
    with store.connect() as db:
        db.execute("BEGIN IMMEDIATE")
        action = db.execute("SELECT * FROM approvals WHERE id=?", (action_id,)).fetchone()
        if not action:
            raise ActionError("Approval was not found.")
        if action["requester"] == actor:
            raise ActionError("A different person must review the request.")
        state = "approved" if approve else "rejected"
        if action["state"] == state and action["reviewer"] == actor:
            return
        if action["state"] != "pending":
            raise ActionError("This request has already been reviewed.")
        db.execute("UPDATE approvals SET state=?, reviewer=? WHERE id=?", (state, actor, action_id))
        store.audit(actor, "approval_" + state, db=db)


def create_approved_ticket(store, action_id):
    with store.connect() as db:
        db.execute("BEGIN IMMEDIATE")
        action = db.execute("SELECT * FROM approvals WHERE id=?", (action_id,)).fetchone()
        if not action or action["state"] not in {"approved", "executed"}:
            raise ActionError("An approved action is required.")
        if not action["reviewer"] or action["reviewer"] == action["requester"]:
            raise ActionError("Independent approval is required.")
        if not clean_field(action["title"]):
            raise ActionError("Approved title violates current policy.")
        if action["state"] == "approved":
            db.execute("INSERT INTO tickets(action_id,title) VALUES (?,?)", (action_id, action["title"]))
            db.execute("UPDATE approvals SET state='executed' WHERE id=?", (action_id,))
            store.audit(action["reviewer"], "mcp_ticket_created", db=db)
        return {"ticket_id": action_id, "state": "executed"}


async def call_mcp(store, name, arguments):
    if name not in {"create_approved_ticket", "ticket_status"}:
        raise ActionError("MCP tool is outside the allowlist.")
    params = StdioServerParameters(
        command=sys.executable,
        args=["-m", "trustlayer.mcp_server"],
        env={"TRUSTLAYER_DB": os.fspath(store.path)},
    )
    async with asyncio.timeout(12):
        async with stdio_client(params) as (read, write):
            async with ClientSession(read, write) as session:
                await session.initialize()
                response = await session.call_tool(name, arguments)
                if response.isError or not response.structuredContent:
                    raise ActionError("The MCP tool did not complete.")
                return response.structuredContent


def list_actions(store, actor, reviewer):
    with store.connect() as db:
        if reviewer:
            rows = db.execute("SELECT * FROM approvals ORDER BY rowid DESC LIMIT 50")
        else:
            rows = db.execute("SELECT * FROM approvals WHERE requester=? ORDER BY rowid DESC LIMIT 50",
                              (actor,))
        return [dict(row) for row in rows]
