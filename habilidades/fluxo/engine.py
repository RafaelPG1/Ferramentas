"""Motor do Fluxo (sem dependência de Qt): copiar, mover e excluir pastas.

Princípios:
  * copiar/mover: arquivo temporário -> verificação por hash -> ``os.replace`` (nunca deixa arquivo pela metade);
    mover = copiar + verificar + só então remover o original, arquivo a arquivo;
  * excluir: remoção em paralelo, com confirmação prévia e travas contra pastas essenciais;
  * conflito de nome: a interface é consultada **por arquivo** (substituir / manter ambos / pular);
  * qualquer falha em um arquivo passa pelo MESMO tratamento nas três operações:
    a interface pergunta "Tentar novamente", "Pular" ou "Cancelar";
  * cancelamento é respeitado a cada bloco lido / arquivo removido.
"""
from __future__ import annotations

import errno
import hashlib
import os
import shutil
import stat
import threading
import time
import uuid
from collections import deque
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field
from enum import Enum
from typing import Callable, Optional

CHUNK_SIZE = 4 * 1024 * 1024      # bloco de leitura/escrita
EMIT_INTERVAL = 0.10              # no máximo 10 atualizações de progresso por segundo
SPEED_WINDOW = 4.0                # janela (s) usada para suavizar a velocidade
TEMP_SUFFIX = ".fluxo-part"
DELETE_WORKERS = 8
DELETE_CHUNK = 256

_WIN_SHARING = (32, 33)           # arquivo em uso por outro processo
_WIN_DISK_FULL = (39, 112)
_WIN_NOT_EMPTY = 145


# --------------------------------------------------------------------------- #
# Tipos públicos
# --------------------------------------------------------------------------- #
class Mode(str, Enum):
    COPY = "copy"
    MOVE = "move"
    DELETE = "delete"


class ConflictPolicy(str, Enum):
    OVERWRITE = "overwrite"
    SKIP = "skip"
    KEEP_BOTH = "keep_both"


class ErrorChoice(str, Enum):
    RETRY = "retry"
    SKIP = "skip"
    CANCEL = "cancel"


class TransferError(Exception):
    """Erro com mensagem já pronta para o usuário."""


class FatalTransferError(TransferError):
    """Erro que inviabiliza o restante da operação (ex.: disco cheio)."""


class Cancelled(Exception):
    """Operação cancelada pelo usuário."""


class _SkipItem(Exception):
    """Interno: o usuário escolheu pular o arquivo atual (conflito)."""


@dataclass(frozen=True, slots=True)
class FileItem:
    rel: str                 # caminho relativo à pasta de destino (ex.: "Pasta/sub/a.txt" ou só "a.txt")
    size: int
    src: str = ""            # caminho absoluto do arquivo na origem


@dataclass(frozen=True, slots=True)
class DirItem:
    rel: str                 # relativo à pasta de destino
    src: str                 # caminho absoluto da pasta na origem


@dataclass(frozen=True, slots=True)
class Conflict:
    rel: str
    src_size: int
    dst_size: int


@dataclass(slots=True)
class Plan:
    sources: list[str]
    dest_parent: str
    target_root: str         # onde abrir ao terminar (a pasta criada, se foi uma só; senão o destino)
    files: list[FileItem]
    dirs: list[DirItem]
    conflicts: list[Conflict]
    warnings: list[str]
    total_bytes: int


@dataclass(slots=True)
class ConflictInfo:
    rel: str
    src_size: int
    src_mtime: float
    dst_size: int
    dst_mtime: float


@dataclass(slots=True)
class ConflictAnswer:
    policy: ConflictPolicy
    apply_all: bool = False


@dataclass(slots=True)
class ErrorInfo:
    mode: Mode
    rel: str
    message: str
    allow_skip: bool = True


@dataclass(slots=True)
class ErrorAnswer:
    choice: ErrorChoice
    apply_all: bool = False          # com SKIP: pular os próximos erros sem perguntar


@dataclass(slots=True)
class DeleteSummary:
    target: str
    name: str
    files: int
    folders: int
    total_bytes: int
    unreadable: int = 0              # itens que não puderam ser lidos na análise
    paths: list[str] = field(default_factory=list)
    items: int = 1                   # quantos itens a pessoa escolheu (pastas e/ou arquivos)


@dataclass(slots=True)
class Progress:
    phase: str                      # scanning | copying | verifying | moving | deleting | finishing
    current: str
    files_done: int
    files_total: int
    bytes_done: int
    bytes_total: int
    fraction: float                 # 0..1
    speed: float                    # bytes/s (copiar/mover) ou itens/s (excluir)
    eta: Optional[float]            # segundos ou None
    elapsed: float


@dataclass(slots=True)
class FileError:
    path: str
    message: str


@dataclass(slots=True)
class TransferResult:
    mode: Mode
    target_root: str = ""
    cancelled: bool = False
    fatal: Optional[str] = None
    files_total: int = 0
    files_done: int = 0
    files_skipped: int = 0
    files_failed: int = 0
    bytes_done: int = 0
    elapsed: float = 0.0
    source_removed: bool = False
    verified: bool = False
    errors: list[FileError] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    @property
    def has_issues(self) -> bool:
        return bool(self.errors or self.warnings)


# --------------------------------------------------------------------------- #
# Utilidades
# --------------------------------------------------------------------------- #
def format_size(n: float) -> str:
    """1536 -> '1,5 KB' (padrão pt-BR, base 1024 como o Explorer do Windows)."""
    n = float(max(n, 0))
    if n < 1024:
        return f"{int(n)} B"
    for unit in ("KB", "MB", "GB", "TB"):
        n /= 1024
        if n < 1024 or unit == "TB":
            text = f"{n:.0f}" if n >= 100 else f"{n:.1f}"
            return f"{text.replace('.', ',')} {unit}"
    return f"{int(n)} B"  # inalcançável


