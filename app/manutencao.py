"""Manutenção do Windows: programas de inicialização, apps desatualizados (winget), relatório de saúde, teste de memória e reparo do
Windows Update. Sem Qt. Tudo que mexe no sistema só roda no Windows (no resto: ValueError "Só funciona no Windows.").
Quem pede administrador: ver ACOES_ADMIN. app/admin.py cuida de pedir a permissão só nessas ações."""
import codecs
import ctypes
import json
import os
import platform
import queue
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time

from .duplicadas import Cancelado

WIN = sys.platform == "win32"
_ENABLED = bytes([2]) + bytes(11)
RUN = r"Software\Microsoft\Windows\CurrentVersion\Run"
APROVADO = r"Software\Microsoft\Windows\CurrentVersion\Explorer\StartupApproved"


def so_windows():
    if not WIN:
        raise ValueError("Só funciona no Windows.")


def _sys32(*partes):
    return os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "System32", *partes)


def _oem():
    try:
        return f"cp{ctypes.windll.kernel32.GetOEMCP()}"                    # a tela preta do Windows usa a página de códigos OEM, não UTF-8
    except Exception:                                                      # noqa: BLE001
        return "cp850"


def _matar(p):
    """Mata o processo E os filhos (o winget, o sfc e o dism abrem outros processos; só p.kill() deixaria eles rodando)."""
    if WIN:
        subprocess.run([_sys32("taskkill.exe"), "/PID", str(p.pid), "/T", "/F"], capture_output=True, creationflags=subprocess.CREATE_NO_WINDOW)
    p.kill()


def _pct(linha):
    m = re.search(r"(\d{1,3}(?:[.,]\d)?)\s*%", linha)
    return min(1.0, float(m.group(1).replace(",", ".")) / 100) if m else None


def comando(args, tempo=600, cancelado=None, linha=None, enc=None):
    """Roda um programa sem janela e devolve (código, texto). Confere `cancelado()` a cada 0,2 s: se for True, mata o programa e
    toda a árvore dele e levanta Cancelado. `linha(texto)` recebe cada linha de saída (mesmo as que se reescrevem com \\r, como 45%)."""
    so_windows()
    try:
        p = subprocess.Popen(args, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, creationflags=subprocess.CREATE_NO_WINDOW)
    except FileNotFoundError:
        raise ValueError(f"Programa não encontrado: {os.path.basename(args[0])}")
    fila = queue.Queue()

    def ler():
        while b := p.stdout.read1(4096):
            fila.put(b)
        fila.put(None)
    threading.Thread(target=ler, daemon=True).start()
    dec, saida, resto, fim = None, [], "", time.time() + tempo
    while True:
        if cancelado and cancelado():
            _matar(p)
            raise Cancelado()
        if time.time() > fim:
            _matar(p)
            raise ValueError(f"{os.path.basename(args[0])} demorou mais de {tempo}s e foi interrompido.")
        try:
            b = fila.get(timeout=0.2)
        except queue.Empty:
            continue
        if b is None:
            break
        if dec is None:                                                    # sfc escreve em UTF-16 quando a saída não é a tela
            e = enc or ("utf-16-le" if b[1:40:2].count(0) > 5 else _oem())
            dec = codecs.getincrementaldecoder(e)(errors="replace")
        txt = dec.decode(b)
        saida.append(txt)
        *linhas, resto = re.split(r"[\r\n]+", resto + txt)
        for l in linhas:
            if l.strip() and linha:
                linha(l.strip())
    if resto.strip() and linha:
        linha(resto.strip())
    p.wait()
    return p.returncode, "".join(saida).replace("\x00", "").strip()


def powershell(script, tempo=120, cancelado=None, linha=None):
    return comando([_sys32("WindowsPowerShell", "v1.0", "powershell.exe"), "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
                    "-Command", "[Console]::OutputEncoding=[Text.Encoding]::UTF8;" + script], tempo, cancelado, linha, enc="utf-8")


def _eco(texto):
    """Texto seguro para `echo` num .bat: % dobrado e & | < > ^ ( ) escapados quando fora de aspas."""
    fora, saida = True, []
    for ch in texto:
        if ch == '"':
            fora = not fora
        saida.append("^" + ch if fora and ch in "&|<>^()" else "%%" if ch == "%" else ch)
    return "".join(saida)


def _escrever_bat(d, comandos, titulo):
    """Cria o .bat que roda os comandos em sequência numa janela de console e anota o código de saída de cada um em rc.txt.
    (`>>arquivo echo` e não `echo >>arquivo`: o número antes de `>>` seria lido como canal.) Devolve (bat, rc)."""
    rc, bat = os.path.join(d, "rc.txt"), os.path.join(d, "rodar.bat")
    esc = lambda t: t.replace("%", "%%")                                       # noqa: E731 — % é especial em .bat
    linhas = ["@echo off", f"title {esc(titulo)}", f"echo {esc(titulo)}", "echo."]
    for a in comandos:
        linha = subprocess.list2cmdline(a)
        linhas += [f"echo Comando: {_eco(linha)}", "echo.", esc(linha), f'>>"{rc}" echo %errorlevel%', "echo."]
    linhas += ["echo ==== Terminou. Esta janela fecha em 10 segundos. ====", "timeout /t 10 >nul"]
    with open(bat, "w", encoding=_oem(), errors="replace", newline="\r\n") as f:
        f.write("\n".join(linhas) + "\n")                                   # newline="\r\n" converte cada \n em CRLF
    return bat, rc


