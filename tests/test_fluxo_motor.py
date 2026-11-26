import errno
import os
import threading
import time

import pytest

import engine
from engine import (
    ConflictAnswer, ConflictPolicy, DeleteEngine, ErrorAnswer, ErrorChoice, Mode, TransferEngine,
    TransferError, build_plan, format_duration, format_size, protected_reason, resolve_target,
)


# ---------- helpers ------------------------------------------------------- #
def make_tree(root, big=0):
    (root / "docs" / "sub").mkdir(parents=True)
    (root / "vazia").mkdir()
    (root / "a.txt").write_text("alpha")
    (root / "docs" / "b.txt").write_text("beta" * 100)
    (root / "docs" / "sub" / "c.bin").write_bytes(os.urandom(300_000))
    (root / "zero.dat").write_bytes(b"")
    if big:
        (root / "grande.bin").write_bytes(os.urandom(big))
    old = 1_600_000_000
    os.utime(root / "a.txt", (old, old))


def snapshot(root):
    out = {}
    for dp, dn, fn in os.walk(root):
        for d in dn:
            out[os.path.relpath(os.path.join(dp, d), root) + os.sep] = None
        for f in fn:
            p = os.path.join(dp, f)
            with open(p, "rb") as fh:
                out[os.path.relpath(p, root)] = fh.read()
    return out


def run(mode, src, dst, **kw):
    events = []
    eng = TransferEngine(mode, str(src), str(dst), on_progress=events.append, **kw)
    return eng, eng.run(), events


@pytest.fixture
def dirs(tmp_path):
    src, dst = tmp_path / "origem", tmp_path / "destino"
    src.mkdir(), dst.mkdir()
    make_tree(src)
    return src, dst


# ---------- cópia ----------------------------------------------------------- #
def test_copy_preserves_structure_content_and_mtime(dirs):
    src, dst = dirs
    before = snapshot(src)
    _, res, _ = run(Mode.COPY, src, dst)
    assert not res.fatal and not res.errors and not res.cancelled
    assert snapshot(dst / "origem") == before          # estrutura + conteúdo + pasta vazia
    assert snapshot(src) == before                     # origem intacta
    assert int((dst / "origem" / "a.txt").stat().st_mtime) == 1_600_000_000
    assert res.files_done == 4 and res.files_total == 4
    assert not list(dst.rglob("*" + engine.TEMP_SUFFIX))


def test_progress_is_monotonic_and_reaches_100(tmp_path, monkeypatch):
    src, dst = tmp_path / "s", tmp_path / "d"
    src.mkdir(), dst.mkdir()
    make_tree(src, big=20_000_000)
    clock = {"t": 0.0}

    def fake_monotonic():
        clock["t"] += 0.05                      # cada chamada "passa" 50 ms
        return clock["t"]

    monkeypatch.setattr(engine.time, "monotonic", fake_monotonic)
    _, res, events = run(Mode.COPY, src, dst)
    fr = [e.fraction for e in events if e.phase != "scanning"]
    assert fr == sorted(fr) and fr[-1] == pytest.approx(1.0)
    assert any(e.speed > 0 for e in events)
    assert any(e.eta is not None and e.eta >= 0 for e in events)
    assert events[-1].files_done == events[-1].files_total == res.files_done


def spy_digest(monkeypatch):
    phases = []
    original = TransferEngine._digest_file

    def spy(self, path):
        phases.append(self._phase)
        return original(self, path)

    monkeypatch.setattr(TransferEngine, "_digest_file", spy)
    return phases


def test_verify_toggle_for_copy(dirs, monkeypatch):
    src, dst = dirs
    phases = spy_digest(monkeypatch)
    run(Mode.COPY, src, dst, verify=False)
    assert phases == []
    run(Mode.COPY, src, dst, verify=True)
    assert phases and set(phases) == {"verifying"}


# ---------- mover ----------------------------------------------------------- #
def test_move_same_volume_is_rename_and_removes_source(dirs):
    src, dst = dirs
    before = snapshot(src)
    ino = (src / "docs" / "b.txt").stat().st_ino
    eng, res, _ = run(Mode.MOVE, src, dst)
    assert eng.fast_move
    assert snapshot(dst / "origem") == before
    assert not src.exists() and res.source_removed
    assert (dst / "origem" / "docs" / "b.txt").stat().st_ino == ino


def test_move_cross_volume_copies_verifies_then_deletes(dirs, monkeypatch):
    src, dst = dirs
    monkeypatch.setattr(engine, "same_volume", lambda a, b: False)
    before = snapshot(src)
    phases = spy_digest(monkeypatch)
    eng, res, events = run(Mode.MOVE, src, dst, verify=False)
    assert not eng.fast_move and eng.verify                 # mover sempre verifica
    assert len(phases) == 4
    assert snapshot(dst / "origem") == before
    assert not src.exists() and res.files_done == 4


