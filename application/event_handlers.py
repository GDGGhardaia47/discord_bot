import discord


class OnReadyHandler:
    """Handles the bot's on_ready event — sends a greeting to a text channel."""

    GREETING_MESSAGE = "👋 Hi everyone! I'm online and ready to go!"

    @staticmethod
    async def handle(client: discord.Client) -> None:
        """Send a greeting message to the first available text channel."""
        print(f"✅ Logged in as {client.user} (ID: {client.user.id})")

        for guild in client.guilds:
            # Find the first text channel the bot can send messages to
            for channel in guild.text_channels:
                if channel.permissions_for(guild.me).send_messages:
                    await channel.send(OnReadyHandler.GREETING_MESSAGE)
                    print(f"📨 Sent greeting in #{channel.name} ({guild.name})")
                    break