def format_duration(seconds: Optional[float]) -> str:
    if seconds is None or seconds != seconds or seconds < 0 or seconds > 99 * 3600:
        return "—"
    s = int(round(seconds))
    h, rem = divmod(s, 3600)
    m, s = divmod(rem, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m:02d}:{s:02d}"


def format_count(n: int) -> str:
    return f"{n:,}".replace(",", ".")


def long_path(path: str) -> str:
    """No Windows, prefixa com ``\\\\?\\`` para suportar caminhos > 260 caracteres."""
    if os.name != "nt":
        return path
    path = os.path.abspath(path)
    if path.startswith("\\\\?\\"):
        return path
    if path.startswith("\\\\"):
        return "\\\\?\\UNC\\" + path[2:]
    return "\\\\?\\" + path


def nearest_existing(path: str) -> str:
    path = os.path.abspath(path)
    while not os.path.exists(path):
        parent = os.path.dirname(path)
        if parent == path:
            break
        path = parent
    return path


def same_volume(a: str, b: str) -> bool:
    try:
        return os.stat(long_path(nearest_existing(a))).st_dev == os.stat(long_path(nearest_existing(b))).st_dev
    except OSError:
        return False


def unique_path(path: str) -> str:
    """'a.txt' -> 'a (2).txt' (primeiro nome livre)."""
    base, ext = os.path.splitext(path)
    n = 2
    while True:
        candidate = f"{base} ({n}){ext}"
        if not os.path.lexists(candidate):
            return candidate
        n += 1


def _winerror(exc: BaseException) -> Optional[int]:
    return getattr(exc, "winerror", None)


def is_disk_full(exc: BaseException) -> bool:
    return isinstance(exc, OSError) and (exc.errno == errno.ENOSPC or _winerror(exc) in _WIN_DISK_FULL)


def describe_error(exc: BaseException) -> str:
    """Traduz exceções de E/S em mensagens compreensíveis."""
    if isinstance(exc, TransferError):
        return str(exc)
    win = _winerror(exc)
    if win in _WIN_SHARING:
        return "Arquivo em uso por outro programa. Feche-o e tente novamente."
    if is_disk_full(exc):
        return "Espaço insuficiente no destino."
    if isinstance(exc, OSError) and (exc.errno == errno.ENOTEMPTY or win == _WIN_NOT_EMPTY):
        return "A pasta não está vazia (algum item não pôde ser removido)."
    if isinstance(exc, PermissionError):
        return "Acesso negado. Verifique as permissões ou se o arquivo é somente leitura."
    if isinstance(exc, FileNotFoundError):
        return "Arquivo não encontrado (removido ou renomeado durante a operação)."
    if isinstance(exc, OSError):
        if exc.errno == errno.ENAMETOOLONG or win == 206:
            return "Caminho longo demais para o sistema de arquivos de destino."
        if win in (123, 161) or exc.errno == errno.EINVAL:
            return "Nome de arquivo inválido para o destino."
        return f"Erro de leitura/gravação: {exc.strerror or exc}"
    return f"Erro inesperado: {exc}"


def _norm(path: str) -> str:
    return os.path.normcase(os.path.realpath(path))


def _as_list(value) -> list[str]:
    if value is None:
        return []
    return [value] if isinstance(value, str) else list(value)


def _name_of(path: str) -> str:
    return os.path.basename(path.rstrip("\\/")) or (path.replace(":", "").strip("\\/") or "Raiz")


@dataclass(slots=True)
class _Source:
    path: str
    name: str
    is_dir: bool


def resolve_targets(sources, dest_parent: str) -> tuple[list[_Source], str]:
    """Valida o que será copiado/movido (pastas e/ou arquivos) e a pasta de destino."""
    items = [s for s in _as_list(sources) if s]
    if not items:
        raise TransferError("Selecione o que será copiado ou movido.")
    if not dest_parent:
        raise TransferError("Selecione a pasta de destino.")
    dst = os.path.abspath(dest_parent)
    ndst = _norm(dst)

    result: list[_Source] = []
    seen: set[str] = set()
    for raw in items:
        path = os.path.abspath(raw)
        name = _name_of(path)
        if os.path.isdir(long_path(path)):
            is_dir = True
        elif os.path.isfile(long_path(path)):
            is_dir = False
        else:
            raise TransferError(f"“{name}” não existe ou não está acessível.")
        key = os.path.normcase(name)
        if key in seen:
            raise TransferError(f"Dois itens escolhidos têm o mesmo nome (“{name}”). Transfira-os separadamente.")
        seen.add(key)

        nsrc = _norm(path)
        if is_dir and (ndst == nsrc or ndst.startswith(nsrc.rstrip(os.sep) + os.sep)):
            raise TransferError("O destino não pode ser a própria pasta de origem nem uma subpasta dela.")
        target = os.path.join(dst, name)
        if _norm(target) == nsrc:
            raise TransferError(
                "A origem já está dentro desse destino. Escolha outra pasta de destino." if is_dir
                else "O arquivo já está nessa pasta. Escolha outra pasta de destino."
            )
        if os.path.lexists(long_path(target)):
            if is_dir and not os.path.isdir(long_path(target)):
                raise TransferError(f"Já existe um arquivo no destino com o nome da pasta “{name}”.")
            if not is_dir and os.path.isdir(long_path(target)):
                raise TransferError(f"Já existe uma pasta no destino com o nome do arquivo “{name}”.")
        result.append(_Source(path, name, is_dir))

    for outer in result:
        if not outer.is_dir:
            continue
        prefix = _norm(outer.path).rstrip(os.sep) + os.sep
        for inner in result:
            if inner is not outer and _norm(inner.path).startswith(prefix):
                raise TransferError("Um dos itens escolhidos está dentro de outra pasta que também foi escolhida.")
    return result, dst


def resolve_target(source: str, dest_parent: str) -> tuple[str, str, str]:
    """Atalho para um único item: devolve (origem, pasta de destino, caminho final)."""
    srcs, dst = resolve_targets([source], dest_parent)
    return srcs[0].path, dst, os.path.join(dst, srcs[0].name)


