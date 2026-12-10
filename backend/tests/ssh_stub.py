"""A small in-process SSH and SFTP server, so the remote features run against a real protocol.

It serves a directory of the test machine as the "remote" file system, accepts one password and
one public key, and speaks the same SFTP that OpenSSH does.
"""

import os
import socket
import subprocess
import threading
import time
from pathlib import Path

import paramiko
from paramiko import SFTPAttributes, SFTPHandle, SFTPServer, SFTPServerInterface

PASSWORD = "remote-password"
USERNAME = "deploy"


class StubServer(paramiko.ServerInterface):
    def __init__(
        self, authorized_key: paramiko.PKey, commands: list[str], real_shell: bool = False
    ):
        self.authorized_key = authorized_key
        self.commands = commands
        # Runs every command with the test machine's own `sh`, like a normal login shell does.
        self.real_shell = real_shell

    def check_channel_request(self, kind, chanid):
        return paramiko.OPEN_SUCCEEDED

    def check_channel_exec_request(self, channel, command):
        """Records the command and answers it: output, then an exit status (1 if it says fail)."""
        text = command.decode()
        self.commands.append(text)
        if self.real_shell:
            threading.Thread(target=self.run_shell, args=(channel, text), daemon=True).start()
            return True

        def finish():
            # The client's request is answered when this method returns; reply to it first.
            time.sleep(0.2)
            channel.send(b"reloaded\n")
            if "no-status" in text:
                # The command's output ends, but it never says how it exited.
                channel.shutdown_write()
                return
            channel.send_exit_status(1 if "fail" in text else 0)
            channel.close()

        threading.Thread(target=finish, daemon=True).start()
        return True

    @staticmethod
    def run_shell(channel, text):
        time.sleep(0.05)
        stdin = b""
        if "cat >" in text:
            # A command that reads its input gets everything up to the client's end of input.
            while chunk := channel.recv(32768):
                stdin += chunk
        done = subprocess.run(["sh", "-c", text], input=stdin, capture_output=True, check=False)
        channel.sendall(done.stdout)
        channel.send_exit_status(done.returncode)
        channel.close()

    def get_allowed_auths(self, username):
        return "password,publickey"

    def check_auth_password(self, username, password):
        ok = username == USERNAME and password == PASSWORD
        return paramiko.AUTH_SUCCESSFUL if ok else paramiko.AUTH_FAILED

    def check_auth_publickey(self, username, key):
        ok = username == USERNAME and key == self.authorized_key
        return paramiko.AUTH_SUCCESSFUL if ok else paramiko.AUTH_FAILED


class StubHandle(SFTPHandle):
    def stat(self):
        return SFTPAttributes.from_stat(os.fstat(self.readfile.fileno()))

    def chattr(self, attr):
        SFTPServer.set_file_attr(self.filename, attr)
        return paramiko.SFTP_OK


class StubSFTP(SFTPServerInterface):
    root = ""

    def _real(self, path):
        return self.root + self.canonicalize(path)

    def list_folder(self, path):
        real = self._real(path)
        entries = []
        for name in os.listdir(real):
            attributes = SFTPAttributes.from_stat(os.stat(os.path.join(real, name)))
            attributes.filename = name
            entries.append(attributes)
        return entries

    def stat(self, path):
        try:
            return SFTPAttributes.from_stat(os.stat(self._real(path)))
        except OSError as exc:
            return SFTPServer.convert_errno(exc.errno)

    def lstat(self, path):
        try:
            return SFTPAttributes.from_stat(os.lstat(self._real(path)))
        except OSError as exc:
            return SFTPServer.convert_errno(exc.errno)

    def symlink(self, target_path, path):
        """A link to a path on the "remote" machine, which lives under its served directory."""
        try:
            os.symlink(self.root + target_path, self._real(path))
        except OSError as exc:
            return SFTPServer.convert_errno(exc.errno)
        return paramiko.SFTP_OK

    def open(self, path, flags, attr):
        real = self._real(path)
        try:
            descriptor = os.open(real, flags, 0o600)
            mode = "wb" if flags & os.O_WRONLY else "rb"
            handle = StubHandle(flags)
            handle.filename = real
            file_object = os.fdopen(descriptor, mode)
        except OSError as exc:
            return SFTPServer.convert_errno(exc.errno)
        handle.readfile = file_object
        handle.writefile = file_object
        return handle

    def remove(self, path):
        os.remove(self._real(path))
        return paramiko.SFTP_OK

    def rename(self, oldpath, newpath):
        os.rename(self._real(oldpath), self._real(newpath))
        return paramiko.SFTP_OK

    def posix_rename(self, oldpath, newpath):
        os.replace(self._real(oldpath), self._real(newpath))
        return paramiko.SFTP_OK

    def mkdir(self, path, attr):
        try:
            os.mkdir(self._real(path))
        except OSError as exc:
            return SFTPServer.convert_errno(exc.errno)
        return paramiko.SFTP_OK

    def chattr(self, path, attr):
        try:
            SFTPServer.set_file_attr(self._real(path), attr)
        except OSError as exc:
            return SFTPServer.convert_errno(exc.errno)
        return paramiko.SFTP_OK


class RemoteMachine:
    """Listens on a local port, a free one unless given. `files` is its file system directory."""

    def __init__(
        self,
        files: Path,
        authorized_key: paramiko.PKey,
        sftp: bool = True,
        real_shell: bool = False,
        port: int = 0,
    ):
        self.files = files
        # A machine without SFTP refuses the subsystem, as one whose login shell is a menu does.
        self.sftp = sftp
        self.real_shell = real_shell
        self.host_key = paramiko.ECDSAKey.generate()
        self.authorized_key = authorized_key
        self.socket = socket.socket()
        self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.socket.bind(("127.0.0.1", port))
        self.socket.listen(10)
        self.port = self.socket.getsockname()[1]
        self.transports: list[paramiko.Transport] = []
        # Every command the machine was asked to run, in order.
        self.commands: list[str] = []
        StubSFTP.root = str(files)
        self.thread = threading.Thread(target=self.serve, daemon=True)
        self.thread.start()

    def serve(self):
        while True:
            try:
                connection, _ = self.socket.accept()
            except OSError:
                return
            threading.Thread(target=self.handle, args=(connection,), daemon=True).start()

    def handle(self, connection):
        transport = paramiko.Transport(connection)
        transport.add_server_key(self.host_key)
        if self.sftp:
            transport.set_subsystem_handler("sftp", SFTPServer, StubSFTP)
        self.transports.append(transport)
        try:
            transport.start_server(
                server=StubServer(self.authorized_key, self.commands, self.real_shell)
            )
        except (paramiko.SSHException, OSError, EOFError):
            # A client that only reads the host key hangs up before the login.
            transport.close()

    def close(self):
        self.socket.close()
        for transport in self.transports:
            transport.close()