def test_move_keeps_source_when_verification_fails(dirs, monkeypatch):
    src, dst = dirs
    monkeypatch.setattr(engine, "same_volume", lambda a, b: False)
    monkeypatch.setattr(TransferEngine, "_digest_file", lambda self, p: b"corrompido")
    before = snapshot(src)
    _, res, _ = run(Mode.MOVE, src, dst)
    assert res.files_failed == 4                            # inclusive o arquivo vazio
    files = lambda snap: {k: v for k, v in snap.items() if v is not None}
    assert files(snapshot(src)) == files(before)            # nenhum arquivo foi apagado da origem
    assert (dst / "origem" / "vazia").is_dir()              # pasta vazia existe no destino
    assert not list(dst.rglob("*.bin")) and not list(dst.rglob("*.txt"))
    assert not list(dst.rglob("*" + engine.TEMP_SUFFIX))
    assert all("integridade" in e.message for e in res.errors)


def test_move_detects_source_modified_during_transfer(dirs, monkeypatch):
    src, dst = dirs
    monkeypatch.setattr(engine, "same_volume", lambda a, b: False)
    original = TransferEngine._digest_file

    def digest_then_touch(self, path):
        d = original(self, path)
        target = src / "a.txt"
        if path.endswith(engine.TEMP_SUFFIX) and target.exists():
            target.write_text("alterado durante a cópia!")
        return d

    monkeypatch.setattr(TransferEngine, "_digest_file", digest_then_touch)
    _, res, _ = run(Mode.MOVE, src, dst)
    assert (src / "a.txt").read_text() == "alterado durante a cópia!"   # original preservado
    assert any("modificado" in e.message for e in res.errors)


# ---------- conflitos ------------------------------------------------------ #
def prepare_conflict(dirs):
    src, dst = dirs
    run(Mode.COPY, src, dst)
    (src / "a.txt").write_text("NOVO")
    return src, dst


def test_conflicts_are_reported_to_callback_and_overwrite(dirs):
    src, dst = prepare_conflict(dirs)
    seen = []
    eng = TransferEngine(Mode.COPY, str(src), str(dst),
                         on_conflict=lambda info: seen.append(info.rel) or ConflictAnswer(ConflictPolicy.OVERWRITE))
    res = eng.run()
    assert len(seen) == 4 and res.files_done == 4          # perguntou arquivo por arquivo
    assert (dst / "origem" / "a.txt").read_text() == "NOVO"


def test_conflict_skip(dirs):
    src, dst = prepare_conflict(dirs)
    res = TransferEngine(Mode.COPY, str(src), str(dst), on_conflict=lambda i: ConflictAnswer(ConflictPolicy.SKIP, True)).run()
    assert res.files_skipped == 4 and res.files_done == 0
    assert (dst / "origem" / "a.txt").read_text() == "alpha"


def test_conflict_keep_both_and_cancel(dirs):
    src, dst = prepare_conflict(dirs)
    res = TransferEngine(Mode.COPY, str(src), str(dst), on_conflict=lambda i: ConflictAnswer(ConflictPolicy.KEEP_BOTH, True)).run()
    assert (dst / "origem" / "a (2).txt").read_text() == "NOVO"
    assert (dst / "origem" / "a.txt").read_text() == "alpha" and res.files_done == 4
    res = TransferEngine(Mode.COPY, str(src), str(dst), on_conflict=lambda i: None).run()
    assert res.cancelled and res.files_done == 0


def test_move_skip_leaves_skipped_files_in_source(dirs):
    src, dst = prepare_conflict(dirs)
    res = TransferEngine(Mode.MOVE, str(src), str(dst), on_conflict=lambda i: ConflictAnswer(ConflictPolicy.SKIP, True)).run()
    assert src.exists() and (src / "a.txt").read_text() == "NOVO" and not res.source_removed


# ---------- cancelamento -------------------------------------------------- #
@pytest.mark.parametrize("mode,vol", [(Mode.COPY, True), (Mode.MOVE, False)])
def test_cancel_midway_leaves_no_partial_files_and_loses_nothing(tmp_path, monkeypatch, mode, vol):
    src, dst = tmp_path / "s", tmp_path / "d"
    src.mkdir(), dst.mkdir()
    for i in range(6):
        (src / f"f{i}.bin").write_bytes(os.urandom(9_000_000))
    if not vol:
        monkeypatch.setattr(engine, "same_volume", lambda a, b: False)
    before = snapshot(src)
    cancel = threading.Event()
    counter = {"n": 0}

    def on_progress(p):
        counter["n"] += 1
        if p.bytes_done > 20_000_000:
            cancel.set()

    res = TransferEngine(mode, str(src), str(dst), on_progress=on_progress, cancel_event=cancel).run()
    assert res.cancelled
    assert not list(dst.rglob("*" + engine.TEMP_SUFFIX))
    moved = snapshot(dst / "s")
    for name, data in moved.items():                       # o que chegou ao destino está íntegro
        assert before[name] == data
    remaining = snapshot(src) if src.exists() else {}
    for name, data in before.items():                      # nada se perdeu: ou está no destino, ou na origem
        assert name in moved or name in remaining


