"""Trava de rede do 'modo local': enquanto ativa, QUALQUER conexão que não seja da própria máquina (loopback) falha.

É uma segunda trava, além das variáveis HF_HUB_OFFLINE / LEGENDADOR_OFFLINE: se alguma biblioteca tentar falar com a
internet durante o trabalho (tradução, voz online, download de modelo, telemetria), a conexão é recusada e a tentativa
vai para a saída de erro com o prefixo [BLOQUEADO]. Vem do projeto atualizado do Legendador (bloqueio_rede.py); aqui
ela é ligada e desligada pelo motor (`ativar()` / `desativar()`) em vez de rodar um script por baixo.

Limite: só vale para o Python deste processo. Programas externos (o FFmpeg) não passam por aqui; o FFmpeg é chamado só
com arquivos locais, mas esta trava não o impede de abrir sockets por conta própria.
"""
import socket
import sys

_LOCAIS = {"127.0.0.1", "::1", "localhost", "::ffff:127.0.0.1"}

_ORIGINAIS = {
    "connect": socket.socket.connect,
    "connect_ex": socket.socket.connect_ex,
    "getaddrinfo": socket.getaddrinfo,
    "gethostbyname": socket.gethostbyname,
    "gethostbyname_ex": socket.gethostbyname_ex,
}


def _local(host):
    if host is None or host == "":
        return True
    if isinstance(host, bytes):
        host = host.decode("ascii", "ignore")
    return host in _LOCAIS or (isinstance(host, str) and host.startswith("127."))


def _negar(onde, host):
    print(f"[BLOQUEADO] tentativa de acesso à rede ({onde}): {host}", file=sys.stderr, flush=True)
    raise OSError(f"Rede bloqueada pelo modo local ({host})")


def _endereco_externo(sock, endereco):
    return (sock.family in (socket.AF_INET, socket.AF_INET6) and isinstance(endereco, tuple) and bool(endereco)
            and not _local(endereco[0]))


def _connect(self, endereco):
    if _endereco_externo(self, endereco):
        _negar("connect", endereco[0])
    return _ORIGINAIS["connect"](self, endereco)


def _connect_ex(self, endereco):
    if _endereco_externo(self, endereco):
        _negar("connect_ex", endereco[0])
    return _ORIGINAIS["connect_ex"](self, endereco)


def _getaddrinfo(host, *a, **k):
    if not _local(host):
        _negar("DNS", host)
    return _ORIGINAIS["getaddrinfo"](host, *a, **k)


def _gethostbyname(host):
    if not _local(host):
        _negar("DNS", host)
    return _ORIGINAIS["gethostbyname"](host)


def _gethostbyname_ex(host):
    if not _local(host):
        _negar("DNS", host)
    return _ORIGINAIS["gethostbyname_ex"](host)


def ativar():
    """Liga a trava. Retorna True (para `if bloqueio_rede.ativar(): ... desativar()`)."""
    socket.socket.connect = _connect
    socket.socket.connect_ex = _connect_ex
    socket.getaddrinfo = _getaddrinfo
    socket.gethostbyname = _gethostbyname
    socket.gethostbyname_ex = _gethostbyname_ex
    return True


def desativar():
    """Desliga a trava e devolve as funções originais do `socket`."""
    socket.socket.connect = _ORIGINAIS["connect"]
    socket.socket.connect_ex = _ORIGINAIS["connect_ex"]
    socket.getaddrinfo = _ORIGINAIS["getaddrinfo"]
    socket.gethostbyname = _ORIGINAIS["gethostbyname"]
    socket.gethostbyname_ex = _ORIGINAIS["gethostbyname_ex"]


def ativa():
    return socket.socket.connect is _connect