def protected_reason(path: str) -> Optional[str]:
    """Motivo pelo qual a pasta NÃO pode ser excluída (raiz de disco, pasta do usuário, do sistema...)."""
    if not path:
        return "Selecione a pasta que será excluída."
    p = os.path.abspath(path)
    if os.path.dirname(p) == p:
        return "Não é possível excluir a raiz de um disco."
    home = os.path.expanduser("~")
    labels: dict[str, str] = {}

    def add(candidate: Optional[str], label: str) -> None:
        if candidate:
            labels[_norm(candidate)] = label

    add(home, "a sua pasta de usuário")
    add(os.path.dirname(home), "a pasta que contém os usuários")
    for sub in ("Desktop", "Documents", "Downloads", "Pictures", "Music", "Videos", "OneDrive",
                "Área de Trabalho", "Documentos", "Imagens", "Músicas", "Vídeos"):
        add(os.path.join(home, sub), f"a pasta “{sub}”")
    for env in ("SystemRoot", "windir", "ProgramFiles", "ProgramFiles(x86)", "ProgramW6432", "ProgramData",
                "OneDrive", "OneDriveConsumer", "OneDriveCommercial"):
        add(os.environ.get(env), "uma pasta essencial do sistema")

    n = _norm(p)
    for env in ("SystemRoot", "windir", "ProgramFiles", "ProgramFiles(x86)", "ProgramW6432"):
        base = os.environ.get(env)
        if base and n.startswith(_norm(base).rstrip(os.sep) + os.sep):
            return "Este item fica dentro de uma pasta do sistema. Por segurança, o app não o exclui."
    if n in labels:
        return f"Esta pasta é {labels[n]}. Por segurança, o app não a exclui."
    prefix = n.rstrip(os.sep) + os.sep
    for key, label in labels.items():
        if key.startswith(prefix):
            return f"Esta pasta contém {label}. Por segurança, o app não a exclui."
    return None


def _windowed_speed(samples: deque, now: float, value: float) -> float:
    samples.append((now, value))
    while len(samples) > 2 and now - samples[0][0] > SPEED_WINDOW:
        samples.popleft()
    if len(samples) >= 2 and samples[-1][0] - samples[0][0] >= 0.3:
        return (samples[-1][1] - samples[0][1]) / (samples[-1][0] - samples[0][0])
    return 0.0


# --------------------------------------------------------------------------- #
# Varredura
# --------------------------------------------------------------------------- #
@dataclass(slots=True)
class _Tree:
    files: list[FileItem]
    dirs: list[str]
    links: list[str]            # atalhos/junções de pasta (não são percorridos)
    warnings: list[str]
    total: int


def _scan_tree(root: str, cancel: Optional[threading.Event], on_scan: Optional[Callable[[int], None]]) -> _Tree:
    files: list[FileItem] = []
    dirs: list[str] = []
    links: list[str] = []
    warnings: list[str] = []
    total = 0
    last = time.monotonic()
    stack: list[tuple[str, str]] = [("", long_path(root))]

    while stack:
        if cancel is not None and cancel.is_set():
            raise Cancelled
        rel_dir, abs_dir = stack.pop()
        try:
            with os.scandir(abs_dir) as it:
                entries = list(it)
        except OSError as exc:
            warnings.append(f"Pasta ignorada ({describe_error(exc)}): {rel_dir or '.'}")
            continue
        for entry in entries:
            rel = f"{rel_dir}{os.sep}{entry.name}" if rel_dir else entry.name
            try:
                is_junction = getattr(entry, "is_junction", lambda: False)()
                if is_junction or (entry.is_symlink() and entry.is_dir()):
                    links.append(rel)
                elif entry.is_dir(follow_symlinks=False):
                    dirs.append(rel)
                    stack.append((rel, entry.path))
                elif entry.is_file() or entry.is_symlink():
                    size = 0 if entry.is_symlink() and not entry.is_file() else entry.stat().st_size
                    files.append(FileItem(rel, size))
                    total += size
                else:
                    warnings.append(f"Item especial ignorado: {rel}")
            except OSError as exc:
                warnings.append(f"Item ignorado ({describe_error(exc)}): {rel}")
        now = time.monotonic()
        if on_scan is not None and now - last >= EMIT_INTERVAL:
            last = now
            on_scan(len(files))
    files.sort(key=lambda f: f.rel)
    if on_scan is not None:
        on_scan(len(files))
    return _Tree(files, dirs, links, warnings, total)


def build_plan(
    sources,
    dest_parent: str,
    cancel: Optional[threading.Event] = None,
    on_scan: Optional[Callable[[int], None]] = None,
) -> Plan:
    srcs, dst = resolve_targets(sources, dest_parent)
    files: list[FileItem] = []
    dirs: list[DirItem] = []
    warnings: list[str] = []
    total = 0
    offset = 0
    for s in srcs:
        if cancel is not None and cancel.is_set():
            raise Cancelled
        if not s.is_dir:                                           # arquivo avulso: só ele é transferido
            try:
                size = os.stat(long_path(s.path)).st_size
            except OSError as exc:
                warnings.append(f"Item ignorado ({describe_error(exc)}): {s.name}")
                continue
            files.append(FileItem(s.name, size, s.path))
            total += size
            offset += 1
            continue
        cb = (lambda n, o=offset: on_scan(o + n)) if on_scan is not None else None
        tree = _scan_tree(s.path, cancel, cb)
        offset += len(tree.files)
        dirs.append(DirItem(s.name, s.path))
        dirs.extend(DirItem(f"{s.name}{os.sep}{d}", os.path.join(s.path, d)) for d in tree.dirs)
        files.extend(FileItem(f"{s.name}{os.sep}{f.rel}", f.size, os.path.join(s.path, f.rel)) for f in tree.files)
        total += tree.total
        warnings.extend(tree.warnings)
        warnings.extend(f"Atalho de pasta ignorado: {s.name}{os.sep}{rel}" for rel in tree.links)
    files.sort(key=lambda f: f.rel)

    conflicts: list[Conflict] = []
    for item in files:
        try:
            st = os.lstat(long_path(os.path.join(dst, item.rel)))
        except OSError:
            continue
        conflicts.append(Conflict(item.rel, item.size, 0 if stat.S_ISDIR(st.st_mode) else st.st_size))
    target_root = os.path.join(dst, srcs[0].name) if len(srcs) == 1 and srcs[0].is_dir else dst
    if on_scan is not None:
        on_scan(len(files))
    return Plan([x.path for x in srcs], dst, target_root, files, dirs, conflicts, warnings, total)