def comando_visivel(comandos, titulo, cancelado=None, tempo=7200):
    """Roda os comandos (lista de listas) numa janela de console REAL, mostrando a saída e o progresso do próprio programa
    (sfc, dism, winget…). Devolve a lista de códigos de saída. O app não lê o texto da janela: só os códigos.
    Cancelar mata a janela e os filhos dela; fechar a janela à mão também cancela."""
    so_windows()
    d = tempfile.mkdtemp(prefix="ferramentas_cmd_")
    bat, rc = _escrever_bat(d, comandos, titulo)
    p = subprocess.Popen([_sys32("cmd.exe"), "/c", bat], creationflags=getattr(subprocess, "CREATE_NEW_CONSOLE", 0))
    threading.Thread(target=lambda: (p.wait(), shutil.rmtree(d, ignore_errors=True)), daemon=True).start()
    fim = time.time() + tempo
    while True:
        try:
            cods = [int(x) for x in open(rc, encoding="ascii", errors="ignore").read().split()]
        except (OSError, ValueError):
            cods = []
        if len(cods) >= len(comandos):
            return cods
        if p.poll() is not None:
            raise Cancelado()                                                   # a janela foi fechada antes de terminar
        if cancelado and cancelado():
            _matar(p)
            raise Cancelado()
        if time.time() > fim:
            _matar(p)
            raise ValueError(f"{titulo} demorou mais de {tempo}s e foi interrompido.")
        time.sleep(0.2)


# ───────────── 1. Programas de inicialização ─────────────
class Registro:
    """Acesso ao registro do Windows (winreg). Nos testes entra um falso com os mesmos dois métodos."""
    def _raiz(self, r):
        import winreg
        return winreg, (winreg.HKEY_CURRENT_USER if r == "HKCU" else winreg.HKEY_LOCAL_MACHINE)

    def valores(self, raiz, chave):
        w, r = self._raiz(raiz)
        try:
            with w.OpenKey(r, chave) as k:
                return {w.EnumValue(k, i)[0]: w.EnumValue(k, i)[1] for i in range(w.QueryInfoKey(k)[1])}
        except FileNotFoundError:
            return {}

    def gravar_bin(self, raiz, chave, nome, dados):
        w, r = self._raiz(raiz)
        with w.CreateKeyEx(r, chave, 0, w.KEY_SET_VALUE) as k:
            w.SetValueEx(k, nome, 0, w.REG_BINARY, dados)


def _pastas_inicio():
    return {"Usuário": os.path.join(os.environ.get("APPDATA", ""), r"Microsoft\Windows\Start Menu\Programs\Startup"),
            "Todos": os.path.join(os.environ.get("ProgramData", ""), r"Microsoft\Windows\Start Menu\Programs\StartUp")}


def listar_inicio(reg=None, pastas=None):
    """-> [{nome, comando, quem, ativo, admin, raiz, onde, aprovado}]. `admin`: mudar este item exige administrador (os de 'Todos')."""
    reg, pastas = reg or Registro(), pastas or _pastas_inicio()
    itens = []
    for raiz, quem, run, aprov in (("HKCU", "Usuário", RUN, "Run"), ("HKLM", "Todos", RUN, "Run"),
                                   ("HKLM", "Todos", r"Software\WOW6432Node\Microsoft\Windows\CurrentVersion\Run", "Run32")):
        ap = reg.valores(raiz, APROVADO + "\\" + aprov)
        for nome, cmd in reg.valores(raiz, run).items():
            itens.append(dict(nome=nome, comando=str(cmd), quem=quem, raiz=raiz, onde=aprov, aprovado=nome, admin=raiz == "HKLM", ativo=_ativo(ap.get(nome))))
    for quem, pasta in pastas.items():
        raiz = "HKCU" if quem == "Usuário" else "HKLM"
        ap = reg.valores(raiz, APROVADO + r"\StartupFolder")
        for f in sorted(os.listdir(pasta)) if os.path.isdir(pasta) else []:
            if f.lower() != "desktop.ini":
                itens.append(dict(nome=os.path.splitext(f)[0], comando=os.path.join(pasta, f), quem=quem, raiz=raiz, onde="StartupFolder", aprovado=f,
                                  admin=raiz == "HKLM", ativo=_ativo(ap.get(f))))
    return sorted(itens, key=lambda i: (not i["ativo"], i["nome"].lower()))


def _ativo(dado):
    return not (isinstance(dado, (bytes, bytearray)) and dado and dado[0] % 2 == 1)      # byte ímpar = desativado; sem valor = ativo


def mudar_inicio(item, ligar, reg=None):
    """Liga/desliga como o Gerenciador de Tarefas faz (StartupApproved). Não apaga nada: dá para voltar atrás."""
    reg = reg or Registro()
    if ligar:
        dado = _ENABLED
    else:
        ft = int(time.time() * 1e7) + 116444736000000000
        dado = bytes([3, 0, 0, 0]) + ft.to_bytes(8, "little")
    reg.gravar_bin(item["raiz"], APROVADO + "\\" + item["onde"], item["aprovado"], dado)


