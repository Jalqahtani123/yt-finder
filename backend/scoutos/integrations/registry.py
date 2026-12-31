"""Declarative catalog of integrations: fields, setup guides and capabilities."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class FieldSpec(BaseModel):
    key: str
    label: str
    type: Literal["text", "password", "number", "select"] = "text"
    secret: bool = False
    required: bool = True
    placeholder: str = ""
    help: str = ""
    default: str = ""
    options: list[str] = Field(default_factory=list)


class ProviderSpec(BaseModel):
    id: str
    name: str
    category: Literal["ai", "data", "email", "chat", "crm"]
    description: str
    docs_url: str
    fields: list[FieldSpec]
    guide: list[str]
    oauth: bool = False


def _secret(key: str, label: str, placeholder: str = "", help: str = "") -> FieldSpec:
    return FieldSpec(key=key, label=label, type="password", secret=True, placeholder=placeholder, help=help)


_MODEL_HELP = "Leave empty for the default. Load the list after saving your key."


def _model(placeholder: str) -> FieldSpec:
    return FieldSpec(key="model", label="Model", required=False, placeholder=placeholder, help=_MODEL_HELP)


_GOOGLE_OAUTH = [
    FieldSpec(key="client_id", label="OAuth client ID", placeholder="….apps.googleusercontent.com"),
    _secret("client_secret", "OAuth client secret"),
]

PROVIDERS: list[ProviderSpec] = [
    ProviderSpec(
        id="anthropic",
        name="Anthropic Claude",
        category="ai",
        description="Runs the scoring committee, pitches and reply sorting on Claude.",
        docs_url="https://platform.claude.com/docs",
        fields=[_secret("api_key", "API key", "sk-ant-…"), _model("claude-opus-5-6")],
        guide=[
            "Open the Claude Console and go to API keys.",
            "Create a key and copy it.",
            "Paste it here and test the connection.",
        ],
    ),
    ProviderSpec(
        id="openai",
        name="OpenAI",
        category="ai",
        description="Uses OpenAI, or any server that speaks the same API.",
        docs_url="https://platform.openai.com/docs",
        fields=[
            _secret("api_key", "API key", "sk-…"),
            _model("gpt-5-mini"),
            FieldSpec(
                key="base_url",
                label="Base URL",
                required=False,
                placeholder="https://api.openai.com/v1",
                help="Only for compatible servers.",
            ),
        ],
        guide=[
            "Open the OpenAI dashboard and go to API keys.",
            "Create a secret key and copy it.",
            "Paste it here and test the connection.",
        ],
    ),
    ProviderSpec(
        id="gemini",
        name="Google Gemini",
        category="ai",
        description="Uses Gemini through Google AI Studio.",
        docs_url="https://ai.google.dev/gemini-api/docs",
        fields=[_secret("api_key", "API key"), _model("gemini-flash-latest")],
        guide=[
            "Open Google AI Studio and choose Get API key.",
            "Create a key in any project.",
            "Paste it here and test the connection.",
        ],
    ),
    ProviderSpec(
        id="openrouter",
        name="OpenRouter",
        category="ai",
        description="One key for many hosted models.",
        docs_url="https://openrouter.ai/docs",
        fields=[_secret("api_key", "API key", "sk-or-…"), _model("openrouter/auto")],
        guide=[
            "Open OpenRouter and go to Keys.",
            "Create a key and add credit.",
            "Paste it here and test the connection.",
        ],
    ),
    ProviderSpec(
        id="ollama",
        name="Local Ollama",
        category="ai",
        description="Keeps every prompt on your own hardware.",
        docs_url="https://docs.ollama.com",
        fields=[
            FieldSpec(
                key="base_url",
                label="Server URL",
                placeholder="http://host.docker.internal:11434",
                help="From Docker, use host.docker.internal rather than localhost.",
            ),
            _model("llama3.1"),
        ],
        guide=[
            "Install Ollama and pull a model, for example: ollama pull llama3.1",
            "If ScoutOS runs in Docker, start Ollama with OLLAMA_HOST=0.0.0.0",
            "Enter the server URL and test the connection.",
        ],
    ),
    ProviderSpec(
        id="youtube",
        name="YouTube Data API",
        category="data",
        description="Finds channels. Free, with 100 searches and 10,000 other units a day.",
        docs_url="https://developers.google.com/youtube/v3/getting-started",
        fields=[_secret("api_key", "API key", "AIza…")],
        guide=[
            "Create a project in Google Cloud Console.",
            "Enable YouTube Data API v3 under APIs & Services.",
            "Create an API key under Credentials and restrict it to that API.",
            "Paste it here and test the connection. The test uses 1 unit.",
        ],
    ),
    ProviderSpec(
        id="twitch",
        name="Twitch",
        category="data",
        description="Finds Twitch channels through the Helix API.",
        docs_url="https://dev.twitch.tv/docs/api/get-started/",
        fields=[FieldSpec(key="client_id", label="Client ID"), _secret("client_secret", "Client secret")],
        guide=[
            "Register an application in the Twitch developer console.",
            "Use http://localhost as the redirect URL. ScoutOS does not sign anyone in.",
            "Copy the client ID, create a secret, and paste both here.",
        ],
    ),
    ProviderSpec(
        id="kick",
        name="Kick",
        category="data",
        description="Reads public Kick livestreams and channels through the official API.",
        docs_url="https://docs.kick.com",
        fields=[FieldSpec(key="client_id", label="Client ID"), _secret("client_secret", "Client secret")],
        guide=[
            "Turn on two-factor sign-in for your Kick account.",
            "Create an app under Settings, then Developer.",
            "Paste the client ID and secret here.",
        ],
    ),
    ProviderSpec(
        id="tiktok",
        name="TikTok",
        category="data",
        description="Tracks hashtags through the TikTok Research API. TikTok must approve your access.",
        docs_url="https://developers.tiktok.com/products/research-api/",
        fields=[FieldSpec(key="client_key", label="Client key"), _secret("client_secret", "Client secret")],
        guide=[
            "Apply for Research API access. TikTok reviews each application.",
            "Once approved, copy the client key and secret from your app.",
            "Without approval, you can still open TikTok profiles in the live browser.",
        ],
    ),
    ProviderSpec(
        id="gmail",
        name="Gmail",
        category="email",
        oauth=True,
        description="Sends from your Gmail or Workspace address and reads replies.",
        docs_url="https://developers.google.com/workspace/gmail/api/guides",
        fields=[*_GOOGLE_OAUTH, FieldSpec(key="from_name", label="Sender name", required=False)],
        guide=[
            "In Google Cloud Console, enable the Gmail API.",
            "Create an OAuth client of type Web application.",
            "Add the redirect URL shown in this window to the client.",
            "Save the client ID and secret here, then choose Sign in.",
        ],
    ),
    ProviderSpec(
        id="microsoft",
        name="Outlook / Microsoft 365",
        category="email",
        oauth=True,
        description="Sends through Microsoft Graph and reads replies.",
        docs_url="https://learn.microsoft.com/graph/auth-v2-user",
        fields=[
            FieldSpec(key="client_id", label="Application (client) ID"),
            _secret("client_secret", "Client secret"),
            FieldSpec(key="tenant", label="Tenant", required=False, placeholder="common", default="common"),
            FieldSpec(key="from_name", label="Sender name", required=False),
        ],
        guide=[
            "Register an app in the Microsoft Entra admin center.",
            "Add a Web redirect URL using the address shown in this window.",
            "Grant the delegated permissions Mail.Send, Mail.Read, User.Read and offline_access.",
            "Create a client secret, save both values here, then choose Sign in.",
        ],
    ),
    ProviderSpec(
        id="smtp",
        name="SMTP / IMAP",
        category="email",
        description="Works with Zoho, Fastmail, Proton Bridge and custom domains.",
        docs_url="https://en.wikipedia.org/wiki/Simple_Mail_Transfer_Protocol",
        fields=[
            FieldSpec(key="smtp_host", label="SMTP host", placeholder="smtp.example.com"),
            FieldSpec(key="smtp_port", label="SMTP port", type="number", default="587"),
            FieldSpec(
                key="security",
                label="Security",
                type="select",
                default="starttls",
                options=["starttls", "ssl", "none"],
                help="Use none only for a local bridge.",
            ),
            FieldSpec(key="username", label="Username"),
            _secret("password", "Password"),
            FieldSpec(key="from_email", label="Sender address", placeholder="you@example.com"),
            FieldSpec(key="from_name", label="Sender name", required=False),
            FieldSpec(
                key="imap_host",
                label="IMAP host",
                required=False,
                placeholder="imap.example.com",
                help="Needed to detect replies and stop follow-ups.",
            ),
            FieldSpec(key="imap_port", label="IMAP port", type="number", required=False, default="993"),
        ],
        guide=[
            "Create an app password with your mail provider if you use two-factor sign-in.",
            "Enter the SMTP details to send.",
            "Add the IMAP host so ScoutOS can see replies.",
        ],
    ),
    ProviderSpec(
        id="discord_webhook",
        name="Discord webhook",
        category="chat",
        description="Posts alerts and weekly digests to one channel.",
        docs_url="https://support.discord.com/hc/articles/228383668",
        fields=[_secret("webhook_url", "Webhook URL", "https://discord.com/api/webhooks/…")],
        guide=[
            "Open the channel settings, then Integrations, then Webhooks.",
            "Create a webhook and copy its URL.",
            "Paste it here and test the connection.",
        ],
    ),
    ProviderSpec(
        id="discord_bot",
        name="Discord bot",
        category="chat",
        description="Adds Approve, Reject and Draft pitch buttons to each alert.",
        docs_url="https://discord.com/developers/docs/intro",
        fields=[
            _secret("bot_token", "Bot token"),
            FieldSpec(key="channel_id", label="Channel ID"),
            FieldSpec(
                key="allowed_user_ids",
                label="Allowed user IDs",
                help="Comma separated. Only these people can use the buttons.",
            ),
        ],
        guide=[
            "Create an application in the Discord developer portal and add a bot.",
            "Invite it with the Send Messages and Embed Links permissions.",
            "Turn on Developer Mode in Discord to copy the channel ID and your user ID.",
            "Set DISCORD_BOT_ENABLED=true and restart ScoutOS.",
        ],
    ),
    ProviderSpec(
        id="slack",
        name="Slack",
        category="chat",
        description="Posts alerts and weekly digests to a Slack channel.",
        docs_url="https://docs.slack.dev/messaging/sending-messages-using-incoming-webhooks",
        fields=[_secret("webhook_url", "Webhook URL", "https://hooks.slack.com/services/…")],
        guide=[
            "Create a Slack app and turn on Incoming Webhooks.",
            "Add a webhook to a channel and copy the URL.",
            "Paste it here and test the connection.",
        ],
    ),
    ProviderSpec(
        id="telegram",
        name="Telegram bot",
        category="chat",
        description="Sends alerts to a chat, group or channel.",
        docs_url="https://core.telegram.org/bots",
        fields=[_secret("bot_token", "Bot token"), FieldSpec(key="chat_id", label="Chat ID")],
        guide=[
            "Message @BotFather and create a bot with /newbot.",
            "Add the bot to your chat and send a message there.",
            "Paste the token and the chat ID, then test the connection.",
        ],
    ),
    ProviderSpec(
        id="google_sheets",
        name="Google Sheets",
        category="crm",
        oauth=True,
        description="Adds a row for every creator you approve.",
        docs_url="https://developers.google.com/workspace/sheets/api/guides/concepts",
        fields=[
            *_GOOGLE_OAUTH,
            FieldSpec(
                key="spreadsheet_id",
                label="Spreadsheet ID",
                help="The long ID between /d/ and /edit in the sheet's address.",
            ),
            FieldSpec(key="sheet_name", label="Tab name", required=False, default="Sheet1"),
        ],
        guide=[
            "In Google Cloud Console, enable the Google Sheets API.",
            "Create an OAuth client of type Web application and add the redirect URL below.",
            "Save the details here, then choose Sign in.",
        ],
    ),
    ProviderSpec(
        id="notion",
        name="Notion",
        category="crm",
        description="Keeps a Notion database in step with your pipeline stages.",
        docs_url="https://developers.notion.com",
        fields=[_secret("token", "Integration secret"), FieldSpec(key="database_id", label="Database ID")],
        guide=[
            "Create an internal integration in Notion.",
            "Create a database with the columns Name (title), Stage (select), URL (url), Email (email) and Score (number).",
            "Share the database with the integration, then paste both values here.",
        ],
    ),
    ProviderSpec(
        id="airtable",
        name="Airtable",
        category="crm",
        description="Creates and updates a record for each approved creator.",
        docs_url="https://airtable.com/developers/web/api/introduction",
        fields=[
            _secret("token", "Personal access token"),
            FieldSpec(key="base_id", label="Base ID", placeholder="app…"),
            FieldSpec(key="table", label="Table name", default="Creators"),
        ],
        guide=[
            "Create a personal access token with data.records:read and data.records:write.",
            "Create a table with the text fields Name, Stage, URL and Email, and the number field Score.",
            "Paste the token, base ID and table name here.",
        ],
    ),
    ProviderSpec(
        id="webhook",
        name="Outbound webhook",
        category="crm",
        description="Sends JSON to Zapier, Make, n8n or your own endpoint when something changes.",
        docs_url="https://en.wikipedia.org/wiki/Webhook",
        fields=[
            _secret("url", "Endpoint URL", "https://…"),
            FieldSpec(
                key="signing_secret",
                label="Signing secret",
                type="password",
                secret=True,
                required=False,
                help="If set, each request carries an X-ScoutOS-Signature HMAC-SHA256 header.",
            ),
        ],
        guide=[
            "Create a webhook trigger in Zapier, Make or n8n and copy its URL.",
            "Paste it here.",
            "Approve a creator to send the first event.",
        ],
    ),
]

BY_ID: dict[str, ProviderSpec] = {p.id: p for p in PROVIDERS}
AI_PROVIDERS = [p.id for p in PROVIDERS if p.category == "ai"]
EMAIL_PROVIDERS = [p.id for p in PROVIDERS if p.category == "email"]
