# Resend Remote MCP — diagnostic OMNIA Exchange

## Important: Resend already hosts this MCP server

The remote server is operated by Resend at:

`https://mcp.resend.com/mcp`

OMNIA does not need to deploy or self-host the MCP server. This change deploys only a protected diagnostic client in the OMNIA Exchange FastAPI backend.

For an interactive MCP client that can open a browser, Resend supports OAuth and requires no API key in the configuration. For a server-to-server/headless client, Resend documents a Resend API key passed as a Bearer token. See the official [Resend MCP repository](https://github.com/resend/resend-mcp).

## Client configuration

The official remote configuration uses `url` (not `httpUrl`):

```json
{
  "mcpServers": {
    "resend": {
      "url": "https://mcp.resend.com/mcp"
    }
  }
}
```

When the client supports OAuth, it will ask the user to sign in to Resend and authorize access.

For a headless client, use a dedicated key in the client's secret store:

```json
{
  "mcpServers": {
    "resend": {
      "url": "https://mcp.resend.com/mcp",
      "headers": {
        "Authorization": "Bearer ${RESEND_MCP_API_KEY}"
      }
    }
  }
}
```

Do not commit a real key, place it in browser code, or paste it into a public issue or repository.

## Vercel Preview configuration

Add the following variable to the **Preview** environment of the `omnia-exchange` Vercel project:

- `RESEND_MCP_API_KEY`: a newly generated, dedicated Resend API key. Set it as **Sensitive**.

Keep the existing `RESEND_API_KEY` for the transactional invoice REST integration separate. Do not reuse a key that has been exposed in chat or another untrusted location.

The diagnostic route is deliberately not connected to the public OMNIA Guide. This prevents anonymous visitors from invoking email or account-management tools.

## Diagnostic routes

### Check configuration

`GET /api/notifications/resend-mcp/status`

Returns the endpoint, transport, authentication mode, and whether the Preview secret exists. It does not make an authenticated MCP connection.

### Test the authenticated MCP handshake

`POST /api/notifications/resend-mcp/probe`

Required header:

```http
X-Omnia-Internal-Key: <OMNIA_INTERNAL_API_KEY>
```

The backend uses `RESEND_MCP_API_KEY` to issue a stateless MCP Streamable HTTP `tools/list` request using protocol version `2026-07-28`. Resend announced support for this stateless protocol and backward compatibility with older clients.

The response reports the negotiated protocol, server identity, and available tool names. It does **not** call any Resend tool, send an email, read mailbox content, change domains, or modify account settings.

The probe is restricted to server-to-server callers by `OMNIA_INTERNAL_API_KEY`. Never expose that internal key in browser JavaScript.

## What a successful test proves

A successful probe proves that the Preview deployment can authenticate to Resend's hosted MCP server and retrieve its tool catalogue. It does not prove email deliverability or domain verification, and it does not yet connect Resend tools to OMNIA Guide.

OMNIA's existing PDF invoice sender remains a separate integration that calls the Resend Emails REST API. A completed financial transaction and a real settlement ledger are still required before invoice sending can be triggered by a business workflow.
