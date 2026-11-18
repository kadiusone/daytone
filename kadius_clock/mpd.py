"""Small MPD text protocol client. No persistent sockets or shell interpolation."""
import socket


class MPDError(RuntimeError):
    pass


def quote(value):
    value = str(value)
    if any(c in value for c in "\r\n\x00"):
        raise ValueError("MPD argument contains a control character")
    return '"' + value.replace('\\', '\\\\').replace('"', '\\"') + '"'


class MPD:
    def __init__(self, host="127.0.0.1", port=6600, timeout=2):
        self.host, self.port, self.timeout = host, port, timeout

    def commands(self, *commands):
        results = []
        with socket.create_connection((self.host, self.port), self.timeout) as sock:
            with sock.makefile("rwb") as stream:
                if not stream.readline(65536).startswith(b"OK MPD "):
                    raise MPDError("Nieprawidłowa odpowiedź MPD")
                for name, *args in commands:
                    if name not in {"status", "currentsong", "stop", "clear", "add", "play", "pause", "setvol"}:
                        raise ValueError("Unsupported MPD command")
                    wire = " ".join([name] + [quote(a) for a in args]) + "\n"
                    stream.write(wire.encode())
                    stream.flush()
                    result = {}
                    for _ in range(2048):
                        line = stream.readline(65536).decode("utf-8", "replace").rstrip("\r\n")
                        if line == "OK":
                            break
                        if not line or line.startswith("ACK"):
                            raise MPDError(line or "MPD rozłączony")
                        if ": " in line:
                            key, value = line.split(": ", 1)
                            result[key.lower()] = value
                    else:
                        raise MPDError("Zbyt duża odpowiedź MPD")
                    results.append(result)
        return results

    def station(self, url, volume):
        self.commands(("stop",), ("clear",), ("add", url), ("setvol", volume), ("play",))

    def status(self):
        return self.commands(("status",), ("currentsong",))
