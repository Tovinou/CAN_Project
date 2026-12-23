import asyncio
import socket

from asyncua import Client, ua
from asyncua.ua.uaerrors import UaStatusCodeError

from api.opcua_server import OpcUaSensorServer


def _free_tcp_port():
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as listener:
        listener.bind(("127.0.0.1", 0))
        return listener.getsockname()[1]


def test_opcua_server_exposes_read_only_sensor_over_tcp():
    async def verify_server():
        server = OpcUaSensorServer(host="127.0.0.1", port=_free_tcp_port())
        await server.init()
        await server.start()
        try:
            async with Client(url=server.uri) as client:
                namespace = await client.get_namespace_index(
                    "urn:canproject:vehicle:commandcenter"
                )
                speed = await client.get_objects_node().get_child([
                    f"{namespace}:VehicleSensors",
                    f"{namespace}:Powertrain",
                    f"{namespace}:speed",
                ])
                await server._update_nodes({
                    "powertrain": {
                        "sensors": [{"id": "speed", "value": 42.5}],
                    },
                })
                original_value = await speed.read_value()
                assert original_value == 42.5

                try:
                    await speed.write_value(123.0)
                except UaStatusCodeError as error:
                    assert error.code in {
                        ua.StatusCodes.BadNotWritable,
                        ua.StatusCodes.BadUserAccessDenied,
                    }
                else:
                    raise AssertionError("OPC UA sensor node accepted a write")

                assert await speed.read_value() == original_value
        finally:
            await server.stop()

    asyncio.run(verify_server())