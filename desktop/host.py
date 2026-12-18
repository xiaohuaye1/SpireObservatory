"""Bind the existing local server to the lifetime of the desktop window."""
import sys
import threading

from app import make_server


def main():
    # Keep the WebView storage origin separate from the browser/legacy server.
    try:
        server = make_server(18765)
    except OSError:
        server = make_server()
    with server:
        worker = threading.Thread(target=server.serve_forever, args=(0.1,), daemon=True)
        worker.start()
        try:
            print(server.server_port, flush=True)
            # The parent owns the only write handle. EOF also covers a crash.
            sys.stdin.buffer.read(1)
        finally:
            server.shutdown()
            worker.join()


if __name__ == "__main__":
    main()