# ───────────── 2. Apps desatualizados (winget) ─────────────
def parse_winget(texto):
    """Tabela do `winget upgrade` -> [{nome, id, atual, nova}]. O nome pode ter espaços; as outras colunas são lidas da direita para a esquerda,
    então não depende do idioma. O cabeçalho só diz se há coluna Origem (última)."""
    linhas = [re.sub(r"[\x08\r]", "", l).rstrip() for l in texto.splitlines()]
    for i, l in enumerate(linhas):
        if i and re.fullmatch(r"-{5,}", l.strip()):
            tem_origem = len(linhas[i - 1].split()) >= 5
            rx = re.compile(r"^(?P<nome>.+?)\s+(?P<id>\S+)\s+(?P<atual>\S+)\s+(?P<nova>\S+)" + (r"\s+\S+" if tem_origem else "") + "$")
            saida = []
            for l2 in linhas[i + 1:]:
                m = rx.match(l2.strip())
                if not l2.strip() or not m:
                    break                                       # fim da tabela (rodapé "N atualizações disponíveis")
                saida.append(m.groupdict())
            return saida
    return []


def _winget():
    so_windows()
    w = shutil.which("winget")
    if not w:
        raise ValueError("O winget não foi encontrado. Ele vem com o Windows 10/11 (App Installer da Microsoft Store).")
    return w


def winget_lista(cancelado=None):
    c, t = comando([_winget(), "upgrade", "--accept-source-agreements", "--disable-interactivity"], 180, cancelado)
    return parse_winget(t)


def winget_atualizar(ids, progresso=lambda t, f: None, cancelado=lambda: False):
    """ids=None -> todos. -> [(id, ok, saída)]. O próprio winget pede a permissão de administrador quando o app precisa."""
    base = ["--silent", "--accept-package-agreements", "--accept-source-agreements", "--disable-interactivity"]
    if ids is None:
        progresso("Atualizando — acompanhe na janela que abriu…", -1)
        c = comando_visivel([[_winget(), "upgrade", "--all", *base]], "Atualizando todos os programas (winget)", cancelado, 3600)[0]
        return [("todos", c == 0, "")]
    progresso("Atualizando — acompanhe na janela que abriu…", -1)
    cods = comando_visivel([[_winget(), "upgrade", "--id", i, "--exact", *base] for i in ids], "Atualizando programas (winget)", cancelado, 3600)
    return [(i, c == 0, "") for i, c in zip(ids, cods)]


# ───────────── 3. Relatório de saúde ─────────────
def _ram():
    class M(ctypes.Structure):
        _fields_ = [("l", ctypes.c_ulong), ("uso", ctypes.c_ulong)] + [(n, ctypes.c_ulonglong) for n in ("total", "livre", "a", "b", "c", "d", "e")]
    m = M()
    m.l = ctypes.sizeof(M)
    ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m))
    return m.total, m.livre, m.uso


SECOES_PS = [
    ("Discos físicos (saúde)", "Get-PhysicalDisk | Select FriendlyName,MediaType,HealthStatus,OperationalStatus,@{n='GB';e={[math]::Round($_.Size/1GB)}} | Format-Table -AutoSize | Out-String -Width 200"),
    ("Antivírus (Defender)", "Get-MpComputerStatus | Select AMServiceEnabled,AntivirusEnabled,RealTimeProtectionEnabled,AntivirusSignatureLastUpdated | Format-List | Out-String"),
    ("Últimas atualizações instaladas", "Get-HotFix | Sort InstalledOn -Descending | Select -First 8 HotFixID,Description,InstalledOn | Format-Table -AutoSize | Out-String"),
    ("Reinício pendente", "if ((Test-Path 'HKLM:\\SOFTWARE\\Microsoft\\Windows\\CurrentVersion\\WindowsUpdate\\Auto Update\\RebootRequired') -or (Test-Path 'HKLM:\\SOFTWARE\\Microsoft\\Windows\\CurrentVersion\\Component Based Servicing\\RebootPending')) {'SIM, o Windows está esperando um reinício'} else {'Não'}"),
    ("Erros críticos e graves do sistema (últimos 10)", "Get-WinEvent -FilterHashtable @{LogName='System';Level=1,2} -MaxEvents 10 | Select TimeCreated,ProviderName,Id | Format-Table -AutoSize | Out-String -Width 200"),
    ("Programas que mais usam memória", "Get-Process | Sort WorkingSet -Descending | Select -First 8 Name,@{n='MB';e={[math]::Round($_.WorkingSet/1MB)}} | Format-Table -AutoSize | Out-String"),
]