# --------------------------------------------------------------------------- #
# Tratamento de erro compartilhado (copiar, mover e excluir)
# --------------------------------------------------------------------------- #
class _ErrorFlow:
    """Pergunta "Tentar novamente / Pular / Cancelar" e lembra o "pular os próximos"."""

    def __init__(self, mode: Mode, on_error: Optional[Callable[[ErrorInfo], Optional[ErrorAnswer]]],
                 result: TransferResult, samples: deque) -> None:
        self.mode, self.on_error, self.result, self._samples = mode, on_error, result, samples
        self._skip_all = False

    def ask(self, rel: str, exc: BaseException) -> ErrorChoice:
        allow_skip = not is_disk_full(exc)
        if self._skip_all and allow_skip:
            return ErrorChoice.SKIP
        if self.on_error is None:                       # sem interface: pula (ou aborta se disco cheio)
            return ErrorChoice.SKIP if allow_skip else ErrorChoice.CANCEL
        answer = self.on_error(ErrorInfo(self.mode, rel, describe_error(exc), allow_skip))
        self._samples.clear()                           # o tempo parado no diálogo não conta na velocidade
        if answer is None:
            return ErrorChoice.CANCEL
        if answer.choice is ErrorChoice.SKIP and not allow_skip:
            return ErrorChoice.CANCEL
        if answer.apply_all and answer.choice is ErrorChoice.SKIP:
            self._skip_all = True
        return answer.choice

    def run(self, rel: str, fn: Callable[[], None], *, note: str = "",
            before_retry: Optional[Callable[[], None]] = None,
            first_exc: Optional[BaseException] = None) -> bool:
        """Executa ``fn``. True = concluiu; False = usuário pulou (erro já registrado)."""
        exc = first_exc
        while True:
            if exc is None:
                try:
                    fn()
                    return True
                except (Cancelled, FatalTransferError, _SkipItem):
                    raise
                except (OSError, TransferError) as caught:
                    exc = caught
            choice = self.ask(rel, exc)
            if choice is ErrorChoice.RETRY:
                if before_retry is not None:
                    before_retry()
                exc = None
                continue
            if choice is ErrorChoice.SKIP:
                self.result.errors.append(FileError(rel, note + describe_error(exc)))
                return False
            if is_disk_full(exc):
                self.result.errors.append(FileError(rel, describe_error(exc)))
                raise FatalTransferError(
                    "O destino ficou sem espaço livre. A operação foi interrompida; "
                    "os arquivos originais foram preservados."
                ) from exc
            raise Cancelled