# ---------- erros ---------------------------------------------------------- #
def test_permission_denied_on_one_file_does_not_stop_the_rest(dirs, monkeypatch):
    src, dst = dirs
    original = TransferEngine._open_source

    def fake(self, path):
        if path.endswith("b.txt"):
            raise PermissionError(errno.EACCES, "negado")
        return original(self, path)

    monkeypatch.setattr(TransferEngine, "_open_source", fake)
    monkeypatch.setattr(engine, "same_volume", lambda a, b: False)
    _, res, _ = run(Mode.MOVE, src, dst)
    assert res.files_failed == 1 and res.files_done == 3
    assert "Acesso negado" in res.errors[0].message and res.errors[0].path.endswith("b.txt")
    assert (src / "docs" / "b.txt").exists() and not (dst / "origem" / "docs" / "b.txt").exists()
    assert not (src / "a.txt").exists()                      # os demais foram movidos


def test_file_in_use_message(dirs, monkeypatch):
    err = PermissionError(13, "em uso")
    err.winerror = 32
    assert "em uso" in engine.describe_error(err)


def test_disk_full_aborts_and_preserves_source(dirs, monkeypatch):
    src, dst = dirs
    monkeypatch.setattr(engine, "same_volume", lambda a, b: False)

    def boom(self, path):
        raise OSError(errno.ENOSPC, "sem espaço")

    monkeypatch.setattr(TransferEngine, "_open_source", boom)
    before = snapshot(src)
    _, res, _ = run(Mode.MOVE, src, dst)
    assert res.fatal and "sem espaço" in res.fatal.lower()
    assert snapshot(src) == before


def test_insufficient_space_is_checked_up_front(dirs, monkeypatch):
    src, dst = dirs
    monkeypatch.setattr(engine.shutil, "disk_usage", lambda p: type("U", (), {"free": 10})())
    _, res, _ = run(Mode.COPY, src, dst)
    assert res.fatal and "Espaço insuficiente" in res.fatal
    assert not (dst / "origem").exists()


def test_file_where_directory_is_expected(dirs):
    src, dst = dirs
    (dst / "origem").mkdir()
    (dst / "origem" / "docs").write_text("sou um arquivo")      # conflita com a pasta docs/
    _, res, _ = run(Mode.COPY, src, dst)
    assert res.files_failed == 2 and res.files_done == 2
    assert (dst / "origem" / "docs").read_text() == "sou um arquivo"


def test_directory_where_file_is_expected(dirs):
    src, dst = dirs
    (dst / "origem" / "a.txt").mkdir(parents=True)
    _, res, _ = run(Mode.COPY, src, dst)
    assert res.files_failed == 1 and "pasta" in res.errors[0].message


def test_unreadable_subfolder_becomes_warning(dirs, monkeypatch):
    src, dst = dirs
    real = os.scandir

    def fake(path):
        if path.endswith("sub"):
            raise PermissionError(errno.EACCES, "negado")
        return real(path)

    monkeypatch.setattr(engine.os, "scandir", fake)
    _, res, _ = run(Mode.COPY, src, dst)
    assert res.warnings and "sub" in res.warnings[0] and res.files_done == 3


# ---------- validação ------------------------------------------------------ #
def test_validation_rules(tmp_path):
    src = tmp_path / "s"
    (src / "inner").mkdir(parents=True)
    other = tmp_path / "o"
    other.mkdir()
    with pytest.raises(TransferError):
        resolve_target("", str(other))
    with pytest.raises(TransferError):
        resolve_target(str(tmp_path / "nao_existe"), str(other))
    with pytest.raises(TransferError):
        resolve_target(str(src), str(src))                      # destino == origem
    with pytest.raises(TransferError):
        resolve_target(str(src), str(src / "inner"))            # destino dentro da origem
    with pytest.raises(TransferError):
        resolve_target(str(src), str(tmp_path))                 # origem já está lá
    (other / "s").write_text("arquivo")
    with pytest.raises(TransferError):
        resolve_target(str(src), str(other))                    # arquivo com o nome da pasta
    res = TransferEngine(Mode.COPY, str(src), str(src / "inner")).run()
    assert res.fatal and not res.cancelled


def test_empty_source_creates_target(tmp_path):
    (tmp_path / "vazio").mkdir()
    (tmp_path / "d").mkdir()
    _, res, _ = run(Mode.COPY, tmp_path / "vazio", tmp_path / "d")
    assert not res.fatal and (tmp_path / "d" / "vazio").is_dir() and res.files_total == 0


def test_symlinked_dir_is_skipped_with_warning(dirs):
    src, dst = dirs
    try:
        os.symlink(src / "docs", src / "atalho", target_is_directory=True)
    except (OSError, NotImplementedError):
        pytest.skip("symlinks indisponíveis")
    plan = build_plan(str(src), str(dst))
    assert any("atalho" in w for w in plan.warnings)
    assert not any("atalho" in f.rel for f in plan.files)


# ---------- formatação ------------------------------------------------------ #
def test_formatters():
    assert format_size(0) == "0 B" and format_size(1536) == "1,5 KB"
    assert format_size(5 * 1024**3) == "5,0 GB" and format_size(250 * 1024**2) == "250 MB"
    assert format_duration(None) == "—" and format_duration(65) == "01:05"
    assert format_duration(3725) == "1:02:05"


