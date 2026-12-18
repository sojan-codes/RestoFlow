from channels.generic.websocket import AsyncJsonWebsocketConsumer


class HealthConsumer(AsyncJsonWebsocketConsumer):
    """Sends itself one message through the channel layer, reports it, then closes.

    A reply proves the whole real-time path works, not just the socket handshake.
    """

    async def connect(self):
        await self.accept()
        await self.channel_layer.send(self.channel_name, {"type": "health.ping"})

    async def health_ping(self, event):
        await self.send_json({"type": "health", "status": "ok"})
        await self.close()