def relatorio(pasta, progresso=lambda t, f: None, cancelado=lambda: False):
    """Grava `relatorio_saude_AAAAMMDD_HHMM.txt` em `pasta` e devolve o caminho. Uma seção que falha não derruba o resto."""
    so_windows()
    linhas = [f"Relatório de saúde do computador — {time.strftime('%Y-%m-%d %H:%M')}", "=" * 60, "", "[Sistema]",
              f"Windows: {platform.platform()}", f"Computador: {platform.node()}", f"Processador: {platform.processor()}"]
    try:
        total, livre, uso = _ram()
        linhas.append(f"Memória: {total / 2 ** 30:.1f} GB, {100 - uso}% livre ({livre / 2 ** 30:.1f} GB)")
        linhas.append(f"Ligado há: {ctypes.windll.kernel32.GetTickCount64() / 3600000:.1f} horas")
    except Exception as e:                                      # noqa: BLE001 — seção opcional
        linhas.append(f"(memória/uptime indisponíveis: {e})")
    linhas += ["", "[Espaço nos discos]"]
    for letra in "CDEFGH":
        if os.path.exists(letra + ":\\"):
            u = shutil.disk_usage(letra + ":\\")
            linhas.append(f"{letra}:  {u.free / 2 ** 30:.1f} GB livres de {u.total / 2 ** 30:.1f} GB ({100 * u.free / u.total:.0f}% livre)")
    for n, (titulo, cmd) in enumerate(SECOES_PS):
        if cancelado():
            raise Cancelado()
        progresso(titulo, n / len(SECOES_PS))
        try:
            c, t = powershell(cmd, 60, cancelado)
        except ValueError as e:
            c, t = 1, str(e)
        linhas += ["", f"[{titulo}]", t if t else "(sem dados)" if c == 0 else f"(não deu para ler: código {c})"]
    os.makedirs(pasta, exist_ok=True)
    cam = os.path.join(pasta, f"relatorio_saude_{time.strftime('%Y%m%d_%H%M')}.txt")
    with open(cam, "w", encoding="utf-8") as f:
        f.write("\n".join(linhas) + "\n")
    return cam


# ───────────── ações de administrador (SFC, DISM, disco, rede, SSD, restauração, drivers, memória, Windows Update) ─────────────
def _exec(comandos, titulo, prog, canc, tempo=7200):
    """Roda os comandos numa janela de console visível (com o progresso real do programa). Código ≠ 0 vira erro."""
    prog(f"{titulo} — acompanhe na janela que abriu…", -1)
    ruim = [c for c in comando_visivel(comandos, titulo, canc, tempo) if c]
    if ruim:
        raise ValueError(f"{titulo}: terminou com erro (código {ruim[0]}). A janela mostrou o motivo.")


def memoria_agendar(a, prog, canc):
    _exec([[_sys32("bcdedit.exe"), "/bootsequence", "{memdiag}"]], "Agendando teste de memória", prog, canc, 120)
    return "Teste de memória agendado: ele roda no PRÓXIMO reinício do Windows (demora uns 10 a 20 minutos e o PC reinicia sozinho no fim)."


def memoria_cancelar(a, prog, canc):
    _exec([[_sys32("bcdedit.exe"), "/deletevalue", "{bootmgr}", "bootsequence"]], "Cancelando o teste de memória", prog, canc, 120)
    return "Agendamento cancelado. O Windows reinicia normalmente."


SERVICOS = ("wuauserv", "cryptSvc", "bits", "msiserver")


def reparar_update(a, prog, canc):
    """Para os serviços, renomeia (não apaga) SoftwareDistribution e catroot2 e religa. Cancelar no meio religa os serviços antes de sair."""
    raiz, marca, passos = os.environ.get("SystemRoot", r"C:\Windows"), time.strftime("%Y%m%d"), []
    net = lambda acao: [[_sys32("net.exe"), acao, s] for s in (SERVICOS if acao == "stop" else reversed(SERVICOS))]       # noqa: E731
    try:
        prog("Parando os serviços do Windows Update — acompanhe na janela…", -1)
        comando_visivel(net("stop"), "Parando serviços do Windows Update", canc, 600)
        for n, pasta in enumerate((os.path.join(raiz, "SoftwareDistribution"), os.path.join(raiz, "System32", "catroot2"))):
            prog(f"Renomeando {os.path.basename(pasta)}", 0.5 + n * 0.1)
            if canc():
                raise Cancelado()
            if os.path.isdir(pasta):
                novo, k = f"{pasta}.bak_{marca}", 0
                while os.path.exists(novo):
                    k += 1
                    novo = f"{pasta}.bak_{marca}_{k}"
                try:
                    os.rename(pasta, novo)
                    passos.append(f"{os.path.basename(pasta)} renomeada para {os.path.basename(novo)}")
                except OSError as e:
                    passos.append(f"{os.path.basename(pasta)}: não deu para renomear ({e})")
    finally:
        prog("Religando os serviços — acompanhe na janela…", -1)
        try:
            comando_visivel(net("start"), "Religando serviços do Windows Update", None, 600)      # sempre religa, mesmo se cancelou ou falhou
        except (ValueError, Cancelado):
            pass
    return "Windows Update reparado. " + "; ".join(passos) + ". Reinicie o PC e procure atualizações de novo. As pastas .bak podem ser apagadas depois."


def sfc(a, prog, canc):
    _exec([[_sys32("sfc.exe"), "/scannow"]], "Verificando arquivos do sistema (10 a 30 min)", prog, canc)
    return "SFC concluído sem erro de execução. O resultado detalhado (arquivos corrompidos achados/reparados) ficou na janela."