# ---------- limpeza da origem após mover (bug: sobrava a pasta vazia) -------- #
def flaky_rmdir(monkeypatch, fail_times, only=None):
    """Faz os primeiros ``fail_times`` rmdir de cada pasta falharem (Windows segurando a pasta)."""
    real = os.rmdir
    calls = {}

    def fake(path, *a, **k):
        if only is None or os.path.basename(str(path)) in only:
            calls[path] = calls.get(path, 0) + 1
            if fail_times is None or calls[path] <= fail_times:
                raise PermissionError(errno.EACCES, "pasta em uso")
        return real(path, *a, **k)

    monkeypatch.setattr(engine.os, "rmdir", fake)
    monkeypatch.setattr(engine.time, "sleep", lambda s: None)


@pytest.mark.parametrize("cross", [False, True])
def test_move_retries_until_source_folders_are_removed(dirs, monkeypatch, cross):
    src, dst = dirs
    if cross:
        monkeypatch.setattr(engine, "same_volume", lambda a, b: False)
    flaky_rmdir(monkeypatch, fail_times=3)                   # falha 3x por pasta, depois libera
    _, res, _ = run(Mode.MOVE, src, dst)
    assert not src.exists() and res.source_removed
    assert not res.warnings and not res.errors


def test_move_warns_when_source_folder_cannot_be_removed(dirs, monkeypatch):
    src, dst = dirs
    flaky_rmdir(monkeypatch, fail_times=None)                # nunca libera
    _, res, _ = run(Mode.MOVE, src, dst)
    assert src.exists() and not res.source_removed
    assert any("pasta de origem" in w and "manualmente" in w for w in res.warnings)
    assert (dst / "origem" / "docs" / "b.txt").exists()     # os arquivos foram movidos mesmo assim
    assert not any(p.is_file() for p in src.rglob("*"))     # sobrou só estrutura vazia


def test_move_with_skipped_files_does_not_nag_about_folders(dirs):
    src, dst = prepare_conflict(dirs)
    res = TransferEngine(Mode.MOVE, str(src), str(dst), on_conflict=lambda i: ConflictAnswer(ConflictPolicy.SKIP, True)).run()
    assert src.exists() and not res.warnings and not res.source_removed


def test_move_leaves_nothing_behind_in_normal_case(tmp_path):
    src, dst = tmp_path / "grande", tmp_path / "d"
    for i in range(5):
        (src / f"a{i}" / "b" / "c").mkdir(parents=True)
        (src / f"a{i}" / "b" / "c" / "f.txt").write_text("x")
        (src / f"a{i}" / "vazia").mkdir()
    dst.mkdir()
    _, res, _ = run(Mode.MOVE, src, dst)
    assert not src.exists() and res.source_removed and not res.warnings
    assert (dst / "grande" / "a3" / "vazia").is_dir()


# ======================================================================= #
# Novo: conflito por arquivo (modal "substituir?")
# ======================================================================= #
def test_conflict_is_asked_per_file_with_details_and_each_answer_is_honored(dirs):
    src, dst = prepare_conflict(dirs)
    (src / "zero.dat").write_bytes(b"novo")
    answers = {"a.txt": ConflictPolicy.OVERWRITE, "zero.dat": ConflictPolicy.KEEP_BOTH}
    asked = []

    def on_conflict(info):
        asked.append(info)
        return ConflictAnswer(answers.get(os.path.basename(info.rel), ConflictPolicy.SKIP))      # os demais: pular

    res = TransferEngine(Mode.COPY, str(src), str(dst), on_conflict=on_conflict).run()
    assert len(asked) == 4
    a = next(i for i in asked if os.path.basename(i.rel) == "a.txt")
    assert a.src_size == 4 and a.dst_size == 5 and a.src_mtime > 0 and a.dst_mtime > 0
    assert (dst / "origem" / "a.txt").read_text() == "NOVO"                    # substituído
    assert (dst / "origem" / "zero.dat").read_bytes() == b""                   # original do destino mantido
    assert (dst / "origem" / "zero (2).dat").read_bytes() == b"novo"           # manteve ambos
    assert res.files_done == 2 and res.files_skipped == 2


def test_apply_to_all_asks_only_once(dirs):
    src, dst = prepare_conflict(dirs)
    calls = []
    res = TransferEngine(Mode.COPY, str(src), str(dst),
                         on_conflict=lambda i: calls.append(i) or ConflictAnswer(ConflictPolicy.OVERWRITE, True)).run()
    assert len(calls) == 1 and res.files_done == 4


def test_cancel_in_conflict_prompt_changes_nothing(dirs):
    src, dst = prepare_conflict(dirs)
    res = TransferEngine(Mode.MOVE, str(src), str(dst), on_conflict=lambda i: None).run()
    assert res.cancelled and (dst / "origem" / "a.txt").read_text() == "alpha" and (src / "a.txt").exists()


