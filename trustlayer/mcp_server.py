"""Private stdio MCP server. It revalidates approval at the write boundary."""
import os
from uuid import UUID

from mcp.server.fastmcp import FastMCP

from trustlayer.actions import ActionError, create_approved_ticket as write_ticket
from trustlayer.store import Store

server = FastMCP("TrustLayer Ticket Queue")


def database():
    return Store(os.environ["TRUSTLAYER_DB"])


@server.tool()
def create_approved_ticket(action_id: UUID) -> dict:
    """Create a ticket from a durable, independently approved action."""
    return write_ticket(database(), str(action_id))


@server.tool()
def ticket_status(action_id: UUID, actor: str) -> dict:
    """Read the original requester's ticket state."""
    with database().connect() as db:
        row = db.execute("SELECT state FROM approvals WHERE id=? AND requester=?",
                         (str(action_id), actor)).fetchone()
        if not row:
            raise ActionError("Ticket was not found.")
        return {"state": row["state"]}


if __name__ == "__main__":
    server.run(transport="stdio")
