import discord


class OnReadyHandler:
    """Handles the bot's on_ready event — sends a greeting to a text channel."""

    GREETING_MESSAGE = "👋 Hi everyone! I'm online and ready to go!"

    @staticmethod
    async def handle(client: discord.Client) -> None:
        """Run startup logic like logging in terminal."""
        print(f"✅ Logged in as {client.user} (ID: {client.user.id})")
        print(f"🌍 Connected to {len(client.guilds)} server(s):")
        for guild in client.guilds:
            print(f"   - {guild.name} (ID: {guild.id})")


class OnGuildJoinHandler:
    """Handles the event when the bot joins a new guild/server."""

    @staticmethod
    async def handle(guild: discord.Guild) -> None:
        """Log when the bot is added to a new server."""
        print(f"🎉 Joined new server: {guild.name} (ID: {guild.id})")