def test_progress_reaches_100_even_with_skipped_files(dirs):
    src, dst = prepare_conflict(dirs)
    _, res, events = run(Mode.COPY, src, dst, on_conflict=lambda i: ConflictAnswer(ConflictPolicy.SKIP, True))
    assert res.files_skipped == 4 and events[-1].fraction == pytest.approx(1.0)


# ======================================================================= #
# Novo: "Tentar novamente / Pular / Cancelar" em copiar e mover
# ======================================================================= #
def failing_open(monkeypatch, name, times):
    state = {"n": 0}
    original = TransferEngine._open_source

    def fake(self, path):
        if path.endswith(name) and (times is None or state["n"] < times):
            state["n"] += 1
            raise PermissionError(errno.EACCES, "negado")
        return original(self, path)

    monkeypatch.setattr(TransferEngine, "_open_source", fake)
    return state


@pytest.mark.parametrize("mode", [Mode.COPY, Mode.MOVE])
def test_error_retry_then_success(dirs, monkeypatch, mode):
    src, dst = dirs
    monkeypatch.setattr(engine, "same_volume", lambda a, b: False)
    state = failing_open(monkeypatch, "b.txt", times=2)
    prompts = []

    def on_error(info):
        prompts.append(info)
        return ErrorAnswer(ErrorChoice.RETRY)

    _, res, events = run(mode, src, dst, on_error=on_error)
    assert len(prompts) == 2 and state["n"] == 2
    assert prompts[0].rel.endswith("b.txt") and "Acesso negado" in prompts[0].message and prompts[0].allow_skip
    assert prompts[0].mode is mode
    assert not res.errors and not res.fatal and res.files_done == 4 and res.files_failed == 0
    assert (dst / "origem" / "docs" / "b.txt").read_text() == "beta" * 100
    assert events[-1].fraction == pytest.approx(1.0)


@pytest.mark.parametrize("mode", [Mode.COPY, Mode.MOVE])
def test_error_skip_keeps_original_and_continues(dirs, monkeypatch, mode):
    src, dst = dirs
    monkeypatch.setattr(engine, "same_volume", lambda a, b: False)
    failing_open(monkeypatch, "b.txt", times=None)
    _, res, events = run(mode, src, dst, on_error=lambda info: ErrorAnswer(ErrorChoice.SKIP))
    assert res.files_failed == 1 and res.files_done == 3 and res.errors[0].path.endswith("b.txt")
    assert (src / "docs" / "b.txt").exists() and not (dst / "origem" / "docs" / "b.txt").exists()
    assert events[-1].fraction == pytest.approx(1.0)
    if mode is Mode.MOVE:
        assert not (src / "a.txt").exists() and src.exists()       # o resto saiu; sobrou só o pulado


def test_skip_all_errors_asks_only_once(dirs, monkeypatch):
    src, dst = dirs
    original = TransferEngine._open_source

    def fake(self, path):
        if path.endswith((".txt")):
            raise PermissionError(errno.EACCES, "negado")
        return original(self, path)

    monkeypatch.setattr(TransferEngine, "_open_source", fake)
    calls = []
    _, res, _ = run(Mode.COPY, src, dst,
                    on_error=lambda info: calls.append(info) or ErrorAnswer(ErrorChoice.SKIP, apply_all=True))
    assert len(calls) == 1 and res.files_failed == 2 and len(res.errors) == 2


def test_error_cancel_stops_operation(dirs, monkeypatch):
    src, dst = dirs
    monkeypatch.setattr(engine, "same_volume", lambda a, b: False)
    failing_open(monkeypatch, "b.txt", times=None)
    _, res, _ = run(Mode.MOVE, src, dst, on_error=lambda info: ErrorAnswer(ErrorChoice.CANCEL))
    assert res.cancelled and (src / "docs" / "b.txt").exists()
    assert not list(dst.rglob("*" + engine.TEMP_SUFFIX))


def test_error_when_removing_original_can_be_retried(dirs, monkeypatch):
    src, dst = dirs
    monkeypatch.setattr(engine, "same_volume", lambda a, b: False)
    real = engine._remove_file
    state = {"n": 0}

    def flaky(path):
        if path.endswith("a.txt") and state["n"] < 1:
            state["n"] += 1
            raise PermissionError(errno.EACCES, "em uso")
        return real(path)

    monkeypatch.setattr(engine, "_remove_file", flaky)
    prompts = []
    _, res, _ = run(Mode.MOVE, src, dst, on_error=lambda i: prompts.append(i) or ErrorAnswer(ErrorChoice.RETRY))
    assert len(prompts) == 1 and not res.errors and not src.exists()
    assert (dst / "origem" / "a.txt").read_text() == "alpha"           # não duplicou nem recopiou


def test_disk_full_prompt_has_no_skip_and_cancel_is_fatal(dirs, monkeypatch):
    src, dst = dirs
    monkeypatch.setattr(engine, "same_volume", lambda a, b: False)

    def boom(self, path):
        raise OSError(errno.ENOSPC, "sem espaço")

    monkeypatch.setattr(TransferEngine, "_open_source", boom)
    prompts = []
    _, res, _ = run(Mode.MOVE, src, dst, on_error=lambda i: prompts.append(i) or ErrorAnswer(ErrorChoice.CANCEL))
    assert prompts and not prompts[0].allow_skip
    assert res.fatal and "sem espaço" in res.fatal.lower() and (src / "a.txt").exists()


