# WhatsApp booking agent

A Spanish-language agent that books appointments, built with Strands Agents on AWS Bedrock AgentCore. AgentCore Gateway exposes an existing booking REST API to the agent as MCP tools.

This is a cleaned-up copy of a December 2025 prototype. Credentials, account details and client data have been removed, so it needs your own AWS setup and a compatible booking API to run. The WhatsApp webhook is not included.

## How it works

```
WhatsApp webhook (not included)
  -> AgentCore Runtime: agent.py (Strands agent, Bedrock model)
  -> AgentCore Gateway: MCP, Cognito client credentials
  -> Lambda: gateway_lambda_proxy.py
  -> booking REST API
```

| Tool | Booking API call |
| --- | --- |
| `getServices` | `GET /services` |
| `getEstablishmentsByServices` | `GET /establishments/establishments-by-services` |
| `getAvailableTimes` | `GET /bookings/availableTime` |
| `createBooking` | `GET /bookings/availableTime`, then `POST /bookings/` |

- **Limited actions.** The agent can only call these four tools.
- **Slot check before booking.** `createBooking` checks availability again and returns an error if the slot is gone.
- **Time zones.** The agent sends UTC; the Lambda converts to the booking API's local time so dates do not shift.
- **Credentials.** Everything comes from environment variables. The model never sees them. In production, load them from a secrets manager.
- **Logs.** The Lambda does not log customer data.

The prompt tells the agent to confirm choices before it continues. That confirmation is not enforced in code.

## Run the tests

```bash
uv sync
uv run pytest
```

The tests cover the Lambda with a fake booking API. They do not call AWS or a model.

## Deploy

1. Package `gateway_lambda_proxy.py` with `lambda_requirements.txt` as a Lambda, and set the `BOOKING_*` variables from `.env.example`.
2. Create an AgentCore Gateway with that Lambda as a target, using `lambda-tools-schema.json` as the tool schema.
3. Configure and deploy the agent, passing the `GATEWAY_*` variables:

```bash
uv run agentcore configure -e agent.py
uv run agentcore deploy --env GATEWAY_MCP_URL=... --env GATEWAY_CLIENT_ID=...
```

4. Chat with it from the terminal. `conversation.py` sends the earlier messages with each turn:

```bash
AGENT_RUNTIME_ARN=... uv run python conversation.py
```