MODOS_DISM = {"CheckHealth": "Checagem rápida", "ScanHealth": "Varredura da imagem", "RestoreHealth": "Reparo da imagem"}


def dism(a, prog, canc):
    _exec([[_sys32("dism.exe"), "/Online", "/Cleanup-Image", "/" + a["modo"]]], f"DISM: {MODOS_DISM[a['modo']]}", prog, canc)
    return f"DISM ({MODOS_DISM[a['modo']]}) concluído sem erro de execução. O resultado detalhado ficou na janela."


def disco(a, prog, canc):
    letra = a["letra"][0].upper() + ":"
    if a["modo"] == "agendar":
        _exec([[_sys32("fsutil.exe"), "dirty", "set", letra]], "Agendando verificação do disco", prog, canc, 120)
        return f"Verificação do disco {letra} agendada: roda no PRÓXIMO reinício, antes de o Windows abrir (pode demorar bastante)."
    _exec([[_sys32("chkdsk.exe"), letra]], f"Verificando o disco {letra} (só leitura)", prog, canc)
    return f"Verificação de {letra} (só leitura) concluída sem erro. O relatório ficou na janela."


def rede(a, prog, canc):
    _exec([[_sys32("netsh.exe"), "winsock", "reset"], [_sys32("netsh.exe"), "int", "ip", "reset"], [_sys32("ipconfig.exe"), "/flushdns"]],
          "Reiniciando a rede (Winsock, TCP/IP, DNS)", prog, canc, 600)
    return "Rede reiniciada (Winsock, TCP/IP e cache DNS). Reinicie o PC para valer por completo."


def _ps_visivel(script, titulo, prog, canc, tempo=1800):
    ps = _sys32("WindowsPowerShell", "v1.0", "powershell.exe")
    _exec([[ps, "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", script]], titulo, prog, canc, tempo)


def trim(a, prog, canc):
    letra = a["letra"][0].upper()
    _ps_visivel(f"Optimize-Volume -DriveLetter {letra} -ReTrim -Verbose", f"TRIM em {letra}:", prog, canc)
    return f"TRIM feito em {letra}: (a janela mostra o detalhe; em HD o Windows recusa)."


def ponto_restauracao(a, prog, canc):
    _ps_visivel("Enable-ComputerRestore -Drive ($env:SystemDrive + '\\'); Checkpoint-Computer -Description 'Ferramentas' -RestorePointType MODIFY_SETTINGS -Verbose",
                "Criando ponto de restauração", prog, canc, 600)
    return "Ponto de restauração pedido. O Windows só cria um a cada 24 horas: se já havia um recente, ele não cria outro."


def backup_drivers(a, prog, canc):
    dest = a["destino"]
    os.makedirs(dest, exist_ok=True)
    _ps_visivel(f"Export-WindowsDriver -Online -Destination '{dest.replace(chr(39), chr(39) * 2)}' -Verbose", "Backup dos drivers", prog, canc)
    return f"Drivers salvos em {dest}"


# ───────────── Limpeza de arquivos desnecessários ─────────────
NAVEGADORES = {"chrome": ("Cache do Google Chrome", r"Google\Chrome\User Data"), "edge": ("Cache do Microsoft Edge", r"Microsoft\Edge\User Data"),
               "brave": ("Cache do Brave", r"BraveSoftware\Brave-Browser\User Data")}


def _cache_navegador(rel):
    """Só as pastas de cache de cada perfil (Cache, Code Cache, GPUCache). Nunca senhas, histórico, cookies ou extensões."""
    base = os.path.join(os.environ.get("LOCALAPPDATA", ""), *rel.split("\\"))
    if not os.path.isdir(base):
        return []
    return [d for p in sorted(os.listdir(base)) if p == "Default" or p.startswith("Profile ")
            for c in ("Cache", "Code Cache", "GPUCache") if os.path.isdir(d := os.path.join(base, p, c))]


def _caminhos(i):
    if i in NAVEGADORES:
        return _cache_navegador(NAVEGADORES[i][1])
    raiz = os.environ.get("SystemRoot", r"C:\Windows")
    return {"temp_usuario": [tempfile.gettempdir()], "temp_win": [os.path.join(raiz, "Temp")],
            "miniaturas": [os.path.join(os.environ.get("LOCALAPPDATA", ""), r"Microsoft\Windows\Explorer")],
            "update": [os.path.join(raiz, "SoftwareDistribution", "Download")]}.get(i, [])


# id -> (nome, precisa de administrador)
ITENS_LIMPEZA = {"temp_usuario": ("Arquivos temporários do usuário", False), "miniaturas": ("Cache de miniaturas do Explorer", False),
                 "lixeira": ("Lixeira", False), "dns": ("Cache DNS", False),
                 **{k: (f"{v[0]} (feche o navegador antes)", False) for k, v in NAVEGADORES.items()},
                 "temp_win": ("Temporários do Windows (C:\\Windows\\Temp)", True), "update": ("Downloads do Windows Update (já instalados)", True)}


