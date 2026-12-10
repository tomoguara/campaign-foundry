# Recorded Notion MCP responses (notion-mcp-server 2.6.1)

Recorded on 2026-12-08 through the MCP client, exactly as ADK hands them to
`after_tool_callback` (`CallToolResult.model_dump(exclude_none=True, mode="json")`).
Every UUID is replaced by a fixed fake, consistently across files:

| Fake | Stands for |
| --- | --- |
| `11111111-1111-4111-8111-111111111111` | the configured Projects database ID |
| `22222222-2222-4222-8222-222222222222` | the configured Tasks database ID |
| `33333333-3333-4333-8333-333333333333` | the Projects data source ID |
| `44444444-4444-4444-8444-444444444444` | the Tasks data source ID |
| `f00000NN-…` | any other ID (pages, users, requests, the integration) |

- `search-projects-data-source.json`: `API-post-search` for "Projects", filtered to data sources.
- `post-page-success.json`: a created page (the recording page was moved to trash at once).
- `400-validation-error.json`, `404-object-not-found.json`, `401-unauthorized.json`: real errors.
- `*-synthetic.json` (403, 409): built by hand from Notion's documented error codes in the
  same envelope as the recorded errors; these cannot be triggered safely on purpose.

Re-record after a server upgrade (m5-project-manager design D19).

`post-page-input-schema.json` is the input schema 2.6.1 publishes for `API-post-page` (no IDs:
it comes from the server, not from Notion). ADK 1.31.1 cannot convert its `const` keywords
into a Gemini declaration; the agent rewrites them as one-value `enum`s (design D10).
