#!/usr/bin/env python3
"""
WebSocket broadcast server for real-time sensor data streaming.

Runs alongside the HTTP sensor API on port 8765, broadcasting all sensor
data as JSON every second to connected dashboard clients. Uses the
`websockets` library with automatic reconnection and heartbeat ping/pong.

Usage:
    from websocket_server import WebSocketBroadcaster

    broadcaster = WebSocketBroadcaster(simulator_instance, port=8765)
    broadcaster.start()  # runs in a background thread
    broadcaster.stop()   # graceful shutdown
"""

import asyncio
import json
import logging
import threading
import time
from typing import Any, Callable, Optional

logger = logging.getLogger(__name__)

try:
    import websockets
    import websockets.server
except ImportError:
    websockets = None


class WebSocketBroadcaster:
    """
    WebSocket server that broadcasts sensor data to all connected clients.

    The broadcaster runs an asyncio event loop in a dedicated background thread.
    It calls a data provider function (typically simulator.get_all_sensors_combined())
    at the specified interval and sends the JSON result to all connected clients.

    Thread-safe: start/stop can be called from any thread.
    """

    def __init__(
        self,
        data_provider: Callable[[], dict],
        host: str = "0.0.0.0",
        port: int = 8765,
        interval: float = 1.0,
    ):
        """
        Initialize the WebSocket broadcaster.

        Args:
            data_provider: Callable that returns a dict of sensor data.
            host: Bind address (default 0.0.0.0 for all interfaces).
            port: WebSocket port (default 8765).
            interval: Broadcast interval in seconds (default 1.0 = 1Hz).
        """
        if websockets is None:
            raise ImportError(
                "The 'websockets' package is required. "
                "Install it with: pip install websockets"
            )

        self._data_provider = data_provider
        self._host = host
        self._port = port
        self._interval = interval

        self._stop_event = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._clients: set = set()
        self._connected_count = 0

    @property
    def connected_count(self) -> int:
        """Number of currently connected WebSocket clients."""
        return self._connected_count

    def start(self) -> None:
        """Start the WebSocket server in a background thread."""
        if self._thread is not None and self._thread.is_alive():
            logger.warning("WebSocket server is already running")
            return

        self._stop_event.clear()
        self._thread = threading.Thread(target=self._run, daemon=True, name="ws-broadcaster")
        self._thread.start()
        logger.info("WebSocket server started on ws://%s:%d", self._host, self._port)

    def stop(self) -> None:
        """Stop the WebSocket server gracefully."""
        self._stop_event.set()
        if self._thread is not None:
            self._thread.join(timeout=5.0)
            self._thread = None
        logger.info("WebSocket server stopped")

    def _run(self) -> None:
        """Run the asyncio event loop in the background thread."""
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        try:
            loop.run_until_complete(self._serve())
        except Exception as e:
            logger.error("WebSocket server error: %s", e)
        finally:
            loop.close()

    async def _serve(self) -> None:
        """Main async server loop."""
        async with websockets.serve(
            self._handler,
            self._host,
            self._port,
            ping_interval=20,
            ping_timeout=20,
        ) as server:
            logger.info("WebSocket listening on ws://%s:%d", self._host, self._port)
            # Wait until stop event is set
            while not self._stop_event.is_set():
                await asyncio.sleep(0.5)
            server.close()
            await server.wait_closed()

    async def _handler(self, websocket: Any, path: Optional[str] = None) -> None:
        """
        Handle a single WebSocket connection.

        Registers the client, then broadcasts sensor data at the configured
        interval until the client disconnects.
        """
        self._clients.add(websocket)
        self._connected_count = len(self._clients)
        logger.info("WebSocket client connected (%d total)", self._connected_count)

        try:
            # Send initial data immediately
            await self._send_data(websocket)

            # Then broadcast at the configured interval
            while not self._stop_event.is_set():
                await asyncio.sleep(self._interval)
                await self._send_data(websocket)
        except websockets.exceptions.ConnectionClosed:
            pass
        except Exception as e:
            logger.error("WebSocket handler error: %s", e)
        finally:
            self._clients.discard(websocket)
            self._connected_count = len(self._clients)
            logger.info("WebSocket client disconnected (%d remaining)", self._connected_count)

    async def _send_data(self, websocket: Any) -> None:
        """Send current sensor data to a single client."""
        try:
            data = self._data_provider()
            message = json.dumps(data, default=str)
            await websocket.send(message)
        except websockets.exceptions.ConnectionClosed:
            pass
        except Exception as e:
            logger.error("Error sending WebSocket data: %s", e)

    async def broadcast_all(self, data: dict) -> None:
        """
        Broadcast data to all connected clients (called from external code).

        Args:
            data: Dict to send as JSON to all clients.
        """
        if not self._clients:
            return
        message = json.dumps(data, default=str)
        failed = set()
        for client in self._clients:
            try:
                await client.send(message)
            except websockets.exceptions.ConnectionClosed:
                failed.add(client)
            except Exception as e:
                logger.error("Broadcast error: %s", e)
                failed.add(client)
        self._clients -= failed
        self._connected_count = len(self._clients)
