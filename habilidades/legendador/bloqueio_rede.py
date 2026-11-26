"""Roda um script Python bloqueando QUALQUER conexão de rede que não seja local (loopback).

Uso:  python bloqueio_rede.py caminho\\main.py [argumentos...]

É a trava do "modo privado": se alguma biblioteca tentar falar com a internet (tradução, voz online,
download de modelo, telemetria), a conexão falha e a tentativa é registrada na saída de erro com o
prefixo [BLOQUEADO].

Limite: só vale para o Python deste processo. Programas externos (FFmpeg) não passam por aqui; o FFmpeg é
chamado só com arquivos locais, mas esta trava não o impede de abrir sockets por conta própria."""
import runpy
import socket
import sys
from pathlib import Path

_LOCAIS = {"127.0.0.1", "::1", "localhost", "::ffff:127.0.0.1"}


def _local(host):
    if host is None or host == "":
        return True
    if isinstance(host, bytes):
        host = host.decode("ascii", "ignore")
    return host in _LOCAIS or (isinstance(host, str) and host.startswith("127."))


def _negar(onde, host):
    print(f"[BLOQUEADO] tentativa de acesso à rede ({onde}): {host}", file=sys.stderr, flush=True)
    raise OSError(f"Rede bloqueada pelo modo privado ({host})")


def _endereco_externo(self, address):
    return (self.family in (socket.AF_INET, socket.AF_INET6) and isinstance(address, tuple) and address
            and not _local(address[0]))


_connect = socket.socket.connect
_connect_ex = socket.socket.connect_ex
_getaddrinfo = socket.getaddrinfo
_gethostbyname = socket.gethostbyname
_gethostbyname_ex = socket.gethostbyname_ex


def _connect_bloq(self, address):
    if _endereco_externo(self, address):
        _negar("connect", address[0])
    return _connect(self, address)


def _connect_ex_bloq(self, address):
    if _endereco_externo(self, address):
        _negar("connect_ex", address[0])
    return _connect_ex(self, address)


def _getaddrinfo_bloq(host, *a, **k):
    if not _local(host):
        _negar("DNS", host)
    return _getaddrinfo(host, *a, **k)


def _gethostbyname_bloq(host):
    if not _local(host):
        _negar("DNS", host)
    return _gethostbyname(host)


def _gethostbyname_ex_bloq(host):
    if not _local(host):
        _negar("DNS", host)
    return _gethostbyname_ex(host)


def ativar():
    socket.socket.connect = _connect_bloq
    socket.socket.connect_ex = _connect_ex_bloq
    socket.getaddrinfo = _getaddrinfo_bloq
    socket.gethostbyname = _gethostbyname_bloq
    socket.gethostbyname_ex = _gethostbyname_ex_bloq


if __name__ == "__main__":
    if len(sys.argv) < 2:
        sys.exit("uso: python bloqueio_rede.py script.py [argumentos...]")
    alvo = Path(sys.argv[1]).resolve()
    ativar()
    sys.argv = [str(alvo)] + sys.argv[2:]
    sys.path.insert(0, str(alvo.parent))
    runpy.run_path(str(alvo), run_name="__main__")
