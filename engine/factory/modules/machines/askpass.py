#!/usr/bin/env python3
"""OpenSSH calls this for a single password prompt. Only the private socket's path is in the environment."""

import os
import socket
import sys

if __name__ == "__main__":
    if os.environ.get("SSH_ASKPASS_PROMPT") or not sys.argv[1].rstrip().endswith("'s password:"):
        sys.exit(1)
    with socket.socket(socket.AF_UNIX) as channel:
        channel.connect(os.environ["FACTORY_ASKPASS_SOCKET"])
        with channel.makefile("rb") as source:
            sys.stdout.buffer.write(source.read())
