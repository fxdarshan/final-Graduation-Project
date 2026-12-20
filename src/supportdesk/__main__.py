"""Start the server: python -m supportdesk"""

import uvicorn

from supportdesk import config, logs
from supportdesk.web.app import create_app

if __name__ == "__main__":
    logs.install()
    settings = config.load()
    # proxy_headers is off: which header to trust is decided by trial V7.
    # access_log is off: its lines hold visitors' addresses.
    uvicorn.run(
        create_app(settings),
        host="0.0.0.0",
        port=settings.port,
        proxy_headers=False,
        access_log=False,
    )
