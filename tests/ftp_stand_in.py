"""A small FTP server on this computer only, so that the tests can publish with the real WinSCP without going online."""
import calendar
import os
import socket
import socketserver
import threading
import time
from pathlib import Path


class Server(socketserver.ThreadingTCPServer):
    """Serves the folder `root` at 127.0.0.1:`port`. `stored`: the names of the files it received."""
    allow_reuse_address = daemon_threads = True
    slow = 0.0          # seconds that it takes for every 64 kB

    def __init__(self, root):
        super().__init__(("127.0.0.1", 0), Session)
        self.root, self.port, self.stored = Path(root), self.server_address[1], []
        threading.Thread(target=self.serve_forever, daemon=True).start()


class Session(socketserver.StreamRequestHandler):
    def say(self, text):
        self.wfile.write((text + "\r\n").encode("utf-8"))

    def path(self, name):
        full = os.path.normpath(os.path.join("/", self.at, name or ".")).replace("\\", "/")
        return self.server.root / full.lstrip("/"), full

    @staticmethod
    def facts(path):
        info = path.stat()
        kind, may = ("dir", "elcmp") if path.is_dir() else ("file", "rwadf")
        return f"type={kind};size={info.st_size};modify={time.strftime('%Y%m%d%H%M%S', time.gmtime(info.st_mtime))};perm={may}; {path.name}"

    def data(self):
        line, _ = self.waiting.accept()
        self.waiting.close()
        return line

    def handle(self):
        self.at = "/"
        self.say("220 ready")
        for raw in self.rfile:
            command, _, what = raw.decode("utf-8", "replace").rstrip("\r\n").partition(" ")
            answer = getattr(self, "do_" + command.upper(), None)
            try:
                reply = answer(what) if answer else "502 not here"
                self.say(reply)
            except OSError:         # the other side is gone
                return
            if command.upper() == "QUIT":
                return

    def do_USER(self, _): return "331 password"
    def do_PASS(self, _): return "230 welcome"
    def do_SYST(self, _): return "215 UNIX Type: L8"
    def do_QUIT(self, _): return "221 bye"
    def do_PWD(self, _): return f'257 "{self.at}"'
    do_OPTS = do_NOOP = do_TYPE = do_CLNT = do_ALLO = lambda self, _: "200 fine"

    def do_FEAT(self, _):
        self.say("211-Features:")
        for feature in ("MLST type*;size*;modify*;perm*;", "MLSD", "UTF8", "MFMT", "MDTM", "SIZE", "EPSV", "REST STREAM"):
            self.say(" " + feature)
        return "211 End"

    def do_CWD(self, name):
        path, full = self.path(name)
        if not path.is_dir():
            return "550 no such folder"
        self.at = full
        return "250 fine"

    def do_PASV(self, _):
        self.waiting = socket.create_server(("127.0.0.1", 0))
        port = self.waiting.getsockname()[1]
        return f"227 Entering Passive Mode (127,0,0,1,{port // 256},{port % 256})"

    def do_EPSV(self, _):
        self.waiting = socket.create_server(("127.0.0.1", 0))
        return f"229 fine (|||{self.waiting.getsockname()[1]}|)"

    def do_MLSD(self, name):
        path, line = self.path("" if name.startswith("-") else name)[0], self.data()
        self.say("150 here it comes")
        with line:
            line.sendall("".join(self.facts(p) + "\r\n" for p in sorted(path.iterdir())).encode("utf-8"))
        return "226 done"
    do_LIST = do_MLSD

    def do_STOR(self, name):
        path, line = self.path(name)[0], self.data()
        self.say("150 go on")
        with line, open(path, "wb") as file:
            while True:
                try:
                    part = line.recv(65536)
                except OSError:
                    break
                if not part:
                    break
                file.write(part)
                file.flush()
                time.sleep(self.server.slow)
        self.server.stored.append(path.name)
        return "226 stored"

    def do_MFMT(self, what):
        when, _, name = what.partition(" ")
        seconds = calendar.timegm(time.strptime(when, "%Y%m%d%H%M%S"))
        os.utime(self.path(name)[0], (seconds, seconds))
        return f"213 Modify={when}; {name}"

    def do_MKD(self, name):
        path, full = self.path(name)
        path.mkdir(exist_ok=True)
        return f'257 "{full}" made'

    def do_DELE(self, name):
        self.path(name)[0].unlink()
        return "250 gone"

    def do_RMD(self, name):
        self.path(name)[0].rmdir()
        return "250 gone"