def _arquivos(i, raiz):
    """Só o que a limpeza apaga: tudo dentro das pastas; nas miniaturas, só os thumbcache_*.db/iconcache_*.db."""
    for r, ds, fs in os.walk(raiz, followlinks=False):
        for f in fs:
            if i != "miniaturas" or re.match(r"(thumbcache|iconcache)_.*\.db$", f, re.I):
                yield os.path.join(r, f)
        if i == "miniaturas":
            break


def _tam(c):
    try:
        return os.lstat(c).st_size
    except OSError:
        return 0


def limpeza_tamanho(i, canc=lambda: False):
    """Bytes que dá para liberar (-1 = não tem tamanho, como o cache DNS)."""
    if i == "dns":
        return -1
    if i == "lixeira":
        so_windows()
        c, t = powershell("$s=0;(New-Object -ComObject Shell.Application).NameSpace(0xA).Items()|%{$s+=$_.Size};[long]$s", 60, canc)
        return int(t.split()[-1]) if c == 0 and t.split()[-1:] and t.split()[-1].isdigit() else 0
    tot = 0
    for raiz in _caminhos(i):
        for c in _arquivos(i, raiz) if os.path.isdir(raiz) else []:
            if canc():
                raise Cancelado()
            tot += _tam(c)
    return tot


def limpeza_limpar(ids, prog, canc):
    """-> (bytes liberados, arquivos que estavam em uso e ficaram). Apaga só arquivos dentro das pastas conhecidas; pasta raiz fica."""
    livre, pulados = 0, 0
    for n, i in enumerate(ids):
        prog(ITENS_LIMPEZA[i][0], n / len(ids))
        if i == "dns":
            comando([_sys32("ipconfig.exe"), "/flushdns"], 60, canc)
        elif i == "lixeira":
            antes = limpeza_tamanho(i, canc)
            powershell("Clear-RecycleBin -Force -ErrorAction SilentlyContinue", 300, canc)
            livre += max(0, antes - limpeza_tamanho(i, canc))
        else:
            for raiz in _caminhos(i):
                if not os.path.isdir(raiz):
                    continue
                for c in list(_arquivos(i, raiz)):
                    if canc():
                        raise Cancelado()
                    t = _tam(c)
                    try:
                        os.unlink(c)
                        livre += t
                    except OSError:
                        pulados += 1                                       # em uso ou sem permissão: fica
                for r, ds, fs in os.walk(raiz, topdown=False):             # pastas que ficaram vazias (não a raiz)
                    if r != raiz and i != "miniaturas":
                        try:
                            os.rmdir(r)
                        except OSError:
                            pass
    return livre, pulados


def limpar_admin(a, prog, canc):
    ids = [i for i in a["ids"] if ITENS_LIMPEZA.get(i, (0, False))[1]]
    livre, pulados = limpeza_limpar(ids, prog, canc)
    return f"{livre / 2 ** 20:.1f} MB liberados" + (f"; {pulados} arquivo(s) em uso ficaram" if pulados else "")


# ───────────── Bateria ─────────────
def parse_bateria(html):
    """-> (projeto_mWh, carga_total_mWh) ou None. No relatório do powercfg os dois primeiros 'mWh' são a capacidade de projeto e a atual
    (independe do idioma). Se o formato mudar, devolve None em vez de chutar."""
    v = [int(re.sub(r"\D", "", m)) for m in re.findall(r"(\d[\d.,\u00a0\s]*?)\s*mWh", html, re.I) if re.sub(r"\D", "", m)]
    return (v[0], v[1]) if len(v) >= 2 and v[0] > 0 else None


def bateria(pasta, cancelado=None):
    """Gera o relatório do powercfg em `pasta` -> (caminho, saude% ou None, texto). Sem bateria: ValueError com mensagem amigável."""
    so_windows()
    arq = os.path.join(pasta, f"relatorio-bateria-{time.strftime('%Y-%m-%d')}.html")
    c, txt = comando([_sys32("powercfg.exe"), "/batteryreport", "/output", arq, "/duration", "14"], 90, cancelado)
    if c != 0 or not os.path.isfile(arq):
        raise ValueError("Este computador não tem bateria (ou o Windows não a enxerga). " + (txt[-200:] if txt else ""))
    dados = parse_bateria(open(arq, encoding="utf-8", errors="replace").read())
    if not dados:
        return arq, None, "Relatório gerado, mas não consegui ler as capacidades. Abra o arquivo."
    projeto, atual = dados
    saude = round(100 * atual / projeto)
    return arq, saude, f"Capacidade de fábrica: {projeto:,} mWh. Capacidade atual: {atual:,} mWh. Saúde da bateria: {saude}%.".replace(",", ".")


def _json_lista(txt):
    txt = txt.strip()
    if not txt:
        return []
    d = json.loads(txt)
    return d if isinstance(d, list) else [d]


# ───────────── tarefas agendadas de inicialização ─────────────
_SEGURO = re.compile(r"[^'\"`$;\r\n|&<>%]{1,200}")


