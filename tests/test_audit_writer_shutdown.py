import asyncio
import threading

import config
import gateway


def test_loop_closes_with_running_audit_writer():
    """Ein laufender Audit-Writer darf das Schliessen des Event-Loops nicht blockieren."""
    gw = gateway.Gateway(config.GatewayConfig())

    async def start_writer():
        gw._ensure_audit_writer()
        await asyncio.sleep(0.05)

    thread = threading.Thread(target=lambda: asyncio.run(start_writer()), daemon=True)
    thread.start()
    thread.join(timeout=5)
    assert not thread.is_alive()