# --------------------------------------------------------------------------- #
# Copiar / mover
# --------------------------------------------------------------------------- #
class TransferEngine:
    def __init__(
        self,
        mode: Mode,
        sources,
        dest_parent: str,
        *,
        verify: bool = True,
        on_progress: Optional[Callable[[Progress], None]] = None,
        on_conflict: Optional[Callable[[ConflictInfo], Optional[ConflictAnswer]]] = None,
        on_error: Optional[Callable[[ErrorInfo], Optional[ErrorAnswer]]] = None,
        cancel_event: Optional[threading.Event] = None,
    ) -> None:
        self.mode = Mode(mode)
        if self.mode is Mode.DELETE:
            raise ValueError("Use DeleteEngine para excluir.")
        self.sources = sources
        self.dest_parent = dest_parent
        self.verify_opt = verify
        self._on_progress = on_progress
        self._on_conflict = on_conflict
        self._cancel = cancel_event or threading.Event()
        self.result = TransferResult(self.mode)

        self.plan: Optional[Plan] = None
        self.fast_move = False
        self.verify = False

        self._buf = bytearray(CHUNK_SIZE)
        self._mv = memoryview(self._buf)
        self._made: set[str] = set()
        self._sticky_policy: Optional[ConflictPolicy] = None
        self._decided: Optional[ConflictPolicy] = None

        self._phase = "scanning"
        self._current = ""
        self._t0 = 0.0
        self._last_emit = 0.0
        self._samples: deque[tuple[float, float]] = deque()
        self._errors = _ErrorFlow(self.mode, on_error, self.result, self._samples)
        self._files_total = 0
        self._files_processed = 0
        self._data_total = 0
        self._data_done = 0
        self._work_total = 0
        self._work_done = 0
        self._fw = 0     # trabalho já contabilizado do arquivo atual
        self._fd = 0     # bytes já contabilizados do arquivo atual
        self._weight = 1

    # ---- API ------------------------------------------------------------- #
    def cancel(self) -> None:
        self._cancel.set()

    def run(self) -> TransferResult:
        self._t0 = time.monotonic()
        res = self.result
        try:
            self._run()
        except Cancelled:
            res.cancelled = True
        except TransferError as exc:       # inclui FatalTransferError
            res.fatal = str(exc)
        finally:
            res.elapsed = time.monotonic() - self._t0
            res.bytes_done = self._data_done
            self._phase = "finishing"
            self._emit(force=True)
        return res

    # ---- fluxo principal --------------------------------------------------- #
    def _run(self) -> None:
        res = self.result
        plan = build_plan(self.sources, self.dest_parent, self._cancel, self._emit_scan)
        self.plan = plan
        res.target_root = plan.target_root
        res.warnings.extend(plan.warnings)
        res.files_total = len(plan.files)

        self.fast_move = self.mode is Mode.MOVE and all(same_volume(p, self.dest_parent) for p in plan.sources)
        self.verify = (self.verify_opt or self.mode is Mode.MOVE) and not self.fast_move
        self._weight = 2 if self.verify else 1
        res.verified = self.verify
        self._check_space(plan)

        self._files_total = len(plan.files)
        self._data_total = plan.total_bytes
        self._work_total = self._data_total * self._weight
        self._phase = "moving" if self.fast_move else "copying"

        self._make_dirs(plan)
        for item in plan.files:
            self._check_cancel()
            self._begin_file(item)
            try:
                done = self._errors.run(item.rel, lambda i=item: self._transfer(i), before_retry=self._rollback_file)
            except _SkipItem:
                self._drop(item)
                res.files_skipped += 1
                self._files_processed += 1
                self._emit()
                continue
            if done:
                res.files_done += 1
            else:
                self._drop(item)
                res.files_failed += 1
            self._files_processed += 1
            self._emit()

        if self.mode is Mode.MOVE:
            self._cleanup_source(plan)

    # ---- preparação -------------------------------------------------------- #
    def _check_space(self, plan: Plan) -> None:
        if self.fast_move:
            return
        need = plan.total_bytes - sum(c.dst_size for c in plan.conflicts)   # estimativa otimista (substituindo)
        try:
            free = shutil.disk_usage(nearest_existing(plan.dest_parent)).free
        except OSError:
            return
        if max(need, 0) > free:
            raise TransferError(
                f"Espaço insuficiente no destino: são necessários {format_size(need)} "
                f"e há apenas {format_size(free)} livres."
            )

    def _make_dirs(self, plan: Plan) -> None:
        try:
            self._ensure_dir(long_path(plan.dest_parent))
        except (OSError, TransferError) as exc:
            raise TransferError(f"Não foi possível criar a pasta de destino: {describe_error(exc)}") from exc
        for d in plan.dirs:
            try:
                self._ensure_dir(long_path(os.path.join(plan.dest_parent, d.rel)))
            except (OSError, TransferError) as exc:
                self.result.errors.append(FileError(d.rel, f"Não foi possível criar a pasta: {describe_error(exc)}"))

    def _ensure_dir(self, path: str) -> None:
        if path in self._made:
            return
        try:
            os.makedirs(path, exist_ok=True)
        except FileExistsError as exc:
            raise TransferError("Existe um arquivo no destino com o mesmo nome de uma pasta.") from exc
        self._made.add(path)

    # ---- conflitos de nome ------------------------------------------------ #
    def _conflict_policy(self, item: FileItem, src: str, st_dst: os.stat_result) -> ConflictPolicy:
        if self._sticky_policy is not None:
            return self._sticky_policy
        if self._decided is not None:                    # nova tentativa do mesmo arquivo: não pergunta de novo
            return self._decided
        if self._on_conflict is None:
            policy = ConflictPolicy.KEEP_BOTH            # sem interface: nunca sobrescreve
        else:
            try:
                src_mtime = os.stat(src).st_mtime
            except OSError:
                src_mtime = 0.0
            answer = self._on_conflict(ConflictInfo(item.rel, item.size, src_mtime, st_dst.st_size, st_dst.st_mtime))
            self._samples.clear()
            if answer is None or self._cancel.is_set():
                raise Cancelled
            policy = answer.policy
            if answer.apply_all:
                self._sticky_policy = policy
        self._decided = policy
        return policy

    # ---- transferência de um arquivo ------------------------------------- #
    def _transfer(self, item: FileItem) -> None:
        assert self.plan is not None
        src = long_path(item.src)
        dst = long_path(os.path.join(self.plan.dest_parent, item.rel))
        self._ensure_dir(os.path.dirname(dst))

        try:
            st_dst: Optional[os.stat_result] = os.lstat(dst)
        except FileNotFoundError:
            st_dst = None
        if st_dst is not None:
            if stat.S_ISDIR(st_dst.st_mode):
                raise TransferError("Já existe uma pasta com o mesmo nome deste arquivo no destino.")
            policy = self._conflict_policy(item, src, st_dst)
            if policy is ConflictPolicy.SKIP:
                raise _SkipItem
            if policy is ConflictPolicy.KEEP_BOTH:
                dst = unique_path(dst)

        if self.fast_move:
            try:
                self._rename(src, dst)
                self._bump(item.size, item.size)
                return
            except OSError as exc:
                if exc.errno != errno.EXDEV:
                    raise
                # Volumes diferentes na prática: cai para copiar + verificar.
                self.fast_move, self.verify, self._weight = False, True, 2
                self._phase = "copying"

        st0 = self._copy_file(src, dst, item)
        if self.mode is Mode.MOVE:
            self._errors.run(
                item.rel, lambda: self._remove_source(src, st0),
                note="Copiado, mas o original não pôde ser removido: ",
            )

    def _copy_file(self, src: str, dst: str, item: FileItem) -> os.stat_result:
        tmp = os.path.join(os.path.dirname(dst), f"~{uuid.uuid4().hex[:12]}{TEMP_SUFFIX}")
        hasher = hashlib.blake2b(digest_size=16) if self.verify else None
        copied = 0
        self._phase = "copying"
        try:
            st0 = os.stat(src)
            with self._open_source(src) as fin, open(tmp, "wb") as fout:
                while True:
                    self._check_cancel()
                    n = fin.readinto(self._mv)
                    if not n:
                        break
                    chunk = self._mv[:n]
                    if hasher is not None:
                        hasher.update(chunk)
                    fout.write(chunk)
                    copied += n
                    self._bump(n, n)
                fout.flush()
                if self.mode is Mode.MOVE:
                    os.fsync(fout.fileno())      # dados em disco antes de apagar o original
            if os.path.getsize(tmp) != copied:
                raise TransferError("O tamanho do arquivo gravado não confere com o original.")
            if hasher is not None:
                self._phase = "verifying"
                if self._digest_file(tmp) != hasher.digest():
                    raise TransferError(
                        "Falha na verificação de integridade: o conteúdo copiado difere do original."
                    )
            try:
                shutil.copystat(src, tmp)          # datas e atributos (melhor esforço)
            except OSError:
                pass
            self._replace(tmp, dst)
            self._phase = "copying"
            return st0
        except BaseException:
            self._discard(tmp)
            raise

    def _digest_file(self, path: str) -> bytes:
        h = hashlib.blake2b(digest_size=16)
        with open(path, "rb", buffering=0) as f:
            while True:
                self._check_cancel()
                n = f.readinto(self._mv)
                if not n:
                    break
                h.update(self._mv[:n])
                self._bump(0, n)
        return h.digest()

    def _open_source(self, path: str):
        for attempt in range(3):
            try:
                return open(path, "rb", buffering=0)
            except PermissionError as exc:
                if _winerror(exc) in _WIN_SHARING and attempt < 2:
                    self._check_cancel()
                    time.sleep(0.5)
                    continue
                raise
        raise AssertionError  # pragma: no cover

    @staticmethod
    def _replace(tmp: str, dst: str) -> None:
        try:
            os.replace(tmp, dst)
        except PermissionError:
            try:                                   # destino somente leitura (Windows)
                os.chmod(dst, stat.S_IWRITE | stat.S_IREAD)
            except OSError:
                pass
            os.replace(tmp, dst)

    _rename = _replace

    @staticmethod
    def _discard(path: str) -> None:
        try:
            os.remove(path)
        except FileNotFoundError:
            return
        except PermissionError:
            try:
                os.chmod(path, stat.S_IWRITE | stat.S_IREAD)
                os.remove(path)
            except OSError:
                pass
        except OSError:
            pass

    @staticmethod
    def _remove_source(src: str, st0: os.stat_result) -> None:
        st1 = os.stat(src)
        if (st1.st_size, st1.st_mtime_ns) != (st0.st_size, st0.st_mtime_ns):
            raise TransferError(
                "O arquivo foi modificado durante a movimentação. O original foi mantido "
                "e há uma cópia no destino."
            )
        _remove_file(src)

    def _cleanup_source(self, plan: Plan) -> None:
        """Remove da origem as pastas que ficaram vazias (mover não pode deixar rastro).

        ``rmdir`` só remove pasta vazia, então nunca apaga dado. No Windows a remoção pode falhar por um
        instante (Explorador, antivírus, indexador ou OneDrive segurando a pasta; atributo somente leitura),
        por isso tentamos de novo algumas vezes e, se não der, AVISAMOS em vez de ignorar.
        Arquivos avulsos já foram removidos um a um; a pasta onde estavam nunca é tocada.
        """
        self._phase = "finishing"
        self._current = ""
        self._emit(force=True)
        res = self.result
        clean = not (res.files_failed or res.files_skipped or res.errors)
        attempts = 6 if clean else 1          # com falhas/ignorados é normal sobrar pasta com arquivos

        pending = sorted(plan.dirs, key=lambda d: len(d.src), reverse=True)     # as mais profundas primeiro
        last_error: dict[str, str] = {}
        for attempt in range(attempts):
            still: list[DirItem] = []
            for d in pending:
                mirror = os.path.join(plan.dest_parent, d.rel)
                if not os.path.isdir(long_path(mirror)):      # nunca remove o que não existe no destino
                    continue
                if not os.path.lexists(long_path(d.src)):
                    continue
                try:
                    _rmdir(d.src)
                except OSError as exc:
                    still.append(d)
                    last_error[d.src] = describe_error(exc)
            pending = still
            if not pending:
                break
            if attempt < attempts - 1:
                time.sleep(0.5)

        res.source_removed = all(not os.path.lexists(long_path(p)) for p in plan.sources)
        if pending and clean:
            reason = last_error.get(pending[-1].src, "motivo desconhecido")
            where = "a pasta de origem" if any(os.sep not in d.rel for d in pending) else "pastas vazias na origem"
            res.warnings.append(
                f"Todos os arquivos foram movidos, mas não foi possível remover {where} ({reason}). "
                "Feche programas que possam estar usando a pasta (como o Explorador de Arquivos) "
                "e apague o que sobrou manualmente: são só pastas vazias."
            )

    # ---- contabilidade de progresso ------------------------------------- #
    def _check_cancel(self) -> None:
        if self._cancel.is_set():
            raise Cancelled

    def _begin_file(self, item: FileItem) -> None:
        self._fw = self._fd = 0
        self._decided = None
        self._current = item.rel

    def _rollback_file(self) -> None:
        """Nova tentativa do mesmo arquivo: desfaz o que a tentativa anterior já tinha contado."""
        self._data_done -= self._fd
        self._work_done -= self._fw
        self._fw = self._fd = 0

    def _bump(self, data: int, work: int) -> None:
        self._data_done += data
        self._work_done += work
        self._fd += data
        self._fw += work
        if self._work_done > self._work_total:     # arquivo cresceu / fallback de rename
            self._work_total = self._work_done
        if self._data_done > self._data_total:
            self._data_total = self._data_done
        self._emit()

    def _drop(self, item: FileItem) -> None:
        """Retira do total o que não será mais processado, mantendo o percentual coerente."""
        self._work_total -= max(item.size * self._weight - self._fw, 0)
        self._data_total -= max(item.size - self._fd, 0)

    def _emit_scan(self, found: int) -> None:
        if self._on_progress is None:
            return
        self._on_progress(Progress("scanning", "", 0, found, 0, 0, 0.0, 0.0, None, time.monotonic() - self._t0))

    def _emit(self, force: bool = False) -> None:
        if self._on_progress is None:
            return
        now = time.monotonic()
        if not force and now - self._last_emit < EMIT_INTERVAL:
            return
        self._last_emit = now

        speed = _windowed_speed(self._samples, now, self._work_done)
        remaining = max(self._work_total - self._work_done, 0)
        eta = remaining / speed if speed > 1 and remaining else (0.0 if not remaining else None)

        if self._work_total > 0:
            fraction = self._work_done / self._work_total
        elif self._files_total > 0:
            fraction = self._files_processed / self._files_total
        else:
            fraction = 0.0
        self._on_progress(
            Progress(
                phase=self._phase,
                current=self._current,
                files_done=self._files_processed,
                files_total=self._files_total,
                bytes_done=self._data_done,
                bytes_total=self._data_total,
                fraction=min(max(fraction, 0.0), 1.0),
                speed=speed,
                eta=eta,
                elapsed=now - self._t0,
            )
        )