def tarefas_inicio(cancelado=None):
    """Tarefas agendadas (fora das da Microsoft) que disparam ao ligar o PC ou ao entrar no Windows. -> [{nome, caminho, ativo, comando}]"""
    so_windows()
    c, t = powershell("Get-ScheduledTask | Where-Object { $_.TaskPath -notlike '\\Microsoft\\*' -and ($_.Triggers | Where-Object { $_.CimClass.CimClassName -match 'Logon|Boot' }) } "
                      "| ForEach-Object { [pscustomobject]@{Nome=$_.TaskName; Caminho=$_.TaskPath; Ativo=($_.State -ne 'Disabled'); "
                      "Comando=((@($_.Actions) | Select-Object -First 1 | ForEach-Object { ($_.Execute + ' ' + $_.Arguments).Trim() }))} } | ConvertTo-Json -Compress", 90, cancelado)
    if c != 0:
        raise ValueError("Não consegui listar as tarefas agendadas: " + t[-200:])
    return sorted(({"nome": x["Nome"], "caminho": x["Caminho"], "ativo": bool(x["Ativo"]), "comando": x["Comando"] or ""} for x in _json_lista(t)),
                  key=lambda x: (not x["ativo"], x["nome"].lower()))


def tarefa_inicio(a, prog, canc):
    verbo = "Enable" if a["ligar"] else "Disable"
    c, t = powershell(f"{verbo}-ScheduledTask -TaskName '{a['nome']}' -TaskPath '{a['caminho']}' | Out-Null", 60, canc)
    if c != 0:
        raise ValueError(f"Não consegui mudar a tarefa '{a['nome']}': {t[-300:]}")
    return f"Tarefa '{a['nome']}' " + ("ativada." if a["ligar"] else "desativada.")


# ───────────── pedido ao processo de administrador ─────────────
ACOES = {"memoria_agendar": memoria_agendar, "memoria_cancelar": memoria_cancelar, "reparar_update": reparar_update, "sfc": sfc, "dism": dism,
         "disco": disco, "rede": rede, "trim": trim, "ponto_restauracao": ponto_restauracao, "backup_drivers": backup_drivers, "limpar_admin": limpar_admin,
         "tarefa_inicio": tarefa_inicio}
ACOES_ADMIN = set(ACOES) | {"inicio_hklm"}


def _validar(acao, a):
    ok = True
    if acao == "dism":
        ok = a.get("modo") in MODOS_DISM
    elif acao == "disco":
        ok = re.fullmatch(r"[A-Za-z]:?", str(a.get("letra", ""))) and a.get("modo") in ("verificar", "agendar")
    elif acao == "trim":
        ok = re.fullmatch(r"[A-Za-z]:?", str(a.get("letra", "")))
    elif acao == "backup_drivers":
        ok = isinstance(a.get("destino"), str) and os.path.isabs(a["destino"])
    elif acao == "tarefa_inicio":
        ok = (isinstance(a.get("ligar"), bool) and _SEGURO.fullmatch(str(a.get("nome", ""))) and _SEGURO.fullmatch(str(a.get("caminho", "")))
              and str(a.get("caminho", "")).startswith("\\") and not str(a["caminho"]).lower().startswith("\\microsoft"))
    elif acao == "limpar_admin":
        ok = isinstance(a.get("ids"), list) and all(i in ITENS_LIMPEZA for i in a["ids"])
    if not ok:
        raise ValueError("Pedido inválido.")


def executar_acao(acao, args, progresso=lambda t, f: None, cancelado=lambda: False):
    """Ponto único para o que mexe no sistema (chamado direto se já for admin, ou pelo app/manut_admin.py)."""
    if acao not in ACOES_ADMIN | {"inicio_hkcu"}:
        raise ValueError(f"Ação desconhecida: {acao}")
    if acao.startswith("inicio_"):
        item = args["item"]
        if item["raiz"] != acao[7:].upper() or item["onde"] not in ("Run", "Run32", "StartupFolder") or not isinstance(args.get("ligar"), bool):
            raise ValueError("Pedido inválido.")
        mudar_inicio(item, args["ligar"])
        return f"'{item['nome']}' " + ("vai iniciar com o Windows." if args["ligar"] else "não inicia mais com o Windows.")
    so_windows()
    _validar(acao, args)
    return ACOES[acao](args, progresso, cancelado)


def e_admin():
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:                                           # noqa: BLE001 — fora do Windows
        return False


def _lancador(d, raiz, pedido, resposta):
    """Escreve o script que o Python elevado roda (evita qualquer problema de aspas na linha de comando). Ele marca que iniciou,
    manda tudo que o Python imprimir (inclusive erros) para resposta.erro e só então chama o helper."""
    cam = os.path.join(d, "lancar.py")
    with open(cam, "w", encoding="utf-8") as f:
        f.write(f"import sys\nsys.path.insert(0, {raiz!r})\nopen({resposta + '.iniciou'!r}, 'w').close()\n"
                f"sys.stdout = sys.stderr = open({resposta + '.erro'!r}, 'w', buffering=1, encoding='utf-8')\n"
                f"from app import manut_admin\nmanut_admin.main({pedido!r}, {resposta!r})\n")
    return cam


