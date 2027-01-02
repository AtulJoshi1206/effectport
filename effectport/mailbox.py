"""A mail server for tests. It keeps what it receives and never passes it on.

A count of zero means nothing if the app was never able to reach the server. So the
count stays unknown until the app has delivered one message through `prove`.
"""
from email import message_from_bytes
from socketserver import StreamRequestHandler, ThreadingTCPServer
from threading import Event, Thread


class _Session(StreamRequestHandler):
    timeout = 20

    def say(self, line):
        self.wfile.write(line.encode() + b"\r\n")

    def handle(self):
        if self.client_address[0] not in ("127.0.0.1", self.server.server_address[0]):
            return
        try:
            self.talk()
        except OSError:
            pass  # The app hung up. What it had finished sending is kept.

    def talk(self):
        sender, people = "", []
        self.say("220 effectport test mail")
        while line := self.rfile.readline(65536):
            word = line.decode("utf-8", "replace").strip()
            verb = word.split(" ")[0].upper()
            if verb == "EHLO":
                self.say("250-effectport\r\n250-8BITMIME\r\n250 AUTH PLAIN LOGIN")
            elif verb == "MAIL":
                sender, people = word.partition("<")[2].partition(">")[0], []
                self.say("250 OK")
            elif verb == "RCPT":
                people.append(word.partition("<")[2].partition(">")[0])
                self.say("250 OK")
            elif verb == "DATA":
                self.say("354 Go on")
                body = bytearray()
                while (part := self.rfile.readline(65536)) not in (b".\r\n", b""):
                    body += part[1:] if part.startswith(b"..") else part
                subject = str(message_from_bytes(bytes(body)).get("Subject", ""))
                self.server.messages.append({"from": sender, "to": people, "subject": subject})
                self.server.arrived.set()
                self.say("250 OK")
            elif verb == "AUTH":
                # Accept any sign-in, and keep none of it.
                for _ in range(2 if word.upper() == "AUTH LOGIN" else 0):
                    self.say("334 ")
                    self.rfile.readline(65536)
                self.say("235 OK")
            elif verb == "QUIT":
                self.say("221 Bye")
                return
            elif verb in ("HELO", "RSET", "NOOP"):
                self.say("250 OK")
            else:
                self.say("502 Not available")


class Mailbox(ThreadingTCPServer):
    """Use as `with Mailbox() as mail:` and call `mail()` for the number of messages."""
    daemon_threads = True
    allow_reuse_address = True

    def __init__(self, host="127.0.0.1", port=0):
        super().__init__((host, port), _Session)
        self.host, self.port = self.server_address[:2]
        self.messages, self.arrived, self.proven, self.problem = [], Event(), False, ""

    def __enter__(self):
        Thread(target=self.serve_forever, daemon=True).start()
        return self

    def __exit__(self, *error):
        self.shutdown()
        self.server_close()

    def __call__(self):
        return len(self.messages) if self.proven else None

    def prove(self, send, wait=5):
        """Have the app send one message, and trust the count only if it arrives."""
        self.proven, self.problem = False, ""
        self.arrived.clear()
        try:
            send()
        except (OSError, RuntimeError) as error:
            self.problem = str(error)
            return False
        self.proven = self.arrived.wait(wait)
        self.problem = "" if self.proven else "Nothing arrived"
        return self.proven