# --------------------------------------------------------------------------- #
# Remoção de arquivos e pastas (usada por mover e excluir)
# --------------------------------------------------------------------------- #
def _remove_file(path: str) -> None:
    try:
        os.remove(path)
    except PermissionError:
        if os.name != "nt":
            raise
        os.chmod(path, stat.S_IWRITE | stat.S_IREAD)       # arquivo somente leitura
        os.remove(path)


def _rmdir(path: str) -> None:
    p = long_path(path)
    try:
        os.rmdir(p)
    except PermissionError:
        if os.name != "nt":
            raise
        os.chmod(p, stat.S_IWRITE | stat.S_IREAD)          # pasta somente leitura
        os.rmdir(p)


def _remove_dir_with_retries(path: str) -> None:
    """Pasta pode estar "presa" por um instante (Explorador, antivírus...): tenta 4x antes de reportar."""
    last: Optional[OSError] = None
    for attempt in range(4):
        try:
            _rmdir(path)
            return
        except FileNotFoundError:
            return
        except OSError as exc:
            last = exc
            if attempt < 3:
                time.sleep(0.3)
    assert last is not None
    raise last


def _remove_link(path: str) -> None:
    """Remove só o atalho/junção, nunca o conteúdo apontado."""
    p = long_path(path)
    try:
        os.rmdir(p)
    except OSError:
        os.unlink(p)