def _elevar(exe, params, pasta, vigiar):
    """ShellExecuteEx com 'runas' (a janela de permissão do Windows) rodando `exe`; espera acabar chamando vigiar() a cada 0,2 s.
    Devolve o código de saída. Negar a permissão levanta ValueError. vigiar() True = desistir (mata o processo, Cancelado)."""
    from ctypes import wintypes as W

    class SEI(ctypes.Structure):
        _fields_ = [("cbSize", W.DWORD), ("fMask", ctypes.c_ulong), ("hwnd", W.HWND), ("lpVerb", W.LPCWSTR), ("lpFile", W.LPCWSTR),
                    ("lpParameters", W.LPCWSTR), ("lpDirectory", W.LPCWSTR), ("nShow", ctypes.c_int), ("hInstApp", W.HINSTANCE),
                    ("lpIDList", ctypes.c_void_p), ("lpClass", W.LPCWSTR), ("hkeyClass", W.HKEY), ("dwHotKey", W.DWORD),
                    ("hIcon", W.HANDLE), ("hProcess", W.HANDLE)]
    sh, k = ctypes.windll.shell32, ctypes.windll.kernel32
    sh.ShellExecuteExW.argtypes, sh.ShellExecuteExW.restype = [ctypes.POINTER(SEI)], W.BOOL
    k.WaitForSingleObject.argtypes, k.WaitForSingleObject.restype = [W.HANDLE, W.DWORD], W.DWORD
    k.TerminateProcess.argtypes = [W.HANDLE, W.UINT]
    k.GetExitCodeProcess.argtypes = [W.HANDLE, ctypes.POINTER(W.DWORD)]
    k.CloseHandle.argtypes = [W.HANDLE]
    sei = SEI()
    sei.cbSize, sei.fMask, sei.lpVerb, sei.lpFile, sei.lpParameters, sei.lpDirectory, sei.nShow = ctypes.sizeof(SEI), 0x40, "runas", exe, params, pasta, 0
    if not sh.ShellExecuteExW(ctypes.byref(sei)):
        cod = ctypes.GetLastError()
        raise ValueError("A permissão de administrador foi negada ou cancelada. Nada foi alterado." if cod == 1223 else f"Não deu para pedir a permissão de administrador (erro {cod}).")
    try:
        while k.WaitForSingleObject(sei.hProcess, 200) == 0x102:            # WAIT_TIMEOUT: ainda rodando
            if vigiar():
                k.TerminateProcess(sei.hProcess, 1)
                raise Cancelado()
        cod = W.DWORD()
        k.GetExitCodeProcess(sei.hProcess, ctypes.byref(cod))
        return cod.value
    finally:
        k.CloseHandle(sei.hProcess)


CARENCIA = 25      # segundos esperando o processo de administrador parar depois de Cancelar


def com_permissao(acao, args, progresso=lambda t, f: None, cancelado=lambda: False):
    """Se a ação precisa de admin e o app não é admin: abre um processo elevado (janela de permissão do Windows) só para ela.
    O processo elevado grava o progresso num arquivo (lido aqui) e olha um arquivo .cancel (criado aqui ao Cancelar)."""
    if not WIN or e_admin() or acao not in ACOES_ADMIN:
        return executar_acao(acao, args, progresso, cancelado)
    d = tempfile.mkdtemp(prefix="ferramentas_adm_")
    pedido, resposta = os.path.join(d, "pedido.json"), os.path.join(d, "resposta.json")
    estado = {"pos": 0, "cancel": 0}
    try:
        with open(pedido, "w", encoding="utf-8") as f:
            json.dump({"acao": acao, "args": args}, f)
        raiz = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        params = '"' + _lancador(d, raiz, pedido, resposta) + '"'
        progresso("Aguardando a permissão de administrador…", 0.0)

        def vigiar():
            try:
                with open(resposta + ".log", "rb") as f:
                    f.seek(estado["pos"])
                    novo = f.read()
                for l in novo.decode("utf-8", "replace").splitlines():
                    fr, _, tx = l.partition("\t")
                    progresso(tx, float(fr) if fr.replace(".", "").isdigit() else 0.0)
                estado["pos"] += len(novo)
            except OSError:
                pass
            if cancelado():
                if not estado["cancel"]:
                    open(resposta + ".cancel", "w").close()            # o processo elevado vê o arquivo e para
                    estado["cancel"] = time.time()
                elif time.time() - estado["cancel"] > CARENCIA:
                    return True                                        # ele não respondeu (ex.: a janela de permissão ainda aberta): desiste de esperar
            return False
        c = _elevar(sys.executable, params, raiz, vigiar)
        if not os.path.isfile(resposta):
            try:
                det = open(resposta + ".erro", encoding="utf-8", errors="replace").read().strip()[-600:]
            except OSError:
                det = ""
            ini = os.path.exists(resposta + ".iniciou")
            raise ValueError(f"O processo de administrador terminou sem responder (código {c}). " +
                             (f"Erro dele: {det}" if det else "O Python elevado iniciou mas não deixou erro." if ini else
                              f"O Python elevado nem chegou a rodar o script (executável: {sys.executable}). Veja se esse Python abre quando executado como administrador."))
        r = json.load(open(resposta, encoding="utf-8"))
        if r.get("cancelado"):
            raise Cancelado()
        if not r.get("ok"):
            raise ValueError(r.get("msg", "Falhou."))
        return r["msg"]
    finally:
        shutil.rmtree(d, ignore_errors=True)