# ======================================================================= #
# Novo: excluir
# ======================================================================= #
def make_big(root, n=1500):
    for i in range(n):
        d = root / f"p{i % 30}" / "x"
        d.mkdir(parents=True, exist_ok=True)
        (d / f"f{i}.dat").write_bytes(b"z" * 100)


def test_delete_removes_everything_in_parallel_and_reports_counts(tmp_path):
    tgt = tmp_path / "lixo"
    make_big(tgt)
    (tgt / "vazia" / "mais").mkdir(parents=True)
    summaries, events = [], []
    eng = DeleteEngine(str(tgt), on_progress=events.append, confirm=lambda s: summaries.append(s) or True)
    res = eng.run()
    assert not tgt.exists() and res.source_removed and not res.errors and not res.fatal
    assert res.files_done == 1500 and res.bytes_done == 150_000 and res.mode is Mode.DELETE
    s = summaries[0]
    assert s.files == 1500 and s.total_bytes == 150_000 and s.name == "lixo" and s.folders == 30 * 2 + 2 + 1
    assert events[-1].fraction == pytest.approx(1.0)


def test_delete_declined_confirmation_deletes_nothing(tmp_path):
    tgt = tmp_path / "x"
    make_big(tgt, 50)
    res = DeleteEngine(str(tgt), confirm=lambda s: False).run()
    assert res.cancelled and sum(1 for _ in tgt.rglob("*.dat")) == 50


def test_delete_error_retry_then_success(tmp_path, monkeypatch):
    tgt = tmp_path / "x"
    make_big(tgt, 40)
    real = engine._remove_file
    state = {"n": 0}

    def flaky(path):
        if path.endswith("f7.dat") and state["n"] < 2:
            state["n"] += 1
            raise PermissionError(errno.EACCES, "em uso")
        return real(path)

    monkeypatch.setattr(engine, "_remove_file", flaky)
    prompts = []
    res = DeleteEngine(str(tgt), on_error=lambda i: prompts.append(i) or ErrorAnswer(ErrorChoice.RETRY)).run()
    assert len(prompts) == 2 and prompts[0].mode is Mode.DELETE and prompts[0].rel.endswith("f7.dat")
    assert not tgt.exists() and res.files_done == 40 and not res.errors


def test_delete_skip_keeps_file_and_its_folders(tmp_path, monkeypatch):
    tgt = tmp_path / "x"
    make_big(tgt, 40)
    real = engine._remove_file

    def flaky(path):
        if path.endswith("f7.dat"):
            raise PermissionError(errno.EACCES, "em uso")
        return real(path)

    monkeypatch.setattr(engine, "_remove_file", flaky)
    monkeypatch.setattr(engine.time, "sleep", lambda s: None)
    prompts = []
    res = DeleteEngine(str(tgt), on_error=lambda i: prompts.append(i) or ErrorAnswer(ErrorChoice.SKIP)).run()
    assert len(prompts) == 1                                   # nenhuma pergunta extra por causa das pastas
    assert res.files_failed == 1 and res.files_done == 39 and not res.source_removed
    left = [p for p in tgt.rglob("*") if p.is_file()]
    assert [p.name for p in left] == ["f7.dat"]


def test_delete_cancel_in_error_prompt(tmp_path, monkeypatch):
    tgt = tmp_path / "x"
    make_big(tgt, 10)
    monkeypatch.setattr(engine, "_remove_file", lambda p: (_ for _ in ()).throw(PermissionError(errno.EACCES, "x")))
    res = DeleteEngine(str(tgt), on_error=lambda i: ErrorAnswer(ErrorChoice.CANCEL)).run()
    assert res.cancelled and tgt.exists()


def test_delete_never_follows_symlinked_folders(tmp_path):
    outside = tmp_path / "fora"
    outside.mkdir()
    (outside / "importante.txt").write_text("não apague")
    tgt = tmp_path / "x"
    (tgt / "sub").mkdir(parents=True)
    (tgt / "sub" / "a.txt").write_text("a")
    try:
        os.symlink(outside, tgt / "sub" / "atalho", target_is_directory=True)
    except (OSError, NotImplementedError):
        pytest.skip("symlinks indisponíveis")
    res = DeleteEngine(str(tgt)).run()
    assert not tgt.exists() and res.source_removed
    assert (outside / "importante.txt").read_text() == "não apague"