@dataclass(slots=True)
class _DelTree:
    files: list[FileItem]
    dirs: list[DirItem]
    links: list[DirItem]         # atalhos/junções de pasta: remove-se só o atalho
    warnings: list[str]
    total: int


def _is_dir_link(path: str) -> bool:
    if os.path.islink(path):
        return os.path.isdir(path)
    return bool(getattr(os.path, "isjunction", lambda p: False)(path))


def _validate_delete_targets(targets) -> list[str]:
    paths = [os.path.abspath(t) for t in _as_list(targets) if t]
    if not paths:
        raise TransferError("Selecione o que será excluído.")
    for path in paths:
        reason = protected_reason(path)
        if reason:
            raise TransferError(reason)
        if not os.path.lexists(long_path(path)):
            raise TransferError(f"“{_name_of(path)}” não existe ou não está acessível.")
    return paths


def _collect_delete(paths: list[str], cancel: Optional[threading.Event],
                    on_scan: Optional[Callable[[int], None]]) -> _DelTree:
    """Lista EXATAMENTE o que foi escolhido: arquivo avulso = só ele; pasta = ela e tudo dentro."""
    files: list[FileItem] = []
    dirs: list[DirItem] = []
    links: list[DirItem] = []
    warnings: list[str] = []
    total = 0
    offset = 0
    for path in paths:
        if cancel is not None and cancel.is_set():
            raise Cancelled
        name = _name_of(path)
        if _is_dir_link(path):
            links.append(DirItem(name, path))
        elif os.path.isdir(long_path(path)):
            cb = (lambda n, o=offset: on_scan(o + n)) if on_scan is not None else None
            tree = _scan_tree(path, cancel, cb)
            offset += len(tree.files)
            dirs.append(DirItem(name, path))
            dirs.extend(DirItem(f"{name}{os.sep}{d}", os.path.join(path, d)) for d in tree.dirs)
            files.extend(FileItem(f"{name}{os.sep}{f.rel}", f.size, os.path.join(path, f.rel)) for f in tree.files)
            links.extend(DirItem(f"{name}{os.sep}{r}", os.path.join(path, r)) for r in tree.links)
            total += tree.total
            warnings.extend(tree.warnings)
        else:
            try:
                size = os.lstat(long_path(path)).st_size
            except OSError as exc:
                warnings.append(f"Item ignorado ({describe_error(exc)}): {name}")
                continue
            files.append(FileItem(name, size, path))
            total += size
            offset += 1
    files.sort(key=lambda f: f.rel)
    return _DelTree(files, dirs, links, warnings, total)


def _delete_summary(paths: list[str], tree: _DelTree) -> DeleteSummary:
    name = _name_of(paths[0]) if len(paths) == 1 else f"{len(paths)} itens"
    return DeleteSummary(
        target=paths[0] if len(paths) == 1 else ", ".join(_name_of(p) for p in paths),
        name=name, files=len(tree.files), folders=len(tree.dirs) + len(tree.links),
        total_bytes=tree.total, unreadable=len(tree.warnings), paths=list(paths), items=len(paths),
    )


def analyze_targets(targets, cancel: Optional[threading.Event] = None) -> DeleteSummary:
    """Só LÊ (nunca apaga) e diz o que uma exclusão removeria. Recusa itens protegidos."""
    paths = _validate_delete_targets(targets)
    return _delete_summary(paths, _collect_delete(paths, cancel, None))


analyze_folder = analyze_targets            # nome antigo, mantido por compatibilidade


