from factory.modules import Module

from .web_push import WebPush

MODULE = Module(
    "web_push",
    "Web push",
    "Send notifications to the browsers and phones you choose.",
    routes=("/api/push",),
    channel=WebPush(),
    provides=("channel",),
    locked="Manage individual devices and kinds under Setup → Modules → Web push.",
    count=lambda conn: conn.execute("SELECT COUNT(*) FROM push_devices").fetchone()[0],
    counted="devices",
)