def test_delete_cancel_midway(tmp_path, monkeypatch):
    tgt = tmp_path / "x"
    make_big(tgt, 3000)
    cancel = threading.Event()
    real = engine._remove_file
    monkeypatch.setattr(engine, "EMIT_INTERVAL", 0)
    monkeypatch.setattr(engine, "_remove_file", lambda p: (time.sleep(0.002), real(p))[1])   # disco "lento"

    def on_progress(p):
        if p.phase == "deleting" and p.files_done > 300:
            cancel.set()

    res = DeleteEngine(str(tgt), on_progress=on_progress, cancel_event=cancel).run()
    assert res.cancelled and tgt.exists()
    assert res.files_done < 3000 and sum(1 for _ in tgt.rglob("*.dat")) + res.files_done >= 3000 - 8 * 256


def test_delete_refuses_protected_folders(tmp_path, monkeypatch):
    home = tmp_path / "Users" / "eu"
    (home / "Downloads" / "meu_projeto").mkdir(parents=True)
    (home / "Documents").mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))
    monkeypatch.setattr(os.path, "expanduser", lambda p: str(home) if p == "~" else p)
    assert protected_reason(os.path.abspath(os.sep))                                  # raiz do disco
    assert "usuário" in protected_reason(str(home))
    assert protected_reason(str(home.parent))                                         # pasta "Users"
    assert protected_reason(str(home / "Downloads")) and protected_reason(str(home / "Documents"))
    assert protected_reason(str(tmp_path))                                            # contém a pasta do usuário
    assert protected_reason(str(home / "Downloads" / "meu_projeto")) is None          # subpasta comum pode
    res = DeleteEngine(str(home / "Documents")).run()
    assert res.fatal and (home / "Documents").exists()
    assert DeleteEngine("").run().fatal


def test_analyze_folder_is_read_only_and_refuses_protected(tmp_path):
    from engine import analyze_folder
    tgt = tmp_path / "x"
    make_big(tgt, 120)
    before = sorted(str(p) for p in tgt.rglob("*"))
    s = analyze_folder(str(tgt))
    assert s.files == 120 and s.total_bytes == 12_000 and s.name == "x" and s.folders == 30 * 2 + 1
    assert sorted(str(p) for p in tgt.rglob("*")) == before                  # só leu, nada mudou
    with pytest.raises(TransferError):
        analyze_folder(os.path.abspath(os.sep))
    with pytest.raises(TransferError):
        analyze_folder(str(tmp_path / "nao_existe"))



# ======================================================================= #
# Novo: arquivos avulsos (e vários itens) em copiar, mover e excluir
# ======================================================================= #
@pytest.fixture
def pasta(tmp_path):
    """Uma pasta com vários arquivos, para escolher só UM deles."""
    p = tmp_path / "docs"
    (p / "sub").mkdir(parents=True)
    (p / "teste.txt").write_text("alvo")
    (p / "outro.txt").write_text("fica")
    (p / "sub" / "x.bin").write_bytes(b"xx")
    dst = tmp_path / "destino"
    dst.mkdir()
    return p, dst


def test_copy_single_file_copies_only_that_file(pasta):
    p, dst = pasta
    res = TransferEngine(Mode.COPY, str(p / "teste.txt"), str(dst)).run()
    assert not res.fatal and res.files_done == 1
    assert sorted(x.name for x in dst.iterdir()) == ["teste.txt"]          # nem a pasta nem os irmãos
    assert (dst / "teste.txt").read_text() == "alvo" and (p / "teste.txt").exists()
    assert res.target_root == str(dst)


def test_move_single_file_leaves_folder_and_siblings_untouched(pasta, monkeypatch):
    p, dst = pasta
    for cross in (False, True):
        if cross:
            monkeypatch.setattr(engine, "same_volume", lambda a, b: False)
            (p / "teste.txt").write_text("alvo")
            for f in dst.iterdir():
                f.unlink()
        res = TransferEngine(Mode.MOVE, str(p / "teste.txt"), str(dst)).run()
        assert not res.fatal and not res.errors and res.files_done == 1
        assert not (p / "teste.txt").exists() and (dst / "teste.txt").read_text() == "alvo"
        assert (p / "outro.txt").read_text() == "fica" and (p / "sub" / "x.bin").exists()   # a pasta continua
        assert p.is_dir()


def test_move_single_file_conflict_asks_with_plain_name(pasta):
    p, dst = pasta
    (dst / "teste.txt").write_text("antigo")
    asked = []
    res = TransferEngine(Mode.MOVE, str(p / "teste.txt"), str(dst),
                         on_conflict=lambda i: asked.append(i) or ConflictAnswer(ConflictPolicy.OVERWRITE)).run()
    assert [i.rel for i in asked] == ["teste.txt"] and asked[0].dst_size == 6
    assert (dst / "teste.txt").read_text() == "alvo" and not (p / "teste.txt").exists()
    assert res.files_done == 1 and p.is_dir()


def test_mixed_selection_file_and_folder_with_progress(pasta, tmp_path):
    p, dst = pasta
    extra = tmp_path / "solto.txt"
    extra.write_text("solto")
    events = []
    eng = TransferEngine(Mode.COPY, [str(p / "sub"), str(extra)], str(dst), on_progress=events.append)
    res = eng.run()
    assert res.files_done == 2 and not res.errors
    assert (dst / "sub" / "x.bin").read_bytes() == b"xx" and (dst / "solto.txt").read_text() == "solto"
    assert not (dst / "teste.txt").exists()
    assert events[-1].fraction == pytest.approx(1.0) and res.target_root == str(dst)