# --------------------------------------------------------------------------- #
# Excluir
# --------------------------------------------------------------------------- #
class DeleteEngine:
    """Exclui pastas e/ou arquivos escolhidos: confirma, apaga arquivos em paralelo e depois as pastas.

    Escolher um arquivo avulso exclui só aquele arquivo; a pasta onde ele está não é tocada.
    """

    def __init__(
        self,
        targets,
        *,
        on_progress: Optional[Callable[[Progress], None]] = None,
        confirm: Optional[Callable[[DeleteSummary], bool]] = None,
        on_error: Optional[Callable[[ErrorInfo], Optional[ErrorAnswer]]] = None,
        cancel_event: Optional[threading.Event] = None,
    ) -> None:
        self.targets = targets
        self._on_progress = on_progress
        self._confirm = confirm
        self._cancel = cancel_event or threading.Event()
        listed = [os.path.abspath(t) for t in _as_list(targets) if t]
        self.result = TransferResult(Mode.DELETE, target_root=listed[0] if len(listed) == 1 else "")
        self._samples: deque[tuple[float, float]] = deque()
        self._errors = _ErrorFlow(Mode.DELETE, on_error, self.result, self._samples)
        self._t0 = 0.0
        self._last_emit = 0.0
        self._phase = "scanning"
        self._current = ""
        self._files_total = 0
        self._items_total = 1
        self._items_done = 0
        self._files_done = 0
        self._bytes_total = 0
        self._bytes_done = 0

    def cancel(self) -> None:
        self._cancel.set()

    def run(self) -> TransferResult:
        self._t0 = time.monotonic()
        res = self.result
        try:
            self._run()
        except Cancelled:
            res.cancelled = True
        except TransferError as exc:
            res.fatal = str(exc)
        finally:
            res.elapsed = time.monotonic() - self._t0
            res.bytes_done = self._bytes_done
            self._phase = "finishing"
            self._emit(force=True)
        return res

    # ---- fluxo ------------------------------------------------------------ #
    def _run(self) -> None:
        res = self.result
        paths = _validate_delete_targets(self.targets)
        tree = _collect_delete(paths, self._cancel, self._emit_scan)
        res.warnings.extend(tree.warnings)
        res.files_total = len(tree.files)
        self._files_total = len(tree.files)
        self._bytes_total = tree.total
        self._items_total = len(tree.files) + len(tree.links) + len(tree.dirs)

        if self._confirm is not None and not self._confirm(_delete_summary(paths, tree)):
            raise Cancelled
        self._samples.clear()

        self._phase = "deleting"
        failures = self._delete_files_parallel(tree.files)

        blocked: set[str] = set()                      # pastas que ainda têm arquivos que não saíram
        for item, exc in failures:
            self._check_cancel()
            self._current = item.rel
            path = long_path(item.src)
            if self._errors.run(item.rel, lambda p=path: _remove_file(p), first_exc=exc):
                self._files_done += 1
                self._bytes_done += item.size
                res.files_done += 1
            else:
                res.files_failed += 1
                parent = os.path.dirname(item.src)
                while parent and parent not in blocked:
                    blocked.add(parent)
                    nxt = os.path.dirname(parent)
                    if nxt == parent:
                        break
                    parent = nxt
            self._items_done += 1
            self._emit()

        self._phase = "removing_dirs"
        for link in tree.links:                        # atalhos: remove só o atalho
            self._check_cancel()
            self._current = link.rel
            self._errors.run(link.rel, lambda src=link.src: _remove_link(src))
            self._items_done += 1
            self._emit()
        for d in sorted(tree.dirs, key=lambda x: len(x.src), reverse=True):
            self._check_cancel()
            if d.src in blocked:                       # contém arquivo pulado: é esperado que fique
                self._items_done += 1
                continue
            self._current = d.rel
            self._errors.run(d.rel, lambda src=d.src: _remove_dir_with_retries(src))
            self._items_done += 1
            self._emit()
        res.source_removed = all(not os.path.lexists(long_path(p)) for p in paths)

    def _delete_files_parallel(self, files: list[FileItem]) -> list[tuple[FileItem, BaseException]]:
        """Apaga em paralelo; devolve as falhas para o tratamento "tentar novamente / pular"."""
        failures: list[tuple[FileItem, BaseException]] = []
        chunks = [files[i:i + DELETE_CHUNK] for i in range(0, len(files), DELETE_CHUNK)]
        if not chunks:
            return failures
        with ThreadPoolExecutor(max_workers=DELETE_WORKERS) as pool:
            futures = [pool.submit(self._delete_chunk, chunk) for chunk in chunks]
            for fut in as_completed(futures):
                count, nbytes, failed, last = fut.result()
                self._files_done += count
                self._bytes_done += nbytes
                self._items_done += count + len(failed)
                self.result.files_done += count
                failures.extend(failed)
                if last:
                    self._current = last
                self._emit()
                if self._cancel.is_set():
                    for f in futures:
                        f.cancel()
                    break
        self._check_cancel()
        return failures

    def _delete_chunk(self, chunk: list[FileItem]):
        count = nbytes = 0
        failed: list[tuple[FileItem, BaseException]] = []
        last = ""
        for item in chunk:
            if self._cancel.is_set():
                break
            try:
                _remove_file(long_path(item.src))
                count += 1
                nbytes += item.size
                last = item.rel
            except OSError as exc:
                failed.append((item, exc))
        return count, nbytes, failed, last

    # ---- progresso -------------------------------------------------------- #
    def _check_cancel(self) -> None:
        if self._cancel.is_set():
            raise Cancelled

    def _emit_scan(self, found: int) -> None:
        if self._on_progress is None:
            return
        self._on_progress(Progress("scanning", "", 0, found, 0, 0, 0.0, 0.0, None, time.monotonic() - self._t0))

    def _emit(self, force: bool = False) -> None:
        if self._on_progress is None:
            return
        now = time.monotonic()
        if not force and now - self._last_emit < EMIT_INTERVAL:
            return
        self._last_emit = now
        speed = _windowed_speed(self._samples, now, self._items_done)       # itens por segundo
        remaining = max(self._items_total - self._items_done, 0)
        eta = remaining / speed if speed > 0 and remaining else (0.0 if not remaining else None)
        self._on_progress(
            Progress(
                phase=self._phase,
                current=self._current,
                files_done=self._files_done,
                files_total=self._files_total,
                bytes_done=self._bytes_done,
                bytes_total=self._bytes_total,
                fraction=min(max(self._items_done / max(self._items_total, 1), 0.0), 1.0),
                speed=speed,
                eta=eta,
                elapsed=now - self._t0,
            )
        )