def test_move_several_items_removes_only_chosen_ones(pasta, tmp_path, monkeypatch):
    p, dst = pasta
    monkeypatch.setattr(engine, "same_volume", lambda a, b: False)
    res = TransferEngine(Mode.MOVE, [str(p / "sub"), str(p / "teste.txt")], str(dst)).run()
    assert res.files_done == 2 and res.source_removed is True                  # tudo o que foi escolhido saiu
    assert p.is_dir()                                                         # mas a pasta "docs" não foi escolhida
    assert not (p / "sub").exists() and not (p / "teste.txt").exists()
    assert (p / "outro.txt").exists()


def test_selection_validation(pasta, tmp_path):
    p, dst = pasta
    other = tmp_path / "o"
    (other / "sub").mkdir(parents=True)
    (other / "sub" / "z.txt").write_text("z")
    with pytest.raises(TransferError, match="mesmo nome"):
        resolve_targets_ = engine.resolve_targets([str(p / "sub"), str(other / "sub")], str(dst))
    with pytest.raises(TransferError, match="dentro"):
        engine.resolve_targets([str(p), str(p / "teste.txt")], str(dst))
    with pytest.raises(TransferError, match="já está"):
        engine.resolve_targets([str(p / "teste.txt")], str(p))                 # arquivo para a própria pasta
    with pytest.raises(TransferError, match="não existe"):
        engine.resolve_targets([str(p / "fantasma.txt")], str(dst))
    (dst / "teste.txt").mkdir()
    with pytest.raises(TransferError, match="pasta no destino"):
        engine.resolve_targets([str(p / "teste.txt")], str(dst))
    with pytest.raises(TransferError):
        engine.resolve_targets([], str(dst))


def test_delete_single_file_never_touches_its_folder(pasta):
    p, _ = pasta
    summaries = []
    res = DeleteEngine(str(p / "teste.txt"), confirm=lambda s: summaries.append(s) or True).run()
    assert not res.fatal and res.files_done == 1 and res.source_removed
    assert not (p / "teste.txt").exists()
    assert (p / "outro.txt").read_text() == "fica" and (p / "sub" / "x.bin").exists() and p.is_dir()
    s = summaries[0]
    assert (s.files, s.folders, s.items, s.name, s.total_bytes) == (1, 0, 1, "teste.txt", 4)


def test_delete_several_files_and_a_folder(pasta):
    p, _ = pasta
    summaries = []
    res = DeleteEngine([str(p / "teste.txt"), str(p / "sub")], confirm=lambda s: summaries.append(s) or True).run()
    assert res.files_done == 2 and res.source_removed
    assert not (p / "teste.txt").exists() and not (p / "sub").exists() and (p / "outro.txt").exists()
    s = summaries[0]
    assert (s.files, s.folders, s.items, s.name) == (2, 1, 2, "2 itens")


def test_delete_single_file_error_flow_and_skip_keeps_file(pasta, monkeypatch):
    p, _ = pasta
    real = engine._remove_file
    monkeypatch.setattr(engine, "_remove_file",
                        lambda path: (_ for _ in ()).throw(PermissionError(errno.EACCES, "x")) if path.endswith("teste.txt") else real(path))
    prompts = []
    res = DeleteEngine(str(p / "teste.txt"),
                       on_error=lambda i: prompts.append(i) or ErrorAnswer(ErrorChoice.SKIP)).run()
    assert len(prompts) == 1 and prompts[0].rel == "teste.txt"
    assert res.files_failed == 1 and (p / "teste.txt").exists() and p.is_dir()


def test_delete_declined_and_missing_file(pasta):
    p, _ = pasta
    assert DeleteEngine(str(p / "teste.txt"), confirm=lambda s: False).run().cancelled
    assert (p / "teste.txt").exists()
    assert "não existe" in DeleteEngine(str(p / "fantasma.txt")).run().fatal


def test_delete_refuses_files_inside_system_folders(tmp_path, monkeypatch):
    win = tmp_path / "Windows" / "System32"
    win.mkdir(parents=True)
    f = win / "driver.sys"
    f.write_text("x")
    monkeypatch.setenv("SystemRoot", str(tmp_path / "Windows"))
    assert "sistema" in protected_reason(str(f))
    res = DeleteEngine(str(f)).run()
    assert res.fatal and f.exists()
    assert protected_reason(str(tmp_path / "outra" / "coisa.txt")) is None


def test_analyze_single_file_is_read_only(pasta):
    p, _ = pasta
    s = engine.analyze_targets([str(p / "teste.txt")])
    assert (s.files, s.folders, s.total_bytes, s.items, s.paths) == (1, 0, 4, 1, [str(p / "teste.txt")])
    assert (p / "teste.txt").exists()
    s2 = engine.analyze_targets([str(p / "teste.txt"), str(p / "sub"), str(p / "outro.txt")])
    assert s2.files == 3 and s2.folders == 1 and s2.items == 3
